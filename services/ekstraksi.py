"""Ekstraksi cerita check-in Prakira (dipakai web, nanti juga bot Telegram).

Alur untuk setiap cerita:
1. Dibaca LLM menjadi JSON (tidur, olahraga, stres, pemicu, progres deadline, kalimat empati).
   Jika LLM gagal, dipakai cadangan regex supaya pencatatan tetap jalan.
2. JSON divalidasi: angka harus dalam rentang wajar, pemicu harus kategori yang diizinkan.
3. Disimpan ke catatan hari ini + skor sentimen cerita; balasan konfirmasi ditulis oleh kode.
   Progres dicocokkan ke deadline aktif (services/progres.py); yang ragu minta konfirmasi.
4. Cerita dan balasannya disimpan ke chat_history sebagai log check-in (jenis "catat").
"""

import logging
import re

from models import DEFAULT_USER_ID, CatatanHarian, ChatHistory, SesiPersiapan, db
from services import llm, penjadwal, progres
from services.sentimen import label_sentimen, skor_sentimen
from services import waktu

log = logging.getLogger(__name__)

BATAS_PESAN = 1000  # karakter

# Rentang wajar (sama dengan validasi form catatan)
RENTANG = {
    "tidur": (0, 24, "jam"),
    "olahraga": (0, 600, "menit"),
    "stres": (1, 10, ""),
}

POLA_KRISIS = re.compile(
    r"bunuh diri|ingin mati|pengen mati|pingin mati|mau mati aja|akhiri hidup|mengakhiri hidup|"
    r"self.?harm|menyakiti diri|nyakitin diri|melukai diri",
    re.IGNORECASE,
)
BALASAN_KRISIS = (
    "Makasih udah mau cerita, itu berat dan kamu nggak harus menghadapinya sendirian. "
    "Tolong hubungi orang yang kamu percaya, layanan konseling kampus, atau layanan kesehatan jiwa "
    "Kemenkes di 119 ext 8 sekarang ya. Kalau kamu dalam bahaya, hubungi 112 atau IGD terdekat."
)


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def angka(x):
    """Format angka gaya Indonesia: 6.0 -> '6', 6.25 -> '6,3'."""
    if x is None:
        return "-"
    x = round(float(x), 1)
    return str(int(x)) if x.is_integer() else str(x).replace(".", ",")


def _ke_angka(nilai):
    if nilai is None or isinstance(nilai, bool):
        return None
    if isinstance(nilai, (int, float)):
        return float(nilai)
    try:
        return float(str(nilai).strip().replace(",", "."))
    except ValueError:
        return None


def catatan_hari_ini(user_id=DEFAULT_USER_ID, tanggal=None):
    return CatatanHarian.query.filter_by(user_id=user_id, tanggal=tanggal or waktu.hari_ini()).first()


# ---------------------------------------------------------------------------
# 1. Ekstraksi (LLM + cadangan regex)
# ---------------------------------------------------------------------------

def ekstrak_llm(cerita):
    data, _ = llm.chat_json(
        [{"role": "system", "content": llm.PROMPT_EKSTRAKSI}, {"role": "user", "content": f"Cerita: {cerita}"}],
        temperature=0,
        max_tokens=500,
        timeout=8,
        reasoning_effort="low",
        max_retries=0,  # gagal cepat -> cadangan regex
    )
    return data


_KATA_OLAHRAGA = r"(?:olahraga|olah raga|jogging|joging|lari|gym|renang|sepeda|jalan kaki|senam|futsal|basket|badminton|bulutangkis|yoga|workout|push ?up)"
_PEMICU_REGEX = {
    "deadline": r"deadline|tenggat|tugas|laporan|makalah|proyek|project|skripsi",
    "ujian": r"ujian|\buts\b|\buas\b|kuis|quiz",
    "presentasi": r"presentasi|\bppt\b|sidang|seminar",
    "kuliah pagi": r"kuliah pagi|kelas pagi|kuliah jam (?:6|7)\b",
    "praktikum": r"praktikum|responsi|asdos|asisten dosen",
    "organisasi": r"organisasi|rapat|himpunan|\bukm\b|kepanitiaan|panitia|\bbem\b|proker",
    "kurang tidur": r"begadang|kurang tidur|ngantuk|nggak tidur|gak tidur|ga tidur|tidak tidur",
    "lainnya": r"uang|duit|\bukt\b|bokek|keluarga|ortu|pacar|putus|sakit|demam|pusing|maag|enak badan",
}

