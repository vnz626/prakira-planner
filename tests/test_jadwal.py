"""Jadwal kuliah: daftar pertemuan dan validasi sesi."""

from datetime import date, time, timedelta

import pytest

from services import jadwal


def test_daftar_pertemuan_mulai_dari_tanggal_berikutnya_yang_harinya_sama(jadwal_contoh):
    rabu = jadwal_contoh[1]  # Kecerdasan Buatan, hari Rabu
    mulai = date(2026, 12, 3)  # Kamis
    hasil = jadwal.daftar_pertemuan(rabu.id, mulai=mulai, jumlah=4)
    assert hasil == [date(2026, 12, 9) + timedelta(weeks=i) for i in range(4)]
    assert all(t.weekday() == 2 for t in hasil)


def test_daftar_pertemuan_hari_ini_ikut_kalau_harinya_sama(jadwal_contoh):
    senin = date(2026, 12, 7)
    assert jadwal.daftar_pertemuan(jadwal_contoh[0].id, mulai=senin, jumlah=1) == [senin]


def test_daftar_pertemuan_jadwal_tidak_ada(app):
    assert jadwal.daftar_pertemuan(9999) == []


def test_validasi_sesi_merapikan_isian():
    hasil = jadwal.validasi_sesi({"matkul": "  Basis Data ", "hari": "selasa", "jam_mulai": "7.00",
                                  "jam_selesai": "09:30", "ruang": " Lab 2 "})
    assert hasil == {"matkul": "Basis Data", "hari": 1, "jam_mulai": time(7, 0),
                     "jam_selesai": time(9, 30), "ruang": "Lab 2"}


@pytest.mark.parametrize("isian, pesan", [
    ({"matkul": "", "hari": "Senin", "jam_mulai": "08:00", "jam_selesai": "10:00"}, "kosong"),
    ({"matkul": "A", "hari": "Minggu", "jam_mulai": "08:00", "jam_selesai": "10:00"}, "Minggu"),
    ({"matkul": "A", "hari": "Senin", "jam_mulai": "10:00", "jam_selesai": "08:00"}, "sebelum"),
    ({"matkul": "A", "hari": "Senin", "jam_mulai": "25:00", "jam_selesai": "26:00"}, "tidak valid"),
])
def test_validasi_sesi_menolak_isian_salah(isian, pesan):
    with pytest.raises(ValueError, match=pesan):
        jadwal.validasi_sesi(isian)
