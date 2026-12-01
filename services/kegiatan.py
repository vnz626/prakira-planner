"""Kegiatan non-akademik: kategori, tingkat beban, kemunculan, validasi, dan impor .ics.

Kegiatan dicatat sebagai masukan untuk prakiraan beban (services/beban.py) dan penyusunan sesi
persiapan (services/penjadwal.py). Kuliah tetap di tabel jadwal_kuliah dengan kategori "akademik".

Kemunculan satu kegiatan pada sebuah tanggal:
- "sekali"   : muncul di `tanggal`.
- "mingguan" : muncul di setiap tanggal dengan weekday = `hari`, di dalam rentang
               [berlaku_mulai, berlaku_sampai], kecuali tanggal yang ada di kegiatan_batal.
"""

import re
from datetime import date, datetime, time, timedelta

from models import DEFAULT_USER_ID, Kegiatan, KegiatanBatal, db

# Kategori tetap (tidak bisa ditambah pengguna, supaya warna dan laporan konsisten)
KATEGORI = {
    "akademik": {"nama": "Akademik", "ikon": "ti-school"},
    "organisasi": {"nama": "Organisasi", "ikon": "ti-users"},
    "kerja": {"nama": "Kerja", "ikon": "ti-briefcase"},
    "ukm": {"nama": "UKM / hobi", "ikon": "ti-ball-football"},
    "pribadi": {"nama": "Pribadi", "ikon": "ti-user"},
}
KATEGORI_KEGIATAN = ("organisasi", "kerja", "ukm", "pribadi")  # akademik = kuliah di jadwal_kuliah

# Tingkat beban kegiatan: faktor pengali jam efektif dan teks bantuan di form
TINGKAT = {
    "berat": {"faktor": 1.2, "teks": "Menguras tenaga"},
    "normal": {"faktor": 1.0, "teks": "Seperti kuliah biasa"},
    "ringan": {"faktor": 0.6, "teks": "Tidak terlalu melelahkan"},
    "memulihkan": {"faktor": 0.0, "teks": "Justru bikin segar"},
}
FAKTOR = {k: v["faktor"] for k, v in TINGKAT.items()}

BERULANG = ("sekali", "mingguan")
NAMA_HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
DURASI_MIN, DURASI_MAKS = 15, 16 * 60  # menit
BATAS_JUDUL, BATAS_TEMPAT, BATAS_CATATAN = 120, 120, 1000
JEDA_SETELAH = 30  # menit jeda sesudah kegiatan sebelum sesi persiapan boleh dimulai
JEDA_MEMULIHKAN = 15


class KegiatanError(ValueError):
    """Isian kegiatan tidak valid; pesannya ditampilkan ke pengguna."""


def menit(t):
    return t.hour * 60 + t.minute


def jam_titik(t):
    return t.strftime("%H.%M")


def jeda_setelah(tingkat):
    return JEDA_MEMULIHKAN if tingkat == "memulihkan" else JEDA_SETELAH


def akhir_semester(hari_ini):
    """Perkiraan akhir semester berjalan: Ganjil (Agustus-Januari) sampai 31 Januari,
    Genap (Februari-Juli) sampai 31 Juli. Dipakai sebagai default "berlaku sampai"."""
    if hari_ini.month >= 8:
        return date(hari_ini.year + 1, 1, 31)
    if hari_ini.month == 1:
        return date(hari_ini.year, 1, 31)
    return date(hari_ini.year, 7, 31)


# ---------------------------------------------------------------------------
# Kemunculan (fungsi murni + pembungkus database)
# ---------------------------------------------------------------------------

def muncul_pada(k, tanggal, batal=frozenset()):
    """True kalau kegiatan `k` (objek dengan atribut kolom Kegiatan) muncul pada `tanggal`.
    `batal`: himpunan (kegiatan_id, tanggal) yang diliburkan."""
    if k.berulang == "sekali":
        return k.tanggal == tanggal
    if k.hari != tanggal.weekday():
        return False
    if k.berlaku_mulai and tanggal < k.berlaku_mulai:
        return False
    if k.berlaku_sampai and tanggal > k.berlaku_sampai:
        return False
    return (k.id, tanggal) not in batal