# "udah ngerjain laporan basdat 2 jam", "nyicil tubes rpl 45 menit", "slide presentasi AI udah 60%"
_KATA_KERJA = r"(?:ngerjain|ngerjakan|mengerjakan|kerjain|kerjakan|nyicil|nyicilin|mencicil|nugas|belajar|nyelesaiin|nyusun)"
_POLA_PROGRES = re.compile(
    _KATA_KERJA + r"\s+(?P<apa>[a-z0-9][a-z0-9 \-]{1,60}?)\s+(?:(?:selama|sekitar|kira-kira|udah|sudah|sampai|jadi)\s+)*"
    r"(?P<angka>\d+(?:[.,]\d+)?)\s*(?P<satuan>jam|menit|%|persen)")
_BELUM = re.compile(r"\b(mau|akan|harus|belum|rencana|besok|nanti|pengen|pingin)\b[^,.;]{0,15}$")


def _progres_regex(teks):
    hasil = []
    for m in _POLA_PROGRES.finditer(teks):
        if _BELUM.search(teks[: m.start()]):
            continue  # rencana atau keluhan, belum dikerjakan
        nilai = float(m.group("angka").replace(",", "."))
        item = {"deadline": m.group("apa").strip(), "menit": None, "persen": None}
        if m.group("satuan") == "jam":
            item["menit"] = round(nilai * 60)
        elif m.group("satuan") == "menit":
            item["menit"] = round(nilai)
        else:
            item["persen"] = round(nilai)
        hasil.append(item)
    return hasil


def ekstrak_regex(cerita):
    """Cadangan tanpa LLM: pola sederhana seperti 'tidur 7 jam', 'stres 6', 'lari 30 menit'."""
    t = cerita.lower()
    hasil = {"tidur": None, "olahraga": None, "stres": None, "pemicu": [], "balasan": None,
             "progres": _progres_regex(t)}

    # "tidur jam 1 ... bangun jam 6" -> lama tidur dihitung dari selisih jam
    m = re.search(r"tidur\s+(?:jam|pukul)\s*(\d{1,2})(?:[.:](\d{2}))?(\s*malam)?.{0,40}?"
                  r"bangun\s+(?:jam|pukul)\s*(\d{1,2})(?:[.:](\d{2}))?", t)
    if m:
        jam_tidur = int(m.group(1)) + int(m.group(2) or 0) / 60
        if m.group(3) and 6 <= jam_tidur < 12:
            jam_tidur += 12  # "jam 10 malam" = 22.00
        jam_bangun = int(m.group(4)) + int(m.group(5) or 0) / 60
        hasil["tidur"] = round((jam_bangun - jam_tidur) % 24, 1)
    else:
        m = re.search(r"tidur\D{0,15}?(\d+(?:[.,]\d+)?)\s*jam", t) or re.search(r"(\d+(?:[.,]\d+)?)\s*jam\s*tidur", t)
        if m:
            hasil["tidur"] = m.group(1)
    if re.search(_KATA_OLAHRAGA, t):
        m = re.search(r"(\d+)\s*menit", t)
        if m:
            hasil["olahraga"] = m.group(1)
        else:
            m = re.search(_KATA_OLAHRAGA + r"\D{0,15}?(\d+(?:[.,]\d+)?)\s*jam", t)
            if m:
                hasil["olahraga"] = round(float(m.group(1).replace(",", ".")) * 60)
    m = re.search(r"stres\w*\D{0,12}?(\d+(?:[.,]\d+)?)", t)
    if m:
        hasil["stres"] = m.group(1)
    hasil["pemicu"] = [k for k, pola in _PEMICU_REGEX.items() if re.search(pola, t)]
    return hasil


# ---------------------------------------------------------------------------
# 2. Validasi
# ---------------------------------------------------------------------------

