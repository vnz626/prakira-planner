"""Skor beban harian dan prakiraan cuaca berbasis aturan.

Prakiraan ini tidak butuh data historis: begitu jadwal kuliah dan deadline diisi,
7 hari ke depan langsung bisa diprakirakan.

    skor = jam_kuliah + jam_persiapan + 1,0 x kuliah_pagi + 1,0 x agenda_kelas + 0,5 x tekanan
    skor dibatasi 0 - 10

- jam_kuliah    : total jam kuliah hari itu (jam bertumpuk dihitung sekali)
- jam_persiapan : total durasi sesi persiapan hari itu (tabel sesi_persiapan, tahap rencana)
- kuliah_pagi   : 1 jika ada kuliah yang mulai sebelum 08.00
- agenda_kelas  : jumlah bobot agenda di kelas (presentasi/kuis/ujian) hari itu
- tekanan       : jumlah bobot deadline / jarak hari, untuk deadline dalam 14 hari

Bobot 1,0 dan 0,5 adalah titik awal dan bisa disetel lewat konstanta BOBOT.
"""

from datetime import date, timedelta

from models import DEFAULT_USER_ID, Deadline
from services import jadwal as layanan_jadwal

SKOR_MAKS = 10.0
JENDELA_DEADLINE = 14  # hari; deadline lebih jauh dari ini belum dianggap menekan
HARI_PERINGATAN = 3  # hari Badai dalam 3 hari ke depan memunculkan peringatan

BOBOT = {
    "jam_kuliah": 1.0,
    "jam_persiapan": 1.0,
    "kuliah_pagi": 1.0,
    "agenda_kelas": 1.0,
    "tekanan": 0.5,
}

# (batas atas skor, nama, kunci, warna teks/ikon)
KATEGORI_CUACA = [
    (4, "Tenang", "tenang", "#0F6E56"),
    (6, "Berawan", "berawan", "#185FA5"),
    (8, "Hujan", "hujan", "#854F0B"),
    (SKOR_MAKS, "Badai", "badai", "#993C1D"),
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


def deadline_aktif(user_id=DEFAULT_USER_ID):
    """Deadline yang belum selesai sebagai list (judul, tanggal, bobot)."""
    query = Deadline.query.filter_by(user_id=user_id, selesai=False)
    return [(d.judul, d.tanggal, d.bobot) for d in query]


def beban_deadline(tanggal, daftar_deadline):
    """Jumlah bobot deadline dibagi jaraknya (hari H dihitung berjarak 1 supaya tidak dibagi nol)."""
    total = 0.0
    for _, tgl, bobot in daftar_deadline:
        jarak = (tgl - tanggal).days
        if 0 <= jarak <= JENDELA_DEADLINE:
            total += bobot / max(jarak, 1)
    return round(total, 3)


def deadline_terberat(tanggal, daftar_deadline):
    """Deadline yang paling menekan pada tanggal itu, sebagai teks 'H-1 UTS Basis Data'."""
    kandidat = []
    for judul, tgl, bobot in daftar_deadline:
        jarak = (tgl - tanggal).days
        if 0 <= jarak <= JENDELA_DEADLINE:
            kandidat.append((bobot / max(jarak, 1), -jarak, judul))
    if not kandidat:
        return None
    _, minus_jarak, judul = max(kandidat)
    return f"tenggat {judul}" if minus_jarak == 0 else f"H-{-minus_jarak} {judul}"


def _teks_komponen(nama, nilai, tanggal, daftar_deadline, jam_pertama):
    """Teks alasan singkat untuk satu komponen skor."""
    if nama == "jam_kuliah":
        return f"kuliah {angka(nilai)} jam"
    if nama == "jam_persiapan":
        return f"persiapan {angka(nilai)} jam"
    if nama == "kuliah_pagi":
        return f"kuliah pagi {jam_pertama.strftime('%H.%M')}" if jam_pertama else "kuliah pagi"
    if nama == "agenda_kelas":
        return "agenda di kelas"
    if nama == "tekanan":
        return deadline_terberat(tanggal, daftar_deadline) or "deadline mendekat"
    return nama


def skor_hari(tanggal, user_id=DEFAULT_USER_ID, jadwal=None, daftar_deadline=None):
    """Skor beban satu hari beserta komponen, cuaca, dan alasan singkatnya.

    `jadwal` dan `daftar_deadline` boleh diisi supaya tidak query ulang saat dipanggil berkali-kali.
    """
    if jadwal is None:
        jadwal = layanan_jadwal.jadwal_semester(layanan_jadwal.semester_aktif(user_id), user_id)
    if daftar_deadline is None:
        daftar_deadline = deadline_aktif(user_id)

    kuliah = layanan_jadwal.hitung_beban_kuliah(tanggal, user_id, jadwal)
    komponen = {
        "jam_kuliah": float(kuliah["jam_kuliah"]),
        "jam_persiapan": 0.0,  # diisi dari sesi_persiapan di tahap rencana
        "kuliah_pagi": float(kuliah["kuliah_pagi"]),
        "agenda_kelas": 0.0,  # diisi dari deadline berjenis agenda kelas di tahap rencana
        "tekanan": beban_deadline(tanggal, daftar_deadline),
    }
    sumbangan = {k: round(BOBOT[k] * v, 2) for k, v in komponen.items()}
    skor = round(min(max(sum(sumbangan.values()), 0.0), SKOR_MAKS), 1)

    sesi = [j.jam_mulai for j in jadwal if j.hari == tanggal.weekday()]
    jam_pertama = min(sesi) if sesi else None
    terbesar = sorted((k for k in sumbangan if sumbangan[k] > 0), key=lambda k: -sumbangan[k])[:2]
    if terbesar:
        alasan = " + ".join(_teks_komponen(k, komponen[k], tanggal, daftar_deadline, jam_pertama)
                            for k in terbesar)
    else:
        alasan = "libur kuliah, tanpa deadline dekat"

    cuaca = kategori_cuaca(skor)
    return {
        "tanggal": tanggal.isoformat(),
        "hari": layanan_jadwal.NAMA_HARI[tanggal.weekday()],
        "skor": skor,
        "cuaca_nama": cuaca["nama"],
        "cuaca_kunci": cuaca["kunci"],
        "cuaca_warna": cuaca["warna"],
        "alasan": alasan,
        "komponen": {k: round(v, 2) for k, v in komponen.items()},
        "sumbangan": sumbangan,
        "jam_pertama": jam_pertama.strftime("%H.%M") if jam_pertama else None,
        "deadline": deadline_terberat(tanggal, daftar_deadline),
    }


def prakiraan_beban(mulai=None, jumlah_hari=7, user_id=DEFAULT_USER_ID):
    """Prakiraan cuaca beban untuk `jumlah_hari` mulai `mulai` (default hari ini)."""
    mulai = mulai or date.today()
    jadwal = layanan_jadwal.jadwal_semester(layanan_jadwal.semester_aktif(user_id), user_id)
    daftar_deadline = deadline_aktif(user_id)
    hari = [skor_hari(mulai + timedelta(days=i), user_id, jadwal, daftar_deadline)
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
