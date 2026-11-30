"""Halaman Rencana: perapian nama, isi blok menurut tinggi, panel deadline, dan CLI rapikan-jadwal."""

import re
from datetime import date, time, timedelta

import pytest

from models import DEFAULT_USER_ID, Deadline, JadwalKuliah
from services import jadwal as layanan_jadwal
from services import rencana
from tests.conftest import senin_depan

RUANG_PANJANG = "R. AVA A/Lab. Micro, GEDUNG MEDIA, AULA dan RUANG"


# ---------------------------------------------------------------------------
# Perapian nama matkul dan ruang
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("asli, rapi", [
    ("PENGEMBANGAN APLIKASI MOBILE", "Pengembangan Aplikasi Mobile"),
    ("KECERDASAN BUATAN (AI)", "Kecerdasan Buatan (AI)"),
    ("REKAYASA PERANGKAT LUNAK DAN RPL II", "Rekayasa Perangkat Lunak dan RPL II"),
    ("  BASIS   DATA ", "Basis Data"),
    ("Basis Data Lanjut", "Basis Data Lanjut"),          # sudah campuran: tidak diubah
    ("Pemrograman WEB", "Pemrograman WEB"),
])
def test_rapikan_matkul(asli, rapi):
    assert layanan_jadwal.rapikan_matkul(asli) == rapi


def test_rapikan_ruang_merapikan_spasi_dan_kurung():
    assert layanan_jadwal.rapikan_ruang("R. Kuliah ( RF 6 ) ,  GEDUNG RF") == "R. Kuliah (RF 6), GEDUNG RF"
    assert layanan_jadwal.rapikan_ruang("   ") is None
    assert layanan_jadwal.rapikan_ruang(None) is None


@pytest.mark.parametrize("ruang, pendek", [
    ("R. Kuliah (RF 6), GEDUNG RF", "RF 6"),
    (RUANG_PANJANG, "R. AVA A"),
    ("Lab. Data Enginering, Gedung Teknik Informatika", "Lab. Data…"),
    ("A2.3", "A2.3"),
])
def test_ruang_pendek(ruang, pendek):
    hasil = layanan_jadwal.ruang_pendek(ruang)
    assert hasil == pendek
    assert len(hasil) <= 16


def test_validasi_sesi_merapikan_saat_disimpan():
    data = layanan_jadwal.validasi_sesi({"matkul": "SISTEM OPERASI", "hari": 0, "jam_mulai": "08:00",
                                         "jam_selesai": "10:00", "ruang": "Lab ( 2 )"})
    assert data["matkul"] == "Sistem Operasi"
    assert data["ruang"] == "Lab (2)"


# ---------------------------------------------------------------------------
# Isi blok menurut tinggi
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("tinggi, kelas", [(120, ""), (64, ""), (63, "pendek"), (40, "pendek"), (39, "mini"), (22, "mini")])
def test_kelas_tinggi(tinggi, kelas):
    assert rencana.kelas_tinggi(tinggi) == kelas


def test_rentang_jam_minimal_dan_mengikuti_kegiatan():
    assert rencana.rentang_jam([]) == (7, 21)
    kegiatan = [{"mulai": time(6, 30), "selesai_jam": time(22, 10)}]
    assert rencana.rentang_jam(kegiatan) == (6, 23)
    assert rencana.rentang_jam([], (time(8, 0), time(22, 0))) == (7, 22)


@pytest.fixture
def kuliah_panjang(db):
    """Kuliah 07.30-09.10 dengan nama huruf kapital dan ruang panjang (kriteria 2)."""
    j = JadwalKuliah(user_id=DEFAULT_USER_ID, matkul="PENGEMBANGAN APLIKASI MOBILE", hari=0,
                     jam_mulai=time(7, 30), jam_selesai=time(9, 10), ruang=RUANG_PANJANG)
    db.session.add(j)
    db.session.commit()
    return j


def _blok_kuliah(html, jadwal_id):
    cocok = re.search(r'<button type="button" class="blok blok-kuliah[^>]*data-jadwal-id="%d".*?</button>' % jadwal_id,
                      html, re.S)
    assert cocok, "blok kuliah tidak ditemukan di grid"
    return cocok.group(0)


def _teks(html):
    return re.sub(r"<[^>]+>", "", html).strip()