def _sebagai_dict(k, tanggal):
    return {
        "kegiatan_id": k.id, "judul": k.judul, "kategori": k.kategori, "tingkat": k.tingkat,
        "tempat": k.tempat, "tanggal": tanggal, "jam_mulai": k.jam_mulai, "jam_selesai": k.jam_selesai,
        "menit": menit(k.jam_selesai) - menit(k.jam_mulai), "berulang": k.berulang,
    }


def kemunculan_dari(daftar, batal, mulai, selesai):
    """Fungsi murni: kemunculan setiap kegiatan di `daftar` dalam [mulai, selesai], urut tanggal lalu jam."""
    hasil = []
    for k in daftar:
        if k.berulang == "sekali":
            if k.tanggal and mulai <= k.tanggal <= selesai:
                hasil.append(_sebagai_dict(k, k.tanggal))
            continue
        if k.hari is None:
            continue
        awal = max(mulai, k.berlaku_mulai or mulai)
        akhir = min(selesai, k.berlaku_sampai or selesai)
        tgl = awal + timedelta(days=(k.hari - awal.weekday()) % 7)
        while tgl <= akhir:
            if (k.id, tgl) not in batal:
                hasil.append(_sebagai_dict(k, tgl))
            tgl += timedelta(days=7)
    return sorted(hasil, key=lambda x: (x["tanggal"], x["jam_mulai"], x["kegiatan_id"]))


def kemunculan_kegiatan(user_id, mulai, selesai):
    """Daftar kemunculan kegiatan dalam rentang tanggal [mulai, selesai].

    Kegiatan 'sekali' muncul di tanggalnya; 'mingguan' muncul di setiap tanggal dengan
    weekday = hari, di dalam rentang berlaku, kecuali tanggal di kegiatan_batal.
    Mengembalikan list dict: kegiatan_id, judul, kategori, tingkat, tempat, tanggal,
    jam_mulai, jam_selesai, menit, berulang. Satu query kegiatan + satu query batal.
    """
    daftar = Kegiatan.query.filter(
        Kegiatan.user_id == user_id,
        db.or_(
            db.and_(Kegiatan.berulang == "sekali", Kegiatan.tanggal >= mulai, Kegiatan.tanggal <= selesai),
            db.and_(Kegiatan.berulang == "mingguan",
                    db.or_(Kegiatan.berlaku_mulai.is_(None), Kegiatan.berlaku_mulai <= selesai),
                    db.or_(Kegiatan.berlaku_sampai.is_(None), Kegiatan.berlaku_sampai >= mulai)),
        )).all()
    if not daftar:
        return []
    batal = {(b.kegiatan_id, b.tanggal) for b in KegiatanBatal.query.filter(
        KegiatanBatal.kegiatan_id.in_([k.id for k in daftar]),
        KegiatanBatal.tanggal >= mulai, KegiatanBatal.tanggal <= selesai)}
    return kemunculan_dari(daftar, batal, mulai, selesai)


def per_tanggal(kemunculan):
    """[kemunculan] -> {tanggal: [kemunculan]}"""
    hasil = {}
    for x in kemunculan:
        hasil.setdefault(x["tanggal"], []).append(x)
    return hasil


def tanggal_kemunculan(k, mulai, jumlah=16, batal=frozenset()):
    """Tanggal kemunculan kegiatan mulai `mulai` (pilihan "kapan" untuk deadline di kegiatan)."""
    if k.berulang == "sekali":
        return [k.tanggal] if k.tanggal and k.tanggal >= mulai else []
    akhir = k.berlaku_sampai or mulai + timedelta(weeks=jumlah)
    return [x["tanggal"] for x in kemunculan_dari([k], batal, mulai, akhir)][:jumlah]


