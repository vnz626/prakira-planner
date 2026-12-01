"""Kegiatan non-akademik: kemunculan, validasi, tempat deadline, bentrok, impor .ics, dan saran cerita."""

from datetime import date, time, timedelta
from types import SimpleNamespace

import pytest

from models import DEFAULT_USER_ID, Kegiatan, KegiatanBatal
from services import kegiatan as layanan
from services.kegiatan import KegiatanError

HARI_INI = date(2026, 12, 1)  # Selasa


def keg(id=1, berulang="mingguan", hari=3, tanggal=None, mulai=None, sampai=None, judul="Rapat BEM",
        jam=((19, 0), (21, 0))):
    return SimpleNamespace(id=id, judul=judul, kategori="organisasi", tingkat="normal", tempat="Sekre",
                           berulang=berulang, hari=hari, tanggal=tanggal, berlaku_mulai=mulai, berlaku_sampai=sampai,
                           jam_mulai=time(*jam[0]), jam_selesai=time(*jam[1]))


def isian(**ubah):
    data = {"judul": "Rapat BEM", "kategori": "organisasi", "tingkat": "normal", "berulang": "mingguan",
            "hari": 3, "jam_mulai": "19:00", "jam_selesai": "21:00"}
    data.update(ubah)
    return data


# ---------------------------------------------------------------------------
# Kemunculan
# ---------------------------------------------------------------------------

def test_kemunculan_sekali():
    k = keg(berulang="sekali", hari=None, tanggal=date(2026, 12, 9))
    hasil = layanan.kemunculan_dari([k], set(), HARI_INI, HARI_INI + timedelta(days=13))
    assert [x["tanggal"] for x in hasil] == [date(2026, 12, 9)]
    assert hasil[0]["menit"] == 120
    assert layanan.kemunculan_dari([k], set(), HARI_INI, date(2026, 12, 8)) == []


def test_kemunculan_mingguan_dalam_rentang_berlaku():
    k = keg(mulai=date(2026, 12, 5), sampai=date(2026, 12, 20))
    hasil = layanan.kemunculan_dari([k], set(), HARI_INI, date(2026, 12, 31))
    # Kamis 3 Des sebelum berlaku; Kamis 24 dan 31 Des sesudah berakhir
    assert [x["tanggal"] for x in hasil] == [date(2026, 12, 10), date(2026, 12, 17)]


def test_kemunculan_mingguan_tanpa_batas_dan_dibatalkan():
    k = keg()
    batal = {(1, date(2026, 12, 10))}
    hasil = layanan.kemunculan_dari([k], batal, HARI_INI, date(2026, 12, 24))
    assert [x["tanggal"] for x in hasil] == [date(2026, 12, 3), date(2026, 12, 17), date(2026, 12, 24)]
    assert not layanan.muncul_pada(k, date(2026, 12, 10), batal)
    assert layanan.muncul_pada(k, date(2026, 12, 17), batal)


def test_kemunculan_kegiatan_dari_database(db):
    rapat = Kegiatan(user_id=DEFAULT_USER_ID, judul="Rapat BEM", kategori="organisasi", berulang="mingguan", hari=3,
                     jam_mulai=time(19, 0), jam_selesai=time(21, 0), berlaku_mulai=HARI_INI)
    pleno = Kegiatan(user_id=DEFAULT_USER_ID, judul="Rapat pleno", kategori="organisasi", tingkat="berat",
                     berulang="sekali", tanggal=date(2026, 12, 9), jam_mulai=time(19, 0), jam_selesai=time(22, 0))
    lama = Kegiatan(user_id=DEFAULT_USER_ID, judul="Kepanitiaan lama", kategori="organisasi", berulang="mingguan",
                    hari=0, jam_mulai=time(16, 0), jam_selesai=time(17, 0), berlaku_sampai=date(2026, 11, 1))
    db.session.add_all([rapat, pleno, lama])
    db.session.flush()
    db.session.add(KegiatanBatal(kegiatan_id=rapat.id, tanggal=date(2026, 12, 3)))
    db.session.commit()
    hasil = layanan.kemunculan_kegiatan(DEFAULT_USER_ID, HARI_INI, date(2026, 12, 13))
    assert [(x["judul"], x["tanggal"]) for x in hasil] == [("Rapat pleno", date(2026, 12, 9)),
                                                          ("Rapat BEM", date(2026, 12, 10))]


def test_tanggal_kemunculan_untuk_pilihan_agenda():
    k = keg(sampai=date(2026, 12, 17))
    assert layanan.tanggal_kemunculan(k, HARI_INI) == [date(2026, 12, 3), date(2026, 12, 10), date(2026, 12, 17)]


# ---------------------------------------------------------------------------
# Validasi
# ---------------------------------------------------------------------------

def test_validasi_mingguan_mengisi_default_berlaku():
    data = layanan.validasi_kegiatan(isian(), HARI_INI)
    assert data["berlaku_mulai"] == HARI_INI
    assert data["berlaku_sampai"] == date(2027, 1, 31)  # akhir semester ganjil
    assert data["jam_mulai"] == time(19, 0) and data["tanggal"] is None
    # Dikirim kosong = tanpa batas
    assert layanan.validasi_kegiatan(isian(berlaku_sampai=""), HARI_INI)["berlaku_sampai"] is None


def test_validasi_sekali():
    data = layanan.validasi_kegiatan(isian(berulang="sekali", hari=None, tanggal="2026-12-09"), HARI_INI)
    assert data["tanggal"] == date(2026, 12, 9) and data["hari"] is None


