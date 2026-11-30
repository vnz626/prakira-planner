"""Estimasi jam persiapan dan sisa kerja (fungsi murni)."""

from datetime import date, timedelta

import pytest

from models import DEFAULT_USER_ID, Deadline, SesiPersiapan
from services import estimasi


@pytest.mark.parametrize("nilai, harap", [(1.2, 1.0), (1.25, 1.5), (1.74, 1.5), (1.75, 2.0), (6, 6.0)])
def test_bulat_setengah(nilai, harap):
    assert estimasi.bulat_setengah(nilai) == harap


def test_faktor_butuh_minimal_dua_data():
    assert estimasi.faktor_dari_riwayat([(480, 6)]) == (None, 1)
    # Deadline tanpa waktu tercatat tidak dihitung
    assert estimasi.faktor_dari_riwayat([(480, 6), (0, 6)]) == (None, 1)


def test_faktor_dari_riwayat():
    faktor, jumlah = estimasi.faktor_dari_riwayat([(480, 6), (540, 6)])
    assert jumlah == 2
    assert faktor == pytest.approx(1020 / 720)


@pytest.mark.parametrize("riwayat, harap", [([(1000, 2), (1000, 2)], 1.6), ([(10, 6), (10, 6)], 0.7)])
def test_faktor_dibatasi_0_7_sampai_1_6(riwayat, harap):
    assert estimasi.faktor_dari_riwayat(riwayat)[0] == harap


def test_sisa_jam_selesai():
    assert estimasi.sisa_jam(8, 100, 120) == 0


def test_sisa_jam_tanpa_progres():
    assert estimasi.sisa_jam(8, 0, 0) == 8
    assert estimasi.sisa_jam(8, 0, 90) == 6.5


def test_sisa_jam_progres_otomatis_mengikuti_waktu_tercatat():
    # 90 menit dari 8 jam = 19%: sisa = estimasi - terpakai, tanpa terganggu pembulatan persen
    assert estimasi.progres_otomatis(8, 90) == 19
    assert estimasi.sisa_jam(8, 19, 90) == 6.5


def test_sisa_jam_progres_direvisi_dengan_waktu_tercatat():
    # 6 jam sudah dipakai untuk 50%: total diperkirakan 12 jam, sisa 6 jam
    assert estimasi.sisa_jam(8, 50, 360) == 6


def test_sisa_jam_progres_manual_tanpa_waktu_tercatat():
    assert estimasi.sisa_jam(8, 25, 0) == 6


def test_riwayat_memakai_jam_nyata_kalau_ada(db):
    lalu = date.today() - timedelta(days=10)
    dengan = Deadline(user_id=DEFAULT_USER_ID, judul="A", jenis="tugas", tanggal=lalu, bobot=2,
                      estimasi_jam=6, selesai=True, jam_nyata=9)
    tanpa = Deadline(user_id=DEFAULT_USER_ID, judul="B", jenis="tugas", tanggal=lalu, bobot=2,
                     estimasi_jam=6, selesai=True)
    db.session.add_all([dengan, tanpa])
    db.session.flush()
    db.session.add(SesiPersiapan(user_id=DEFAULT_USER_ID, deadline=tanpa, tanggal=lalu, status="selesai",
                                 jam_mulai=__import__("datetime").time(9), jam_selesai=__import__("datetime").time(11),
                                 menit_realisasi=120))
    db.session.commit()
    assert sorted(estimasi.riwayat_jenis("tugas")) == [(120, 6), (540, 6)]
