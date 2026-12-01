"""Klien LLM Prakira dan prompt ekstraksi.

Urutan penyedia:
1. Groq API (default openai/gpt-oss-20b), format OpenAI-compatible, butuh GROQ_API_KEY.
2. Cadangan lokal: Ollama (llama3.2:3b) di http://localhost:11434.

Foto KRS dibaca model vision Groq (GROQ_VISION_MODEL), tanpa cadangan lokal.

Model Llama 3.3 70B di rancangan awal sudah tidak tersedia di Groq, jadi diganti
gpt-oss-20b (paling cepat dan tetap akurat untuk ekstraksi). Model bisa diganti
lewat GROQ_MODEL di .env tanpa mengubah kode.

LLM hanya dipakai untuk mengubah teks menjadi data dan menyusun kalimat.
Semua angka analisis tetap dihitung oleh kode sendiri.
"""

import json
import logging
import os
import re

from flask import current_app, has_app_context
from openai import OpenAI

log = logging.getLogger(__name__)

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
GROQ_MODEL_DEFAULT = "openai/gpt-oss-20b"

# Model dan alamat bisa diatur lewat .env (opsional)
GROQ_MODEL = os.getenv("GROQ_MODEL") or GROQ_MODEL_DEFAULT
# Daftar model vision Groq sering berganti; cek di Groq Console lalu ganti lewat .env
GROQ_VISION_MODEL_DEFAULT = "qwen/qwen3.8-27b"
GROQ_VISION_MODEL = os.getenv("GROQ_VISION_MODEL") or GROQ_VISION_MODEL_DEFAULT
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:3b")


class LLMError(RuntimeError):
    """Semua penyedia LLM gagal atau jawabannya tidak bisa dipakai."""


def _groq_api_key():
    if has_app_context():
        return current_app.config.get("GROQ_API_KEY", "")
    return os.getenv("GROQ_API_KEY", "")


def _daftar_penyedia():
    """Penyedia yang dicoba berurutan: (nama, client, model)."""
    penyedia = []
    kunci = _groq_api_key()
    if kunci:
        penyedia.append(("groq", OpenAI(api_key=kunci, base_url=GROQ_BASE_URL, max_retries=1), GROQ_MODEL))
    # Ollama tidak butuh API key, tapi library openai tetap meminta isian
    penyedia.append(("ollama", OpenAI(api_key="ollama", base_url=OLLAMA_BASE_URL, max_retries=0), OLLAMA_MODEL))
    return penyedia


def chat(messages, json_mode=False, temperature=0.2, max_tokens=1024, timeout=20,
         reasoning_effort=None, max_retries=None):
    """Mengirim percakapan ke LLM dan mengembalikan (teks_jawaban, nama_penyedia).

    `messages` berformat OpenAI: [{"role": "system"|"user"|"assistant", "content": "..."}].
    `reasoning_effort` ("low"/"medium"/"high") hanya dikirim ke model gpt-oss di Groq;
    "low" membuat balasan chatbot jauh lebih cepat.
    `max_retries=0` membuat request gagal cepat (misalnya saat kena batas token per menit
    Groq), supaya chatbot langsung memakai cadangan alih-alih menunggu lama.
    Melempar LLMError jika semua penyedia gagal.
    """
    kesalahan = []
    for nama, client, model in _daftar_penyedia():
        if max_retries is not None and hasattr(client, "with_options"):
            client = client.with_options(max_retries=max_retries)
        try:
            argumen = {
                "model": model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "timeout": timeout,
            }
            if json_mode:
                argumen["response_format"] = {"type": "json_object"}
            if reasoning_effort and nama == "groq" and "gpt-oss" in model:
                argumen["reasoning_effort"] = reasoning_effort
            respons = client.chat.completions.create(**argumen)
            teks = (respons.choices[0].message.content or "").strip()
            if not teks:
                raise LLMError("jawaban kosong")
            return teks, nama
        except Exception as e:  # koneksi, kuota habis, key salah, dsb. -> coba penyedia berikutnya
            log.warning("LLM %s gagal: %s", nama, e)
            kesalahan.append(f"{nama}: {e.__class__.__name__}")
    raise LLMError("LLM tidak tersedia (" + "; ".join(kesalahan) + ")")


def ambil_json(teks):
    """Mengambil objek JSON dari jawaban LLM (membuang ```json ... ``` jika ada)."""
    bersih = re.sub(r"^```(?:json)?\s*|\s*```$", "", teks.strip(), flags=re.IGNORECASE)
    try:
        return json.loads(bersih)
    except json.JSONDecodeError:
        # Kadang LLM menambahkan kalimat di luar JSON: ambil blok {...} terluar
        awal, akhir = bersih.find("{"), bersih.rfind("}")
        if awal != -1 and akhir > awal:
            try:
                return json.loads(bersih[awal : akhir + 1])
            except json.JSONDecodeError:
                pass
    raise LLMError("jawaban LLM bukan JSON yang valid")