# ---------------------------------------------------------------------------
# Validasi
# ---------------------------------------------------------------------------

def _teks(nilai):
    return " ".join(str(nilai).split()) if nilai is not None else ""


def baca_tanggal(nilai, nama):
    if isinstance(nilai, datetime):
        return nilai.date()
    if isinstance(nilai, date):
        return nilai
    try:
        return datetime.strptime(str(nilai).strip(), "%Y-%m-%d").date()
    except ValueError:
        raise KegiatanError(f"{nama} harus berformat YYYY-MM-DD.")


def baca_jam(nilai, nama):
    if isinstance(nilai, time):
        return nilai.replace(second=0, microsecond=0)
    teks = str(nilai or "").strip().replace(".", ":")
    try:
        return datetime.strptime(teks[:5], "%H:%M").time()
    except ValueError:
        raise KegiatanError(f"{nama} harus berformat JJ:MM.")


def validasi_kegiatan(data, hari_ini):
    """Isian kegiatan (dict dari form/JSON) -> dict kolom yang siap disimpan.

    Raise KegiatanError dengan pesan untuk pengguna. Aturan: judul wajib; kategori salah satu
    kategori kegiatan; tingkat default normal; 'sekali' wajib tanggal; 'mingguan' wajib hari
    (0-6) dengan rentang berlaku; jam tidak melewati tengah malam; durasi 15 menit - 16 jam.
    Untuk 'mingguan', `berlaku_sampai` yang tidak dikirim diisi akhir semester; yang dikirim
    kosong berarti tanpa batas.
    """
    judul = _teks(data.get("judul"))
    if not judul:
        raise KegiatanError("Judul kegiatan wajib diisi.")
    if len(judul) > BATAS_JUDUL:
        raise KegiatanError(f"Judul maksimal {BATAS_JUDUL} karakter.")
    kategori = data.get("kategori")
    if kategori not in KATEGORI_KEGIATAN:
        raise KegiatanError("Pilih kategori: Organisasi, Kerja, UKM/hobi, atau Pribadi.")
    tingkat = data.get("tingkat") or "normal"
    if tingkat not in TINGKAT:
        raise KegiatanError("Pilih tingkat beban: berat, normal, ringan, atau memulihkan.")
    berulang = data.get("berulang") or "sekali"
    if berulang not in BERULANG:
        raise KegiatanError("Pilih waktu: sekali atau tiap minggu.")

    jam_mulai = baca_jam(data.get("jam_mulai"), "Jam mulai")
    jam_selesai = baca_jam(data.get("jam_selesai"), "Jam selesai")
    if jam_selesai <= jam_mulai:
        raise KegiatanError("Jam selesai harus setelah jam mulai (kegiatan tidak boleh melewati tengah malam).")
    durasi = menit(jam_selesai) - menit(jam_mulai)
    if not DURASI_MIN <= durasi <= DURASI_MAKS:
        raise KegiatanError("Durasi kegiatan harus antara 15 menit dan 16 jam.")

    hasil = {"judul": judul, "kategori": kategori, "tingkat": tingkat, "berulang": berulang,
             "jam_mulai": jam_mulai, "jam_selesai": jam_selesai,
             "tanggal": None, "hari": None, "berlaku_mulai": None, "berlaku_sampai": None}
    if berulang == "sekali":
        if not data.get("tanggal"):
            raise KegiatanError("Tanggal wajib diisi untuk kegiatan sekali.")
        hasil["tanggal"] = baca_tanggal(data["tanggal"], "Tanggal")
    else:
        hari = data.get("hari")
        if isinstance(hari, str) and hari.strip().isdigit():
            hari = int(hari)
        if type(hari) is not int or not 0 <= hari <= 6:
            raise KegiatanError("Pilih hari untuk kegiatan mingguan.")
        hasil["hari"] = hari
        hasil["berlaku_mulai"] = (baca_tanggal(data["berlaku_mulai"], "Berlaku mulai")
                                  if data.get("berlaku_mulai") else hari_ini)
        if "berlaku_sampai" not in data:
            hasil["berlaku_sampai"] = akhir_semester(hari_ini)
        elif data["berlaku_sampai"]:
            hasil["berlaku_sampai"] = baca_tanggal(data["berlaku_sampai"], "Berlaku sampai")
        if hasil["berlaku_sampai"] and hasil["berlaku_sampai"] < hasil["berlaku_mulai"]:
            raise KegiatanError("Tanggal \"berlaku sampai\" harus setelah tanggal mulai berlaku.")

    tempat = _teks(data.get("tempat")) or None
    if tempat and len(tempat) > BATAS_TEMPAT:
        raise KegiatanError(f"Tempat maksimal {BATAS_TEMPAT} karakter.")
    catatan = str(data.get("catatan") or "").strip() or None
    if catatan and len(catatan) > BATAS_CATATAN:
        raise KegiatanError(f"Catatan maksimal {BATAS_CATATAN} karakter.")
    hasil.update(tempat=tempat, catatan=catatan)
    return hasil