@pytest.mark.parametrize("ubah, pesan", [
    (dict(jam_mulai="21:00", jam_selesai="19:00"), "tengah malam"),        # jam terbalik
    (dict(jam_mulai="22:00", jam_selesai="02:00"), "tengah malam"),        # melewati tengah malam
    (dict(jam_mulai="19:00", jam_selesai="19:10"), "15 menit"),            # terlalu singkat
    (dict(jam_mulai="05:00", jam_selesai="21:30"), "16 jam"),              # terlalu lama
    (dict(judul="  "), "Judul"),
    (dict(kategori="akademik"), "kategori"),
    (dict(tingkat="sedang"), "tingkat"),
    (dict(hari=7), "hari"),
    (dict(berulang="sekali", tanggal=None), "Tanggal"),
    (dict(berlaku_mulai="2026-12-10", berlaku_sampai="2026-12-01"), "berlaku sampai"),
    (dict(jam_mulai="7 malam"), "JJ:MM"),
])
def test_validasi_menolak_isian_tidak_valid(ubah, pesan):
    with pytest.raises(KegiatanError, match=pesan):
        layanan.validasi_kegiatan(isian(**ubah), HARI_INI)


def test_validasi_tempat_deadline():
    k = keg()
    with pytest.raises(KegiatanError, match="Pilih kegiatan"):
        layanan.validasi_tempat_deadline("organisasi", "kegiatan", None, date(2026, 12, 3))
    with pytest.raises(KegiatanError, match="tidak berlangsung"):
        layanan.validasi_tempat_deadline("organisasi", "kegiatan", k, date(2026, 12, 4))
    with pytest.raises(KegiatanError, match="hanya untuk deadline akademik"):
        layanan.validasi_tempat_deadline("organisasi", "kelas")
    with pytest.raises(KegiatanError, match="tidak berlangsung"):
        layanan.validasi_tempat_deadline("organisasi", "kegiatan", k, date(2026, 12, 3), {(1, date(2026, 12, 3))})
    layanan.validasi_tempat_deadline("organisasi", "kegiatan", k, date(2026, 12, 3))
    layanan.validasi_tempat_deadline("akademik", "kelas")
    layanan.validasi_tempat_deadline("kerja", "kumpul")


def test_bentrok_dengan_kuliah_dan_kegiatan_lain():
    data = layanan.validasi_kegiatan(isian(jam_mulai="13:30", jam_selesai="15:00"), HARI_INI)
    kuliah = [SimpleNamespace(matkul="Basis Data", hari=3, jam_mulai=time(13, 0), jam_selesai=time(15, 30))]
    lain = [{"kegiatan_id": 9, "judul": "Shift kafe", "tanggal": date(2026, 12, 3),
             "jam_mulai": time(14, 0), "jam_selesai": time(18, 0)}]
    assert layanan.bentrok(data, kuliah, lain) == [
        "Bentrok dengan Basis Data, Kamis 13.00–15.30", "Bentrok dengan Shift kafe, Kamis 14.00–18.00"]
    assert layanan.bentrok(data, [], lain, kecuali_id=9) == []


# ---------------------------------------------------------------------------
# Impor .ics
# ---------------------------------------------------------------------------

ICS = b"""BEGIN:VCALENDAR
VERSION:2.0
X-WR-TIMEZONE:Asia/Jakarta
BEGIN:VEVENT
SUMMARY:Rapat Himpunan
DTSTART;TZID=Asia/Jakarta:20261203T190000
DTEND;TZID=Asia/Jakarta:20261203T210000
RRULE:FREQ=WEEKLY;UNTIL=20270130T000000Z
LOCATION:Sekre HMIF
END:VEVENT
BEGIN:VEVENT
SUMMARY:Kontrol gigi
DTSTART;TZID=Asia/Jakarta:20261205T100000
DTEND;TZID=Asia/Jakarta:20261205T110000
END:VEVENT
BEGIN:VEVENT
SUMMARY:Begadang acara
DTSTART;TZID=Asia/Jakarta:20261206T220000
DTEND;TZID=Asia/Jakarta:20261207T020000
END:VEVENT
BEGIN:VEVENT
SUMMARY:Lomba lama
DTSTART;TZID=Asia/Jakarta:20261101T080000
DTEND;TZID=Asia/Jakarta:20261101T120000
END:VEVENT
END:VCALENDAR
"""


def test_parse_ics_kegiatan():
    baris, errors = layanan.parse_ics_kegiatan(ICS, "organisasi", "normal", HARI_INI)
    assert [b["judul"] for b in baris] == ["Rapat Himpunan", "Kontrol gigi"]
    rapat, gigi = baris
    assert (rapat["berulang"], rapat["hari"], rapat["berlaku_sampai"]) == ("mingguan", 3, "2027-01-30")
    assert (rapat["jam_mulai"], rapat["jam_selesai"], rapat["tempat"]) == ("19:00", "21:00", "Sekre HMIF")
    assert (gigi["berulang"], gigi["tanggal"]) == ("sekali", "2026-12-05")
    assert errors == ["Begadang acara: melewati tengah malam, tidak diimpor"]


# ---------------------------------------------------------------------------
# Saran dari cerita check-in
# ---------------------------------------------------------------------------

def test_saran_kegiatan_dari_cerita():
    saran = layanan.saran_dari_cerita("capek banget habis rapat panitia sampai malam", [])
    assert saran["teks"] == "Mau tambahkan 'rapat panitia' sebagai kegiatan?"
    assert saran["isian"] == {"judul": "Rapat panitia", "kategori": "organisasi"}
    # Sudah tercatat: tidak disarankan
    assert layanan.saran_dari_cerita("habis rapat panitia", ["Rapat panitia Dies"]) is None
    assert layanan.saran_dari_cerita("hari ini santai saja", []) is None