def chat_json(messages, **kwargs):
    """Seperti chat(), tetapi jawabannya langsung di-parse menjadi dict."""
    teks, penyedia = chat(messages, json_mode=True, **kwargs)
    data = ambil_json(teks)
    if not isinstance(data, dict):
        raise LLMError("jawaban LLM harus berupa objek JSON")
    return data, penyedia


def vision_json(prompt, url_gambar, timeout=60, max_tokens=4096):
    """Mengirim satu gambar (data URL) ke model vision Groq. Mengembalikan (dict, "groq")."""
    kunci = _groq_api_key()
    if not kunci:
        raise LLMError("GROQ_API_KEY belum diisi")
    client = OpenAI(api_key=kunci, base_url=GROQ_BASE_URL, max_retries=1)
    try:
        respons = client.chat.completions.create(
            model=GROQ_VISION_MODEL,
            messages=[{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": url_gambar}},
            ]}],
            temperature=0,
            max_tokens=max_tokens,
            response_format={"type": "json_object"},
            timeout=timeout,
        )
        teks = (respons.choices[0].message.content or "").strip()
    except Exception as e:  # koneksi, kuota, model tidak tersedia, dsb.
        log.warning("Model vision gagal: %s", e)
        raise LLMError(f"model vision tidak tersedia ({e.__class__.__name__})")
    # Sebagian model menyertakan blok penalaran sebelum JSON
    data = ambil_json(re.sub(r"<think>.*?</think>", "", teks, flags=re.DOTALL))
    if not isinstance(data, dict):
        raise LLMError("jawaban model vision harus berupa objek JSON")
    return data, "groq"


# ---------------------------------------------------------------------------
# Prompt ekstraksi
# ---------------------------------------------------------------------------

PROMPT_KRS = """Kamu adalah pengurai jadwal kuliah. Pengguna menempelkan teks KRS atau jadwal dari SIAKAD
(bisa berupa tabel yang disalin, daftar, atau teks berantakan).

Ubah teks itu menjadi JSON dengan format PERSIS seperti ini:
{"jadwal": [{"matkul": "Basis Data", "hari": "Senin", "jam_mulai": "08:00", "jam_selesai": "10:30", "ruang": "Lab 2"}]}

Aturan:
- Satu objek untuk setiap pertemuan mingguan. Jika satu mata kuliah punya dua jadwal (misalnya teori dan praktikum), buat dua objek.
- "matkul": nama mata kuliah saja, tanpa kode, SKS, kelas, atau nama dosen.
- "hari": salah satu dari Senin, Selasa, Rabu, Kamis, Jumat, Sabtu, Minggu.
- "jam_mulai" dan "jam_selesai": format 24 jam HH:MM. Ubah 07.00 menjadi 07:00, dan 1 PM menjadi 13:00.
- Jika jam selesai tidak ada tetapi SKS ada, hitung jam selesai = jam mulai + SKS x 50 menit.
- "ruang": nama ruang jika ada, selain itu null.
- Abaikan baris yang bukan jadwal (judul tabel, total SKS, nama mahasiswa, dsb.).
- Jangan mengarang jadwal yang tidak ada di teks. Jika tidak ada jadwal sama sekali, kembalikan {"jadwal": []}.
- Balas hanya dengan JSON, tanpa penjelasan."""


PROMPT_KRS_FOTO = PROMPT_KRS.replace(
    "Pengguna menempelkan teks KRS atau jadwal dari SIAKAD\n(bisa berupa tabel yang disalin, daftar, atau teks berantakan).",
    "Pengguna mengirim foto atau pindaian KRS/jadwal kuliah.",
).replace("Ubah teks itu", "Ubah isi gambar itu").replace("di teks", "di gambar") + """
- Jika sebuah isian tidak terbaca jelas, isi null (jangan menebak) dan tambahkan "ragu": true serta
  "catatan": penjelasan singkat bahasa Indonesia, misalnya "jam mulai kurang jelas di foto".
- Jika terbaca tetapi kamu tidak yakin, isi nilainya dan tetap tambahkan "ragu": true serta "catatan".
- Abaikan nama, NIM, dan data pribadi lain di gambar."""


KATEGORI_PEMICU = [
    "deadline", "ujian", "presentasi", "kuliah pagi", "praktikum", "organisasi", "kurang tidur", "lainnya",
]