def validasi_tempat_deadline(kategori, tempat, kegiatan=None, tanggal=None, batal=frozenset()):
    """Aturan tempat deadline: 'kelas' hanya untuk akademik; 'kegiatan' wajib kegiatan_id dan
    tanggalnya harus salah satu kemunculan kegiatan itu. Raise KegiatanError."""
    if kategori not in KATEGORI:
        raise KegiatanError("Kategori deadline tidak dikenal.")
    if tempat == "kelas" and kategori != "akademik":
        raise KegiatanError("Agenda di kelas hanya untuk deadline akademik.")
    if tempat == "kegiatan":
        if kegiatan is None:
            raise KegiatanError("Pilih kegiatan tempat agenda ini berlangsung.")
        if tanggal is None or not muncul_pada(kegiatan, tanggal, batal):
            raise KegiatanError(f"{kegiatan.judul} tidak berlangsung di tanggal itu, pilih dari daftar.")
    elif tempat not in ("kelas", "kumpul"):
        raise KegiatanError("Pilih kapan: di kelas, di kegiatan, atau dikumpulkan.")


def bentrok(data, kuliah, kemunculan, kecuali_id=None):
    """Teks bentrok sebuah isian kegiatan dengan kuliah dan kegiatan lain (hanya peringatan).

    `kuliah`: daftar JadwalKuliah aktif; `kemunculan`: kemunculan kegiatan lain dalam rentang
    yang relevan. Untuk kegiatan mingguan cukup dicek per hari dalam seminggu.
    """
    mulai, selesai = menit(data["jam_mulai"]), menit(data["jam_selesai"])
    hari = data["tanggal"].weekday() if data["berulang"] == "sekali" else data["hari"]
    hasil, sudah = [], set()

    def tumpang(a, b):
        return menit(a) < selesai and mulai < menit(b)

    for j in kuliah:
        if j.hari == hari and tumpang(j.jam_mulai, j.jam_selesai):
            hasil.append(f"Bentrok dengan {j.matkul}, {NAMA_HARI[j.hari]} "
                         f"{jam_titik(j.jam_mulai)}–{jam_titik(j.jam_selesai)}")
    for x in kemunculan:
        if x["kegiatan_id"] == kecuali_id or x["kegiatan_id"] in sudah:
            continue
        sama_hari = (x["tanggal"] == data["tanggal"] if data["berulang"] == "sekali"
                     else x["tanggal"].weekday() == hari)
        if sama_hari and tumpang(x["jam_mulai"], x["jam_selesai"]):
            sudah.add(x["kegiatan_id"])
            hasil.append(f"Bentrok dengan {x['judul']}, {NAMA_HARI[x['tanggal'].weekday()]} "
                         f"{jam_titik(x['jam_mulai'])}–{jam_titik(x['jam_selesai'])}")
    return hasil


# ---------------------------------------------------------------------------
# Penyimpanan
# ---------------------------------------------------------------------------

