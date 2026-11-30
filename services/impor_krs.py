"""Impor jadwal dari teks, foto, atau PDF KRS menjadi baris pratinjau.

    PDF berisi teks   -> teks diekstrak (pypdf)                    -> LLM teks
    Foto / PDF pindai -> (PDF dirender per halaman, PyMuPDF)       -> LLM vision

Semua diproses di memori; file tidak pernah disimpan ke disk. Baris yang meragukan tidak
dibuang, tetapi ditandai supaya bisa diperbaiki pengguna di tabel pratinjau.
"""

import base64
import io
import logging

from services import jadwal as layanan_jadwal
from services import llm

log = logging.getLogger(__name__)

SISI_MAKS = 1600  # px, sisi terpanjang gambar yang dikirim
HALAMAN_MAKS = 3
MIN_TEKS_PDF = 80  # karakter; di bawah ini PDF dianggap hasil pindai
PIKSEL_MAKS = 40_000_000  # menolak gambar raksasa sebelum didekode penuh
BARIS_MAKS = 60
PESAN_GAGAL = "Foto kurang jelas, coba tempel teks KRS saja."


class ImporError(ValueError):
    """File tidak bisa diproses; pesannya ditampilkan ke pengguna."""


def jenis_file(isi):
    """Jenis file dari byte awalnya (bukan dari nama): 'pdf', 'gambar', atau None."""
    if isi.startswith(b"%PDF-"):
        return "pdf"
    if isi.startswith(b"\xff\xd8\xff") or isi.startswith(b"\x89PNG\r\n\x1a\n"):
        return "gambar"
    return None


# ---------------------------------------------------------------------------
# Baris pratinjau
# ---------------------------------------------------------------------------

def _teks(nilai):
    return "" if nilai is None else str(nilai).strip()


def periksa_baris(daftar):
    """Hasil LLM -> baris pratinjau.

    Setiap baris: {"matkul", "hari" (0-5|None), "jam_mulai", "jam_selesai" ("HH:MM"|""),
    "ruang", "peringatan" (str|None)}. Isian yang tidak valid dikosongkan dan diberi peringatan.
    """
    hasil = []
    for item in daftar[:BARIS_MAKS]:
        if not isinstance(item, dict):
            continue
        matkul = layanan_jadwal.rapikan_matkul(_teks(item.get("matkul"))[:150])
        baris = {"matkul": matkul, "hari": None, "jam_mulai": "", "jam_selesai": "",
                 "ruang": (layanan_jadwal.rapikan_ruang(_teks(item.get("ruang"))) or "")[:50]}
        masalah = []
        if not matkul:
            masalah.append("nama mata kuliah")
        try:
            baris["hari"] = layanan_jadwal.baca_hari(item.get("hari"))
        except (ValueError, TypeError):
            masalah.append("hari")
        jam = {}
        for kunci, nama in (("jam_mulai", "jam mulai"), ("jam_selesai", "jam selesai")):
            try:
                jam[kunci] = layanan_jadwal.baca_jam(item.get(kunci))
                baris[kunci] = jam[kunci].strftime("%H:%M")
            except (ValueError, TypeError):
                masalah.append(nama)
        if len(jam) == 2 and jam["jam_mulai"] >= jam["jam_selesai"]:
            masalah.append("urutan jam")
        if not matkul and len(masalah) >= 3:
            continue  # baris kosong
        nama = matkul or "Satu baris"
        if masalah:
            baris["peringatan"] = f"{nama}: {', '.join(masalah)} kurang jelas, coba cek lagi."
        elif item.get("ragu") is True:
            catatan = _teks(item.get("catatan"))[:120]
            baris["peringatan"] = f"{nama}: {catatan or 'ada bagian yang kurang jelas, coba cek lagi.'}"
        else:
            baris["peringatan"] = None
        hasil.append(baris)
    return hasil


def _baris_dari_jawaban(data):
    baris = data.get("jadwal")
    if not isinstance(baris, list):
        raise llm.LLMError("jawaban LLM tidak berisi daftar 'jadwal'")
    return baris