# Prompt dibuat ringkas: paket gratis Groq dibatasi token per menit,
# jadi makin pendek prompt, makin banyak cerita yang bisa diproses.
PROMPT_EKSTRAKSI = """Ubah cerita check-in mahasiswa (bahasa Indonesia santai) menjadi JSON persis:
{"tidur":null,"stres":null,"pemicu":[],"progres":[],"balasan":null}

Angka diisi hanya jika disebut (jangan menebak):
- tidur = lama tidur semalam (jam). Jika disebut jam tidur dan jam bangun, hitung selisihnya
  (tidur jam 1 bangun jam 6 = 5; tidur jam 5 pagi bangun jam 8 = 3).
- stres = angka yang ditulis, apa adanya walau di luar 1-10.
pemicu = penyebab beban yang disebut jelas, hanya dari: deadline, ujian, presentasi, kuliah pagi, praktikum,
organisasi, kurang tidur, lainnya (laporan/tugas = deadline; UTS/UAS/kuis = ujian; rapat/himpunan/UKM =
organisasi; begadang = kurang tidur; masalah lain = lainnya).
progres = HANYA pekerjaan kuliah yang benar-benar sudah dikerjakan (bukan rencana atau keluhan), tiap item
{"deadline":"nama tugasnya persis seperti disebut","menit":null,"persen":null}. menit = lama mengerjakan
(2 jam = 120); persen = jika disebut sudah sekian persen. Contoh: "udah ngerjain laporan basdat 2 jam" =
[{"deadline":"laporan basdat","menit":120,"persen":null}].
balasan = 1 kalimat hangat yang menanggapi isi cerita secara spesifik, tanpa angka, tanpa menilai cukup/kurang,
tanpa pertanyaan, tanpa diagnosis medis.

Contoh: "semalem begadang ngerjain laporan basdat 2 jam, cuma tidur 4 jam"
{"tidur":4,"stres":null,"pemicu":["deadline","kurang tidur"],"progres":[{"deadline":"laporan basdat","menit":120,"persen":null}],"balasan":"Begadang demi laporan itu melelahkan banget, semoga malam ini bisa tidur lebih awal."}
Balas hanya JSON."""


PROMPT_KEGIATAN = """Ubah kalimat mahasiswa tentang kegiatan non-kuliah menjadi JSON persis:
{"judul":"","kategori":"","berulang":"sekali","tanggal":null,"hari":null,"jam_mulai":null,"jam_selesai":null,"tempat":null,"tingkat":"normal"}

- judul: nama kegiatan singkat, huruf awal kapital, tanpa waktu dan tempat ("Rapat BEM").
- kategori: organisasi (rapat, BEM, himpunan, kepanitiaan), kerja (part-time, shift, freelance),
  ukm (latihan olahraga, paduan suara, hobi), atau pribadi (keluarga, dokter, urusan sendiri).
- berulang: "mingguan" hanya jika disebut rutin ("tiap", "setiap", "rutin", "mingguan"); selain itu "sekali".
- sekali: tanggal = YYYY-MM-DD, dihitung dari hari ini yang diberikan (hari yang disebut = kemunculan terdekat
  mulai hari ini). mingguan: hari = Senin..Minggu, tanggal null.
- jam_mulai/jam_selesai: HH:MM 24 jam ("jam 7 malam" = 19:00). jam_selesai null jika tidak disebut.
- tempat: jika disebut, selain itu null.
- tingkat: berat (rapat panjang, hari H acara, shift kerja), ringan (kumpul singkat, santai),
  memulihkan (olahraga, hobi), selain itu normal.
Balas hanya JSON."""


PROMPT_DEADLINE = """Ubah kalimat mahasiswa tentang tenggat (tugas, kuis, ujian, laporan, proposal) menjadi JSON persis:
{"judul":"","kategori":"akademik","jenis":"tugas","tempat":"kumpul","tanggal":null,"jam":null,"bobot":2}

- judul: nama tenggat singkat, huruf awal kapital, tanpa waktu ("Laporan Praktikum Basis Data").
- kategori: akademik (kuliah, matkul, dosen, praktikum), atau untuk tenggat non-kuliah: organisasi
  (proposal, LPJ, panitia), kerja, ukm, pribadi.
- jenis: tugas, kuis, presentasi, ujian (UTS/UAS/ujian), atau praktikum. Tenggat non-akademik biasanya tugas
  atau presentasi.
- tempat: "kelas" jika dikerjakan/dikumpulkan saat pertemuan kuliah ("kuis di kelas", "presentasi pas kuliah"),
  "kegiatan" jika berlangsung saat sebuah kegiatan ("presentasi di rapat"), selain itu "kumpul".
- tanggal: YYYY-MM-DD, dihitung dari hari ini yang diberikan (hari yang disebut = kemunculan terdekat mulai hari ini,
  "minggu depan" = 7 hari lagi). null jika tidak disebut.
- jam: HH:MM 24 jam jika disebut ("jam 11 malam" = 23:00), selain itu null.
- bobot: 1 ringan, 2 sedang, 3 berat (UAS, laporan besar, tugas besar = 3; kuis kecil = 1).
Balas hanya JSON."""
