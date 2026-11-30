"""Skor beban harian dan prakiraan cuaca berbasis aturan.

Prakiraan ini tidak butuh data historis: begitu jadwal kuliah dan deadline diisi,
7 hari ke depan langsung bisa diprakirakan.

    skor = 0,6 x jam_kuliah + 0,8 x jam_persiapan + 1,0 x kuliah_pagi
           + 1,0 x agenda_kelas + 0,5 x tekanan
    skor dibatasi 0 - 10

- jam_kuliah    : total jam kuliah hari itu (jam bertumpuk dihitung sekali)
- jam_persiapan : total durasi sesi persiapan hari itu (yang direncanakan dan yang selesai)
- kuliah_pagi   : 1 jika ada kuliah yang mulai sebelum 08.00
- agenda_kelas  : jumlah bobot agenda di kelas (presentasi/kuis/ujian) hari itu
- tekanan       : jumlah bobot deadline / jarak hari, untuk deadline dalam 14 hari.
                  Agenda di kelas tidak dihitung pada hari H-nya (sudah masuk agenda_kelas).

Bobot jam diturunkan (kuliah 0,6; persiapan 0,8) supaya hari kuliah biasa tidak selalu tampil
sebagai Hujan; Hujan untuk hari padat, Badai untuk hari dengan agenda berat atau tenggat.
Sebarannya bisa diperiksa dengan `flask sebaran-cuaca`. Bobot disetel lewat konstanta BOBOT.
"""

from datetime import time, timedelta
from typing import NamedTuple, Optional

from models import DEFAULT_USER_ID, Deadline, SesiPersiapan
from services import jadwal as layanan_jadwal
from services import waktu

SKOR_MAKS = 10.0
JENDELA_DEADLINE = 14  # hari; deadline lebih jauh dari ini belum dianggap menekan
HARI_PERINGATAN = 3  # hari Badai dalam 3 hari ke depan memunculkan peringatan

BOBOT = {
    "jam_kuliah": 0.6,
    "jam_persiapan": 0.8,
    "kuliah_pagi": 1.0,
    "agenda_kelas": 1.0,  # dikali bobot agenda (1-3)
    "tekanan": 0.5,
}
MIN_SUMBANGAN_ALASAN = 0.5  # komponen yang lebih kecil dari ini tidak disebut sebagai alasan
PANJANG_NAMA = 22  # karakter nama deadline di dalam alasan

# (batas atas skor, nama, kunci, warna teks/ikon)
KATEGORI_CUACA = [
    (4, "Tenang", "tenang", "#0F7A5C"),
    (6, "Berawan", "berawan", "#2F6FB3"),
    (8, "Hujan", "hujan", "#9A5A05"),
    (SKOR_MAKS, "Badai", "badai", "#B23E1E"),
]


def angka(x):
    """1.0 -> '1', 3.5 -> '3,5' (format Indonesia)."""
    x = round(float(x), 1)
    return str(int(x)) if x == int(x) else str(x).replace(".", ",")


def kategori_cuaca(skor):
    """Skor 0-10 -> {"nama", "kunci", "warna"}."""
    for batas, nama, kunci, warna in KATEGORI_CUACA:
        if skor <= batas:
            return {"nama": nama, "kunci": kunci, "warna": warna}
    _, nama, kunci, warna = KATEGORI_CUACA[-1]
    return {"nama": nama, "kunci": kunci, "warna": warna}


class DeadlineRingkas(NamedTuple):
    """Data deadline yang dibutuhkan rumus skor (tanpa objek database)."""

    judul: str
    tanggal: object  # date
    bobot: int
    tempat: str = "kumpul"  # "kelas" atau "kumpul"
    singkatan: Optional[str] = None


def ringkas(d):
    return DeadlineRingkas(d.judul, d.tanggal, d.bobot, d.tempat, d.singkatan)


def nama_pendek(judul, maks=PANJANG_NAMA, singkatan=None):
    """Singkatan buatan pengguna kalau ada; kalau tidak, judul dipotong di batas kata + "…"."""
    if singkatan:
        return singkatan
    judul = " ".join(judul.split())
    if len(judul) <= maks:
        return judul
    hasil = ""
    for kata in judul.split(" "):
        calon = f"{hasil} {kata}".strip()
        if len(calon) > maks - 1:
            break
        hasil = calon
    return (hasil or judul[: maks - 1]) + "…"


def deadline_aktif(user_id=DEFAULT_USER_ID):
    """Deadline yang belum selesai sebagai list DeadlineRingkas."""
    return [ringkas(d) for d in Deadline.query.filter_by(user_id=user_id, selesai=False)]