def bentrok_isian(data, hari_ini, user_id=DEFAULT_USER_ID, kecuali_id=None):
    """Peringatan bentrok untuk isian yang sudah divalidasi, dengan kuliah semester aktif dan
    kegiatan lain (sekali: di tanggalnya; mingguan: seminggu pertama berlakunya)."""
    from services import jadwal as layanan_jadwal

    jadwal = layanan_jadwal.jadwal_semester(layanan_jadwal.semester_aktif())
    if data["berulang"] == "sekali":
        mulai = selesai = data["tanggal"]
    else:
        mulai = max(hari_ini, data["berlaku_mulai"] or hari_ini)
        selesai = mulai + timedelta(days=6)
    lain = kemunculan_kegiatan(user_id, mulai, selesai)
    return bentrok(data, jadwal, lain, kecuali_id)


def simpan_baru(data, user_id=DEFAULT_USER_ID):
    k = Kegiatan(user_id=user_id, **data)
    db.session.add(k)
    db.session.flush()
    return k


def terapkan(k, data):
    for kolom, nilai in data.items():
        setattr(k, kolom, nilai)


def hapus(k):
    """Menghapus kegiatan. Agenda (deadline) yang berlangsung di kegiatan ini tetap ada,
    tetapi berubah menjadi tugas yang dikumpulkan di tanggal yang sama."""
    from models import Deadline

    for d in Deadline.query.filter_by(kegiatan_id=k.id):
        d.tempat, d.kegiatan_id = "kumpul", None
    db.session.delete(k)


def liburkan(k, tanggal):
    """Meliburkan satu kemunculan kegiatan mingguan. Mengembalikan baris KegiatanBatal."""
    if k.berulang != "mingguan":
        raise KegiatanError("Hanya kegiatan mingguan yang bisa diliburkan satu kali. Hapus saja kegiatannya.")
    if not muncul_pada(k, tanggal):
        raise KegiatanError(f"{k.judul} tidak berlangsung di tanggal itu.")
    baris = KegiatanBatal.query.filter_by(kegiatan_id=k.id, tanggal=tanggal).first()
    if baris is None:
        baris = KegiatanBatal(kegiatan_id=k.id, tanggal=tanggal)
        db.session.add(baris)
    return baris


def ke_json(k):
    return {
        "id": k.id, "judul": k.judul, "kategori": k.kategori, "tingkat": k.tingkat, "tempat": k.tempat or "",
        "berulang": k.berulang, "tanggal": k.tanggal.isoformat() if k.tanggal else None, "hari": k.hari,
        "berlaku_mulai": k.berlaku_mulai.isoformat() if k.berlaku_mulai else None,
        "berlaku_sampai": k.berlaku_sampai.isoformat() if k.berlaku_sampai else None,
        "jam_mulai": k.jam_mulai.strftime("%H:%M"), "jam_selesai": k.jam_selesai.strftime("%H:%M"),
        "catatan": k.catatan or "",
    }


# ---------------------------------------------------------------------------
# Impor .ics sebagai kegiatan
# ---------------------------------------------------------------------------

