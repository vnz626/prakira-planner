"""Skor beban harian: contoh kalibrasi di arahan 2.5, hitung ganda agenda, dan alasan."""

from datetime import time, timedelta

import pytest

from models import DEFAULT_USER_ID, Deadline
from services import beban
from tests.conftest import senin_depan

R = beban.DeadlineRingkas


def skor(kuliah=0.0, persiapan=0.0, pagi=0, agenda=0, tekanan=0.0):
    _, nilai = beban.susun_skor({"jam_kuliah": kuliah, "jam_persiapan": persiapan, "kuliah_pagi": pagi,
                                 "agenda_kelas": agenda, "tekanan": tekanan})
    return nilai, beban.kategori_cuaca(nilai)["nama"]


@pytest.mark.parametrize("isian, harap", [
    (dict(persiapan=2), (1.6, "Tenang")),                                  # libur, persiapan 2 jam
    (dict(kuliah=5, persiapan=1.5, pagi=1), (5.2, "Berawan")),             # hari kuliah biasa
    (dict(kuliah=7, agenda=2), (6.2, "Hujan")),                            # kuliah 7 jam + presentasi sedang
    (dict(kuliah=7, agenda=3, pagi=1, persiapan=2), (9.8, "Badai")),       # hari terberat
])
def test_contoh_kalibrasi(isian, harap):
    assert skor(**isian) == harap


def test_skor_dibatasi_10():
    assert skor(kuliah=12, agenda=6)[0] == 10.0


def test_agenda_kelas_tidak_dihitung_dua_kali_pada_hari_h():
    hari_h = senin_depan()
    presentasi = R("Presentasi AI", hari_h, 2, "kelas")
    assert beban.beban_deadline(hari_h, [presentasi]) == 0
    assert beban.beban_deadline(hari_h - timedelta(days=1), [presentasi]) == 2
    # Tugas yang dikumpulkan tetap menekan di hari tenggatnya
    assert beban.beban_deadline(hari_h, [R("Laporan", hari_h, 2, "kumpul")]) == 2


def test_alasan_tidak_memuat_komponen_kecil():
    sumbangan = {"jam_kuliah": 3.0, "jam_persiapan": 0.4, "kuliah_pagi": 0, "agenda_kelas": 0, "tekanan": 0.45}
    assert beban.komponen_alasan(sumbangan) == ["jam_kuliah"]


def test_alasan_maksimal_dua_komponen_terbesar():
    sumbangan = {"jam_kuliah": 3.0, "jam_persiapan": 1.2, "kuliah_pagi": 1.0, "agenda_kelas": 2.0, "tekanan": 0.6}
    assert beban.komponen_alasan(sumbangan) == ["jam_kuliah", "agenda_kelas"]


def test_nama_pendek():
    assert beban.nama_pendek("Presentasi Kecerdasan Buatan", 22) == "Presentasi Kecerdasan…"
    assert beban.nama_pendek("UAS Basis Data") == "UAS Basis Data"
    assert beban.nama_pendek("Presentasi Kecerdasan Buatan", singkatan="Presentasi AI") == "Presentasi AI"


def test_skor_hari_dari_database(db, jadwal_contoh):
    rabu = senin_depan() + timedelta(days=2)
    ai = jadwal_contoh[1]
    db.session.add(Deadline(user_id=DEFAULT_USER_ID, judul="Presentasi Kecerdasan Buatan", singkatan="Presentasi AI",
                            jenis="presentasi", tempat="kelas", jadwal_id=ai.id, jam=time(10, 0), tanggal=rabu,
                            bobot=2, estimasi_jam=4))
    db.session.commit()
    h = beban.skor_hari(rabu)
    # Kuliah 3 jam (0,6 x 3 = 1,8) + presentasi bobot 2 = 3,8
    assert h["skor"] == 3.8
    assert h["alasan"] == "Presentasi AI + kuliah 3 jam"
    assert h["alasan_lengkap"] == "Presentasi Kecerdasan Buatan + kuliah 3 jam"