def test_blok_kuliah_ruang_panjang_tetap_menampilkan_nama(client, kuliah_panjang):
    html = client.get(f"/rencana?minggu={senin_depan().isoformat()}").get_data(as_text=True)
    blok = _blok_kuliah(html, kuliah_panjang.id)
    judul = re.search(r'<strong class="judul-blok">(.*?)</strong>', blok, re.S).group(1)
    assert "Pengembangan Aplikasi Mobile" in judul
    sub = re.search(r'<span class="blok-sub">(.*?)</span>', blok, re.S).group(1)
    assert _teks(sub) == "07.30–09.10 · R. AVA A"
    # Ruang lengkap tetap ada untuk pembaca layar dan dialog detail
    assert f"ruang {RUANG_PANJANG}" in blok
    assert "Buka detail." in blok


def test_blok_pendek_dan_mini(db, client):
    pendek = JadwalKuliah(user_id=DEFAULT_USER_ID, matkul="Etika", hari=1, jam_mulai=time(10, 0), jam_selesai=time(10, 50))
    mini = JadwalKuliah(user_id=DEFAULT_USER_ID, matkul="Mentoring", hari=2, jam_mulai=time(13, 0), jam_selesai=time(13, 30))
    db.session.add_all([pendek, mini])
    db.session.commit()
    html = client.get(f"/rencana?minggu={senin_depan().isoformat()}").get_data(as_text=True)
    b_pendek, b_mini = _blok_kuliah(html, pendek.id), _blok_kuliah(html, mini.id)
    assert " pendek " in b_pendek and "Etika" in b_pendek
    assert _teks(re.search(r'<span class="blok-sub">(.*?)</span>', b_pendek, re.S).group(1)) == "10.00–10.50"
    assert " mini " in b_mini and "Mentoring" in b_mini
    assert "blok-sub" not in b_mini


def test_hari_tanpa_kegiatan_ringkas(client, jadwal_contoh):
    data = rencana.data_minggu(senin_depan(), jadwal_contoh)
    ringkas = [h["ringkas"] for h in data["hari"]]
    assert ringkas == [False, True, False, True, True, True, True]
    assert data["tinggi_jam"] == rencana.TINGGI_JAM


# ---------------------------------------------------------------------------
# Panel deadline
# ---------------------------------------------------------------------------

def test_kelompok_deadline_urut_terdekat():
    hari_ini = date(2026, 12, 2)  # Rabu
    kartu = [{"id": i, "tanggal": hari_ini + timedelta(days=s)} for i, s in enumerate([-2, 0, 4, 6, 20])]
    kelompok = rencana.kelompok_deadline(kartu, hari_ini)
    assert [g["kunci"] for g in kelompok] == ["lewat", "minggu_ini", "minggu_depan", "nanti"]
    assert [[k["id"] for k in g["isi"]] for g in kelompok] == [[0], [1, 2], [3], [4]]


@pytest.mark.parametrize("selisih, tingkat", [(-1, "bahaya"), (0, "bahaya"), (1, "bahaya"), (2, "peringatan"),
                                              (3, "peringatan"), (4, "")])
def test_tingkat_h(selisih, tingkat):
    assert rencana.tingkat_h(selisih) == tingkat


def test_deadline_aktif_urut_menurut_tanggal_dan_jam(db):
    senin = senin_depan()
    for judul, tgl, jam in [("C", senin + timedelta(days=2), None), ("B", senin, time(20, 0)),
                            ("A", senin, time(9, 0))]:
        db.session.add(Deadline(user_id=DEFAULT_USER_ID, judul=judul, jenis="tugas", tempat="kumpul",
                                tanggal=tgl, jam=jam, bobot=2, estimasi_jam=1))
    db.session.commit()
    assert [d.judul for d in rencana.deadline_aktif_urut()] == ["A", "B", "C"]


# ---------------------------------------------------------------------------
# CLI rapikan-jadwal
# ---------------------------------------------------------------------------

def test_cli_rapikan_jadwal_bertanya_dulu(app, db, kuliah_panjang):
    runner = app.test_cli_runner()
    jumlah = JadwalKuliah.query.count()

    hasil = runner.invoke(args=["rapikan-jadwal"], input="n\n")
    assert "PENGEMBANGAN APLIKASI MOBILE  ->  Pengembangan Aplikasi Mobile" in hasil.output
    assert "Dibatalkan" in hasil.output
    db.session.expire_all()
    assert db.session.get(JadwalKuliah, kuliah_panjang.id).matkul == "PENGEMBANGAN APLIKASI MOBILE"

    hasil = runner.invoke(args=["rapikan-jadwal"], input="y\n")
    assert "1 baris jadwal dirapikan" in hasil.output
    db.session.expire_all()
    assert db.session.get(JadwalKuliah, kuliah_panjang.id).matkul == "Pengembangan Aplikasi Mobile"
    assert JadwalKuliah.query.count() == jumlah  # tidak ada baris yang dihapus

    hasil = runner.invoke(args=["rapikan-jadwal"])
    assert "sudah rapi" in hasil.output