def parse_ics_kegiatan(isi_file, kategori, tingkat, hari_ini):
    """File .ics -> (baris_pratinjau, errors). Acara berulang mingguan (RRULE:FREQ=WEEKLY) menjadi
    kegiatan 'mingguan'; acara lain menjadi 'sekali'. Acara seharian dan acara yang melewati
    tengah malam dilewati dengan pesan. Baris pratinjau memakai format JSON isian API."""
    from icalendar import Calendar

    from services.jadwal import _zona_kalender

    try:
        kalender = Calendar.from_ical(isi_file)
    except Exception as e:
        return [], [f"File .ics tidak bisa dibaca: {e}"]
    zona = _zona_kalender(kalender)
    baris, errors = [], []
    for event in kalender.walk("VEVENT"):
        judul = _teks(event.get("SUMMARY")) or "(tanpa judul)"
        mulai, selesai = event.decoded("DTSTART", None), event.decoded("DTEND", None)
        if not isinstance(mulai, datetime):
            continue  # acara seharian tidak punya jam
        if not isinstance(selesai, datetime):
            durasi = event.decoded("DURATION", None)
            selesai = mulai + durasi if durasi else None
        if selesai is None:
            errors.append(f"{judul}: tidak punya jam selesai")
            continue
        if mulai.tzinfo is not None and mulai.utcoffset() == timedelta(0):
            mulai, selesai = mulai.astimezone(zona), selesai.astimezone(zona)
        if selesai.date() != mulai.date():
            errors.append(f"{judul}: melewati tengah malam, tidak diimpor")
            continue
        aturan = event.get("RRULE") or {}
        mingguan = "WEEKLY" in [str(x).upper() for x in aturan.get("FREQ", [])]
        isian = {"judul": judul[:BATAS_JUDUL], "kategori": kategori, "tingkat": tingkat,
                 "jam_mulai": mulai.strftime("%H:%M"), "jam_selesai": selesai.strftime("%H:%M"),
                 "tempat": _teks(event.get("LOCATION"))[:BATAS_TEMPAT] or None}
        if mingguan:
            sampai = (aturan.get("UNTIL") or [None])[0]
            if isinstance(sampai, datetime):
                sampai = sampai.date()
            isian.update(berulang="mingguan", hari=mulai.weekday(),
                         berlaku_mulai=max(mulai.date(), hari_ini).isoformat(),
                         berlaku_sampai=sampai.isoformat() if sampai else None)
            if sampai and sampai < hari_ini:
                continue  # rutinitas yang sudah berakhir
        else:
            if mulai.date() < hari_ini:
                continue  # acara yang sudah lewat tidak memengaruhi rencana
            isian.update(berulang="sekali", tanggal=mulai.date().isoformat())
        try:
            validasi_kegiatan(isian, hari_ini)
        except KegiatanError as e:
            errors.append(f"{judul}: {e}")
            continue
        baris.append(isian)
    return baris, errors


# ---------------------------------------------------------------------------
# Saran dari cerita check-in (tidak membuat data apa pun)
# ---------------------------------------------------------------------------

_POLA_KEGIATAN = re.compile(
    r"\b(rapat|rapat panitia|kepanitiaan|latihan|latian|shift|kerja part.?time|part.?time|freelance|"
    r"kumpul himpunan|kumpul ukm|syuro|briefing)\b(?:\s+([a-z][a-z0-9]{1,15}))?", re.IGNORECASE)
_KATEGORI_KATA = {"rapat": "organisasi", "kepanitiaan": "organisasi", "syuro": "organisasi",
                  "briefing": "organisasi", "kumpul himpunan": "organisasi", "latihan": "ukm", "latian": "ukm",
                  "kumpul ukm": "ukm", "shift": "kerja", "freelance": "kerja"}
_KATA_PENUTUP = {"tadi", "sampai", "sampe", "jam", "dan", "terus", "trus", "lagi", "yang", "di", "ke", "dari",
                 "malam", "pagi", "siang", "sore", "kemarin", "hari", "udah", "sudah", "bikin", "bareng"}


def saran_dari_cerita(cerita, judul_tercatat):
    """Kegiatan yang disebut di cerita tetapi belum tercatat -> saran {"teks", "isian"} atau None."""
    for m in _POLA_KEGIATAN.finditer(cerita or ""):
        kata = m.group(1).lower()
        lanjutan = (m.group(2) or "").lower()
        nama = kata if not lanjutan or lanjutan in _KATA_PENUTUP else f"{kata} {lanjutan}"
        if any(nama in j.lower() or j.lower() in nama for j in judul_tercatat):
            continue
        kategori = next((v for k, v in _KATEGORI_KATA.items() if kata.startswith(k)), "kerja")
        return {"teks": f"Mau tambahkan '{nama}' sebagai kegiatan?",
                "isian": {"judul": nama[:1].upper() + nama[1:], "kategori": kategori}}
    return None