def _menekan(tanggal, daftar_deadline):
    """(tekanan, jarak, deadline) untuk setiap deadline yang menekan pada tanggal itu."""
    for d in daftar_deadline:
        jarak = (d.tanggal - tanggal).days
        # Agenda di kelas pada hari H sudah dihitung sebagai agenda_kelas
        if 0 <= jarak <= JENDELA_DEADLINE and not (jarak == 0 and d.tempat == "kelas"):
            yield d.bobot / max(jarak, 1), jarak, d


def beban_deadline(tanggal, daftar_deadline):
    """Jumlah bobot deadline dibagi jaraknya (hari H dihitung berjarak 1 supaya tidak dibagi nol)."""
    return round(sum(nilai for nilai, _, _ in _menekan(tanggal, daftar_deadline)), 3)


def deadline_terberat(tanggal, daftar_deadline, maks=PANJANG_NAMA):
    """Deadline yang paling menekan pada tanggal itu, sebagai teks 'H-1 UTS Basis Data'."""
    kandidat = list(_menekan(tanggal, daftar_deadline))
    if not kandidat:
        return None
    _, jarak, d = max(kandidat, key=lambda x: (x[0], -x[1]))
    nama = nama_pendek(d.judul, maks, d.singkatan if maks == PANJANG_NAMA else None)
    return f"tenggat {nama}" if jarak == 0 else f"H-{jarak} {nama}"


def jam_persiapan_per_hari(mulai, jumlah_hari, user_id=DEFAULT_USER_ID):
    """{tanggal: jam persiapan} untuk sesi yang direncanakan atau selesai."""
    sesi = SesiPersiapan.query.filter(
        SesiPersiapan.user_id == user_id, SesiPersiapan.status != "terlewat",
        SesiPersiapan.tanggal >= mulai, SesiPersiapan.tanggal < mulai + timedelta(days=jumlah_hari))
    hasil = {}
    for s in sesi:
        menit = s.menit_realisasi if s.status == "selesai" and s.menit_realisasi else s.menit
        hasil[s.tanggal] = hasil.get(s.tanggal, 0) + menit / 60
    return hasil


def agenda_per_hari(mulai, jumlah_hari, user_id=DEFAULT_USER_ID):
    """{tanggal: [DeadlineRingkas]} untuk agenda yang terjadi di kelas."""
    daftar = Deadline.query.filter(
        Deadline.user_id == user_id, Deadline.tempat == "kelas",
        Deadline.tanggal >= mulai, Deadline.tanggal < mulai + timedelta(days=jumlah_hari))
    hasil = {}
    for d in daftar:
        hasil.setdefault(d.tanggal, []).append(ringkas(d))
    return hasil


def kumpul_per_hari(mulai, jumlah_hari, user_id=DEFAULT_USER_ID):
    """{tanggal: [(DeadlineRingkas, jam)]} tugas yang dikumpulkan, satu query untuk banyak hari."""
    daftar = Deadline.query.filter(
        Deadline.user_id == user_id, Deadline.tempat == "kumpul", Deadline.selesai.is_(False),
        Deadline.tanggal >= mulai, Deadline.tanggal < mulai + timedelta(days=jumlah_hari))
    hasil = {}
    for d in daftar:
        hasil.setdefault(d.tanggal, []).append((ringkas(d), d.jam or time(23, 59)))
    return hasil


def _teks_komponen(nama, nilai, tanggal, daftar_deadline, jam_pertama, agenda=(), kumpul=(), pendek=True):
    """Teks alasan untuk satu komponen skor. `pendek=False` memakai judul lengkap."""
    sebut = (lambda d: nama_pendek(d.judul, singkatan=d.singkatan)) if pendek else (lambda d: d.judul)
    if nama == "jam_kuliah":
        return f"kuliah {angka(nilai)} jam"
    if nama == "jam_persiapan":
        return f"persiapan {angka(nilai)} jam"
    if nama == "kuliah_pagi":
        return f"kuliah pagi {jam_pertama.strftime('%H.%M')}" if jam_pertama else "kuliah pagi"
    if nama == "agenda_kelas":
        return " dan ".join(sebut(d) for d in agenda) or "agenda di kelas"
    if nama == "tekanan":
        if kumpul:
            d, jam = kumpul[0]
            return f"tenggat {sebut(d)} {jam.strftime('%H.%M')}"
        maks = PANJANG_NAMA if pendek else 150
        return deadline_terberat(tanggal, daftar_deadline, maks) or "deadline mendekat"
    return nama


def susun_skor(komponen):
    """Fungsi murni: komponen -> (sumbangan per komponen, skor 0-10)."""
    sumbangan = {k: round(BOBOT[k] * v, 2) for k, v in komponen.items()}
    return sumbangan, round(min(max(sum(sumbangan.values()), 0.0), SKOR_MAKS), 1)


