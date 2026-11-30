"""Ekstraksi cerita check-in Prakira (dipakai web, nanti juga bot Telegram).

Alur untuk setiap cerita:
1. Dibaca LLM menjadi JSON (tidur, olahraga, stres, pemicu, kalimat empati).
   Jika LLM gagal, dipakai cadangan regex supaya pencatatan tetap jalan.
2. JSON divalidasi: angka harus dalam rentang wajar, pemicu harus kategori yang diizinkan.
3. Disimpan ke catatan hari ini + skor sentimen cerita; balasan konfirmasi ditulis oleh kode.
4. Cerita dan balasannya disimpan ke chat_history sebagai log check-in (jenis "catat").

Catatan: modul ini diganti nama menjadi services/ekstraksi.py dan skemanya diperluas
(progres deadline) di tahap check-in hibrida.
"""

import logging
import re
from datetime import date, datetime

from models import DEFAULT_USER_ID, CatatanHarian, ChatHistory, db
from services import llm
from services.sentimen import label_sentimen, skor_sentimen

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
    return CatatanHarian.query.filter_by(user_id=user_id, tanggal=tanggal or date.today()).first()


# ---------------------------------------------------------------------------
# 1. Ekstraksi (LLM + cadangan regex)
# ---------------------------------------------------------------------------

def ekstrak_llm(cerita):
    data, _ = llm.chat_json(
        [{"role": "system", "content": llm.PROMPT_EKSTRAKSI}, {"role": "user", "content": f"Cerita: {cerita}"}],
        temperature=0,
        max_tokens=400,
        timeout=8,
        reasoning_effort="low",
        max_retries=0,  # gagal cepat -> cadangan regex
    )
    return data


_KATA_OLAHRAGA = r"(?:olahraga|olah raga|jogging|joging|lari|gym|renang|sepeda|jalan kaki|senam|futsal|basket|badminton|bulutangkis|yoga|workout|push ?up)"
_PEMICU_REGEX = {
    "tugas": r"tugas|laporan|makalah|praktikum|deadline|skripsi|proyek|project",
    "ujian": r"ujian|\buts\b|\buas\b|kuis|quiz",
    "dosen": r"dosen|asdos|asisten dosen",
    "organisasi": r"organisasi|rapat|himpunan|\bukm\b|kepanitiaan|panitia|\bbem\b|proker",
    "keuangan": r"uang|duit|bayar|\bkos\b|ukt|bokek|tagihan",
    "keluarga": r"keluarga|orang ?tua|ortu|\bayah\b|\bibu\b|mama|papa|adik|kakak",
    "hubungan": r"pacar|gebetan|\bteman\b|temen|sahabat|putus",
    "kesehatan": r"sakit|demam|meriang|flu|pusing|maag|batuk|enak badan",
}


def ekstrak_regex(cerita):
    """Cadangan tanpa LLM: pola sederhana seperti 'tidur 7 jam', 'stres 6', 'lari 30 menit'."""
    t = cerita.lower()
    hasil = {"tidur": None, "olahraga": None, "stres": None, "pemicu": [], "balasan": None}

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
    tanggal = tanggal or date.today()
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
    catatan.updated_at = datetime.now()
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

def proses_checkin(cerita="", tidur=None, stres=None, sumber="web", user_id=DEFAULT_USER_ID):
    """Menyimpan satu check-in: isian cepat (tidur, stres) dan/atau cerita bebas.

    Isian cepat selalu menang atas angka yang terbaca dari cerita.
    Mengembalikan {"balasan", "tersimpan", "mode"} dengan mode "llm", "regex", "isian", atau "aturan".
    """
    cerita = (cerita or "").strip()[:BATAS_PESAN]

    # Pesan krisis dijawab langsung dengan arahan bantuan dan tidak diproses LLM
    if cerita and POLA_KRISIS.search(cerita):
        simpan_riwayat(cerita, BALASAN_KRISIS, sumber, user_id)
        return {"balasan": BALASAN_KRISIS, "tersimpan": None, "mode": "aturan"}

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
    ada_data = any(data.get(k) is not None for k in RENTANG) or bool(data["pemicu"])
    if not cerita and not ada_data:
        return {"balasan": " ".join(errors) or "Isi tidur, stres, atau ceritamu dulu ya.", "tersimpan": None, "mode": mode}

    _, tersimpan, err_simpan = simpan_catatan(data, cerita, user_id)
    empati = data.get("balasan") if mode == "llm" else None
    balasan = balasan_catat(tersimpan, errors + err_simpan, cerita, empati)
    if cerita:
        simpan_riwayat(cerita, balasan, sumber, user_id)
    return {"balasan": balasan, "tersimpan": tersimpan, "mode": mode}