def validasi_ekstraksi(hasil):
    """Merapikan JSON hasil ekstraksi. Mengembalikan (data_bersih, daftar_error).

    Angka di luar rentang tidak dipakai dan dilaporkan.
    """
    data = {"balasan": hasil.get("balasan") if isinstance(hasil.get("balasan"), str) else None}
    items = hasil.get("progres") if isinstance(hasil.get("progres"), list) else []
    data["progres"] = [x for x in map(progres.validasi_item, items[:5]) if x]
    errors = []
    for kolom, (bawah, atas, satuan) in RENTANG.items():
        nilai = _ke_angka(hasil.get(kolom))
        if nilai is not None and not bawah <= nilai <= atas:
            if kolom == "stres":
                errors.append("Stres pakai skala 1-10 ya.")
            else:
                errors.append(f"{kolom.capitalize()} {angka(nilai)} {satuan} kayaknya nggak mungkin, cek lagi ya.")
            nilai = None
        if nilai is not None and kolom in ("olahraga", "stres"):
            nilai = int(round(nilai))  # kolom bilangan bulat; stres 6,5 dibulatkan
        data[kolom] = nilai

    pemicu = hasil.get("pemicu") or []
    if isinstance(pemicu, str):
        pemicu = [p.strip() for p in pemicu.split(",")]
    data["pemicu"] = list(dict.fromkeys(
        p.strip().lower() for p in pemicu if isinstance(p, str) and p.strip().lower() in llm.KATEGORI_PEMICU
    ))
    return data, errors


# ---------------------------------------------------------------------------
# 3. Simpan catatan
# ---------------------------------------------------------------------------

def simpan_catatan(data, cerita, user_id=DEFAULT_USER_ID, tanggal=None):
    """Menyimpan hasil check-in ke catatan hari ini (satu baris per tanggal).

    Tidur dan stres menimpa nilai lama, olahraga dijumlahkan, cerita digabung,
    pemicu digabung tanpa duplikat, lalu sentimen dihitung ulang dari seluruh cerita.
    Mengembalikan (catatan, perubahan, errors).
    """
    tanggal = tanggal or waktu.hari_ini()
    catatan = catatan_hari_ini(user_id, tanggal)
    if catatan is None:
        catatan = CatatanHarian(user_id=user_id, tanggal=tanggal, olahraga=0)
        db.session.add(catatan)

    perubahan, errors = {}, []
    if data.get("tidur") is not None:
        catatan.tidur = round(data["tidur"], 1)
        perubahan["tidur"] = catatan.tidur
    if data.get("stres") is not None:
        catatan.stres = data["stres"]
        perubahan["stres"] = catatan.stres
    if data.get("olahraga"):
        total = (catatan.olahraga or 0) + data["olahraga"]
        if total > RENTANG["olahraga"][1]:
            errors.append(f"Total olahraga hari ini jadi {total} menit, kebanyakan. Cek lagi ya.")
        else:
            catatan.olahraga = total
            perubahan["olahraga"] = {"tambah": data["olahraga"], "total": total}

    if data.get("pemicu"):
        lama = [p for p in (catatan.pemicu or "").split(",") if p]
        catatan.pemicu = ",".join(dict.fromkeys(lama + data["pemicu"]))
        perubahan["pemicu"] = data["pemicu"]

    if cerita:
        # Cerita hari ini digabung jadi satu teks, sentimen dihitung dari keseluruhan
        catatan.cerita = f"{catatan.cerita} {cerita}".strip() if catatan.cerita else cerita
        catatan.sentimen = skor_sentimen(catatan.cerita)
        perubahan["sentimen"] = catatan.sentimen
    catatan.updated_at = waktu.sekarang()
    db.session.commit()
    return catatan, perubahan, errors


def balasan_catat(perubahan, errors, cerita, empati=None):
    """Balasan konfirmasi: kalimat empati dari LLM (jika ada) + data yang tercatat (ditulis kode)."""
    bagian = [empati.strip()] if empati else []
    if "tidur" in perubahan:
        t = perubahan["tidur"]
        komentar = ("itu kurang banget." if t < 6 else "agak kurang dari 7 jam." if t < 7
                    else "pas." if t <= 9 else "lumayan panjang.")
        bagian.append(f"Tidur {angka(t)} jam tercatat, {komentar}")
    if "olahraga" in perubahan:
        bagian.append(f"Olahraga {perubahan['olahraga']['total']} menit hari ini sudah tercatat.")
    if "stres" in perubahan:
        bagian.append(f"Stres {perubahan['stres']} tercatat.")
    for p in perubahan.get("progres", []):
        tambahan = progres.kalimat_tambahan(p["menit"], p["persen"])
        bagian.append(f"Progres {p['judul']} dicatat ({tambahan}), sekarang {p['progres']}%.")
    if not bagian:
        label = label_sentimen(skor_sentimen(cerita)) if cerita else None
        if label == "negatif":
            bagian.append("Makasih udah cerita. Kedengarannya hari ini berat, ya.")
        elif label == "positif":
            bagian.append("Ikut senang dengernya! Ceritamu sudah kucatat.")
        else:
            bagian.append("Oke, check-in hari ini sudah kucatat.")
    bagian.extend(errors)
    return " ".join(bagian)