def komponen_alasan(sumbangan):
    """Maksimal dua komponen terbesar yang cukup berarti untuk disebut."""
    berarti = (k for k in sumbangan if sumbangan[k] >= MIN_SUMBANGAN_ALASAN)
    return sorted(berarti, key=lambda k: -sumbangan[k])[:2]


def skor_hari(tanggal, user_id=DEFAULT_USER_ID, jadwal=None, daftar_deadline=None,
              persiapan=None, agenda=None, kumpul=None):
    """Skor beban satu hari beserta komponen, cuaca, dan alasan singkatnya.

    `jadwal`, `daftar_deadline`, `persiapan`, `agenda`, dan `kumpul` boleh diisi (hasil fungsi
    *_per_hari) supaya tidak query ulang saat dipanggil untuk banyak hari.
    """
    if jadwal is None:
        jadwal = layanan_jadwal.jadwal_semester(layanan_jadwal.semester_aktif(user_id), user_id)
    if daftar_deadline is None:
        daftar_deadline = deadline_aktif(user_id)
    if persiapan is None:
        persiapan = jam_persiapan_per_hari(tanggal, 1, user_id)
    if agenda is None:
        agenda = agenda_per_hari(tanggal, 1, user_id)
    if kumpul is None:
        kumpul = kumpul_per_hari(tanggal, 1, user_id)
    agenda_hari = agenda.get(tanggal, [])

    kuliah = layanan_jadwal.hitung_beban_kuliah(tanggal, user_id, jadwal)
    komponen = {
        "jam_kuliah": float(kuliah["jam_kuliah"]),
        "jam_persiapan": float(persiapan.get(tanggal, 0)),
        "kuliah_pagi": float(kuliah["kuliah_pagi"]),
        "agenda_kelas": float(sum(d.bobot for d in agenda_hari)),
        "tekanan": beban_deadline(tanggal, daftar_deadline),
    }
    sumbangan, skor = susun_skor(komponen)

    sesi = [j.jam_mulai for j in jadwal if j.hari == tanggal.weekday()]
    jam_pertama = min(sesi) if sesi else None
    disebut = komponen_alasan(sumbangan)
    if disebut:
        kumpul_hari = kumpul.get(tanggal, [])
        alasan, alasan_lengkap = (
            " + ".join(_teks_komponen(k, komponen[k], tanggal, daftar_deadline, jam_pertama,
                                      agenda_hari, kumpul_hari, pendek) for k in disebut)
            for pendek in (True, False))
    else:
        alasan = alasan_lengkap = ("beban ringan" if skor > 0 else "libur kuliah, tanpa deadline dekat")

    cuaca = kategori_cuaca(skor)
    return {
        "tanggal": tanggal.isoformat(),
        "hari": layanan_jadwal.NAMA_HARI[tanggal.weekday()],
        "skor": skor,
        "cuaca_nama": cuaca["nama"],
        "cuaca_kunci": cuaca["kunci"],
        "cuaca_warna": cuaca["warna"],
        "alasan": alasan,
        "alasan_lengkap": alasan_lengkap,
        "komponen": {k: round(v, 2) for k, v in komponen.items()},
        "sumbangan": sumbangan,
        "jam_pertama": jam_pertama.strftime("%H.%M") if jam_pertama else None,
        "deadline": deadline_terberat(tanggal, daftar_deadline),
        "agenda": [nama_pendek(d.judul, singkatan=d.singkatan) for d in agenda_hari],
    }


def prakiraan_beban(mulai=None, jumlah_hari=7, user_id=DEFAULT_USER_ID):
    """Prakiraan cuaca beban untuk `jumlah_hari` mulai `mulai` (default hari ini)."""
    mulai = mulai or waktu.hari_ini()
    jadwal = layanan_jadwal.jadwal_semester(layanan_jadwal.semester_aktif(user_id), user_id)
    daftar_deadline = deadline_aktif(user_id)
    persiapan = jam_persiapan_per_hari(mulai, jumlah_hari, user_id)
    agenda = agenda_per_hari(mulai, jumlah_hari, user_id)
    kumpul = kumpul_per_hari(mulai, jumlah_hari, user_id)
    hari = [skor_hari(mulai + timedelta(days=i), user_id, jadwal, daftar_deadline, persiapan, agenda, kumpul)
            for i in range(jumlah_hari)]
    terberat = max(hari, key=lambda h: h["skor"])
    return {
        "hari": hari,
        "terberat": {k: terberat[k] for k in ("tanggal", "hari", "skor", "cuaca_nama", "cuaca_kunci", "alasan")},
        "ada_data": bool(jadwal or daftar_deadline),
    }


def peringatan_dini(prakiraan):
    """Hari Badai dalam 3 hari ke depan (hari ini sampai lusa)."""
    return [h for h in prakiraan["hari"][:HARI_PERINGATAN] if h["cuaca_kunci"] == "badai"]