def dari_teks(teks):
    """Teks KRS -> (baris_pratinjau, penyedia)."""
    data, penyedia = llm.chat_json(
        [{"role": "system", "content": llm.PROMPT_KRS},
         {"role": "user", "content": teks[:layanan_jadwal.BATAS_TEKS_KRS]}],
        temperature=0, max_tokens=2048, timeout=30)
    return periksa_baris(_baris_dari_jawaban(data)), penyedia


# ---------------------------------------------------------------------------
# Foto dan PDF
# ---------------------------------------------------------------------------

def kecilkan_gambar(isi):
    """Gambar JPG/PNG -> JPEG dengan sisi terpanjang SISI_MAKS, orientasi sesuai EXIF."""
    from PIL import Image, ImageOps

    try:
        gambar = Image.open(io.BytesIO(isi))
        if gambar.width * gambar.height > PIKSEL_MAKS:
            raise ImporError("Resolusi foto terlalu besar. Kecilkan dulu fotonya.")
        gambar = ImageOps.exif_transpose(gambar)
        if gambar.mode != "RGB":
            latar = Image.new("RGB", gambar.size, "white")  # PNG transparan -> latar putih
            rgba = gambar.convert("RGBA")
            latar.paste(rgba, mask=rgba.getchannel("A"))
            gambar = latar
        gambar.thumbnail((SISI_MAKS, SISI_MAKS))
        keluaran = io.BytesIO()
        gambar.save(keluaran, "JPEG", quality=85)
    except ImporError:
        raise
    except Exception as e:
        log.warning("Gambar tidak bisa dibaca: %s", e)
        raise ImporError("Gambar tidak bisa dibaca. Coba file lain.")
    return keluaran.getvalue()


def teks_pdf(isi):
    from pypdf import PdfReader

    try:
        pembaca = PdfReader(io.BytesIO(isi))
        return "\n".join((h.extract_text() or "") for h in pembaca.pages[:HALAMAN_MAKS]).strip()
    except Exception as e:
        log.warning("pypdf gagal membaca PDF: %s", e)
        return ""


def render_pdf(isi):
    """Halaman PDF (maksimal HALAMAN_MAKS) -> daftar JPEG."""
    import pymupdf

    try:
        with pymupdf.open(stream=isi, filetype="pdf") as dokumen:
            if dokumen.needs_pass:
                raise ImporError("PDF-nya terkunci kata sandi.")
            hasil = []
            for halaman in list(dokumen)[:HALAMAN_MAKS]:
                skala = min(SISI_MAKS / max(halaman.rect.width, halaman.rect.height, 1), 4)
                gambar = halaman.get_pixmap(matrix=pymupdf.Matrix(skala, skala), alpha=False)
                hasil.append(gambar.tobytes("jpeg"))
    except ImporError:
        raise
    except Exception as e:
        log.warning("PDF tidak bisa dirender: %s", e)
        raise ImporError("PDF tidak bisa dibaca. Coba file lain.")
    if not hasil:
        raise ImporError("PDF-nya kosong.")
    return hasil


def _dari_gambar(daftar_jpeg):
    """Satu permintaan vision per halaman, hasilnya digabung."""
    baris, penyedia = [], None
    for jpeg in daftar_jpeg:
        url = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
        data, penyedia = llm.vision_json(llm.PROMPT_KRS_FOTO, url)
        baris += _baris_dari_jawaban(data)
    return periksa_baris(baris), penyedia


def dari_file(isi):
    """Foto atau PDF KRS -> (baris_pratinjau, penyedia, cara) dengan cara 'teks' atau 'gambar'."""
    jenis = jenis_file(isi)
    if jenis is None:
        raise ImporError("Format harus JPG, PNG, atau PDF.")
    if jenis == "pdf":
        teks = teks_pdf(isi)
        if len(teks) >= MIN_TEKS_PDF:
            baris, penyedia = dari_teks(teks)
            if baris:
                return baris, penyedia, "teks"
        gambar = render_pdf(isi)
    else:
        gambar = [kecilkan_gambar(isi)]
    baris, penyedia = _dari_gambar(gambar)
    return baris, penyedia, "gambar"