def simpan_riwayat(pesan, balasan, sumber, user_id=DEFAULT_USER_ID):
    db.session.add(ChatHistory(user_id=user_id, pesan=pesan, balasan=balasan, jenis="catat", sumber=sumber))
    db.session.commit()


# ---------------------------------------------------------------------------
# Alur utama check-in
# ---------------------------------------------------------------------------

def _centang_sesi(daftar_id, user_id):
    """Menandai selesai sesi yang dicentang di check-in. Mengembalikan id yang berhasil."""
    berhasil = []
    for s in SesiPersiapan.query.filter(SesiPersiapan.user_id == user_id, SesiPersiapan.id.in_(daftar_id),
                                        SesiPersiapan.status == "rencana",
                                        SesiPersiapan.tanggal <= waktu.hari_ini()):
        penjadwal.tandai_selesai(s)
        berhasil.append(s.id)
    db.session.flush()
    return berhasil


def proses_checkin(cerita="", tidur=None, stres=None, sesi_selesai=(), sumber="web", user_id=DEFAULT_USER_ID):
    """Menyimpan satu check-in: isian cepat (tidur, stres, centang sesi) dan/atau cerita bebas.

    Isian cepat selalu menang atas angka yang terbaca dari cerita.
    Mengembalikan {"balasan", "tersimpan", "ekstraksi", "konfirmasi", "mode"} dengan mode
    "llm", "regex", "isian", atau "aturan".
    """
    cerita = (cerita or "").strip()[:BATAS_PESAN]

    def jawab(balasan, mode, tersimpan=None, ekstraksi=None, konfirmasi=()):
        return {"balasan": balasan, "tersimpan": tersimpan, "ekstraksi": ekstraksi,
                "konfirmasi": list(konfirmasi), "mode": mode}

    # Pesan krisis dijawab langsung dengan arahan bantuan dan tidak diproses LLM
    if cerita and POLA_KRISIS.search(cerita):
        simpan_riwayat(cerita, BALASAN_KRISIS, sumber, user_id)
        return jawab(BALASAN_KRISIS, "aturan")

    mode = "isian"
    mentah = {}
    if cerita:
        try:
            mentah = ekstrak_llm(cerita)
            mode = "llm"
        except llm.LLMError as e:
            log.warning("Ekstraksi LLM gagal, pakai regex: %s", e)
            mentah = ekstrak_regex(cerita)
            mode = "regex"
    if tidur is not None:
        mentah["tidur"] = tidur
    if stres is not None:
        mentah["stres"] = stres

    data, errors = validasi_ekstraksi(mentah)
    dicentang = _centang_sesi(list(sesi_selesai), user_id) if sesi_selesai else []
    ada_data = (any(data.get(k) is not None for k in RENTANG) or bool(data["pemicu"]))
    if not cerita and not ada_data and not dicentang:
        db.session.rollback()
        return jawab(" ".join(errors) or "Isi tidur, stres, atau ceritamu dulu ya.", mode)

    diterapkan, konfirmasi, tidak_ketemu = progres.proses_progres(data["progres"], set(dicentang), user_id)

    tersimpan, err_simpan = {}, []
    if cerita or ada_data:
        _, tersimpan, err_simpan = simpan_catatan(data, cerita, user_id)
    if diterapkan:
        tersimpan["progres"] = diterapkan
    if dicentang:
        tersimpan["sesi_selesai"] = dicentang
    db.session.commit()

    empati = data.get("balasan") if mode == "llm" else None
    balasan = balasan_catat(tersimpan, errors + err_simpan, cerita, empati)
    if dicentang:
        balasan += f" {len(dicentang)} sesi persiapan ditandai selesai."
    for nama in tidak_ketemu:
        balasan += f" Aku nggak nemu deadline aktif untuk \"{nama}\", jadi progresnya belum dicatat."
    if konfirmasi:
        balasan += " Ada progres yang perlu kamu pastikan dulu."
    if cerita:
        simpan_riwayat(cerita, balasan, sumber, user_id)
    if diterapkan or dicentang:
        penjadwal.susun_rencana(user_id)
    return jawab(balasan, mode, tersimpan or None, data, konfirmasi)
