"""Indikator beban: contoh di arahan Workload 3.6, urutan segmen, jam setara, alasan, dan level."""

from datetime import date, time, timedelta
from types import SimpleNamespace

import pytest

from models import DEFAULT_USER_ID, Deadline, Kegiatan
from services import beban
from tests.conftest import senin_depan

R = beban.DeadlineRingkas
HARI = date(2026, 12, 8)  # Selasa


def kuliah(mulai, selesai, matkul="Matkul"):
    return SimpleNamespace(matkul=matkul, hari=HARI.weekday(), jam_mulai=time(*mulai), jam_selesai=time(*selesai))


def kegiatan(judul, mulai, selesai, tingkat="normal", kategori="organisasi"):
    m, s = time(*mulai), time(*selesai)
    return {"kegiatan_id": hash(judul) % 1000, "judul": judul, "kategori": kategori, "tingkat": tingkat,
            "tempat": None, "tanggal": HARI, "jam_mulai": m, "jam_selesai": s,
            "menit": s.hour * 60 + s.minute - m.hour * 60 - m.minute, "berulang": "mingguan"}


def hitung(daftar_kuliah=(), daftar_kegiatan=(), persiapan=0.0, agenda=(), kumpul=(), deadline=(), jam_aktif=12.0):
    isi = beban.isi_hari(list(daftar_kuliah), list(daftar_kegiatan), persiapan)
    setara = beban.setara_hari(HARI, list(daftar_kuliah), list(daftar_kegiatan), list(agenda), list(kumpul),
                               list(deadline))
    return beban.susun_beban(HARI, jam_aktif, isi, setara)


# ---------------------------------------------------------------------------
# Contoh 3.6 (jam aktif 12)
# ---------------------------------------------------------------------------

def test_contoh_sabtu_santai():
    h = hitung(daftar_kegiatan=[kegiatan("Futsal", (16, 0), (17, 30), "memulihkan", "ukm")], persiapan=2)
    assert (h["persen"], h["level"]) == (17, "longgar")
    assert h["jam_terisi"] == 2 and h["jam_memulihkan"] == 1.5


def test_contoh_senin_biasa():
    h = hitung([kuliah((8, 0), (13, 0))], persiapan=2)
    assert (h["persen"], h["level"]) == (58, "normal")


def test_contoh_selasa_kuliah_pagi_dan_rapat():
    h = hitung([kuliah((7, 0), (12, 0))], [kegiatan("Rapat BEM", (19, 0), (21, 0))], persiapan=1.5)
    assert h["jam_efektif"] == 8.5
    assert sum(x["jam"] for x in h["setara"]) == 1
    assert (h["persen"], h["level"]) == (79, "padat")
    assert h["alasan"] == "kuliah 5 jam + rapat BEM 2 jam"
    assert h["catatan"] == "+ kuliah pagi 07.00"


def test_contoh_rabu_penuh():
    h = hitung([kuliah((8, 0), (15, 0))], [kegiatan("Rapat panitia", (19, 0), (21, 0), "berat")], persiapan=1,
               agenda=[R("Presentasi AI", HARI, 2, "kelas")])
    assert h["jam_efektif"] == pytest.approx(10.4)
    assert sum(x["jam"] for x in h["setara"]) == 1.5
    assert (h["persen"], h["level"]) == (99, "penuh")
    assert h["catatan"] == "+ presentasi AI"


def test_contoh_kamis_kerja():
    h = hitung([kuliah((9, 0), (11, 30))], [kegiatan("Shift kafe", (13, 0), (18, 0), "berat", "kerja")])
    assert h["jam_efektif"] == 8.5
    assert (h["persen"], h["level"]) == (71, "padat")


# ---------------------------------------------------------------------------
# Aturan
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("persen, level", [(0, "longgar"), (40, "longgar"), (41, "normal"), (65, "normal"),
                                           (66, "padat"), (85, "padat"), (86, "penuh"), (140, "penuh")])
def test_level_beban(persen, level):
    assert beban.level_beban(persen) == level


def test_urutan_segmen_tetap():
    h = hitung([kuliah((8, 0), (10, 0))],
               [kegiatan("Freelance", (13, 0), (14, 0), kategori="kerja"),
                kegiatan("Rapat", (15, 0), (16, 0)),
                kegiatan("Arisan", (17, 0), (18, 0), kategori="pribadi"),
                kegiatan("Paduan suara", (19, 0), (20, 0), "ringan", "ukm")],
               persiapan=1, kumpul=[(R("Laporan", HARI, 2), time(20, 0))])
    assert [s["kategori"] for s in h["segmen"]] == ["akademik", "organisasi", "kerja", "ukm", "pribadi",
                                                    "persiapan", "setara"]


def test_memulihkan_tidak_menambah_persen():
    tanpa = hitung([kuliah((8, 0), (13, 0))])
    dengan = hitung([kuliah((8, 0), (13, 0))], [kegiatan("Futsal", (16, 0), (18, 0), "memulihkan", "ukm")])
    assert tanpa["persen"] == dengan["persen"]
    assert all(s["kategori"] != "ukm" for s in dengan["segmen"])
    assert dengan["jam_memulihkan"] == 2


def test_kegiatan_pagi_memulihkan_bukan_beban_pagi():
    h = hitung(daftar_kegiatan=[kegiatan("Lari", (6, 0), (7, 0), "memulihkan", "ukm")])
    assert h["persen"] == 0 and not h["setara"]


def test_agenda_dan_tenggat_hari_h_tidak_dihitung_ganda():
    presentasi = R("Presentasi AI", HARI, 2, "kelas")
    laporan = R("Laporan", HARI, 2, "kumpul")
    # Hari H: hanya jam setara agenda/tenggat, tanpa tekanan
    assert beban.beban_deadline(HARI, [presentasi, laporan]) == 0
    h = hitung(agenda=[presentasi], kumpul=[(laporan, time(20, 0))], deadline=[presentasi, laporan])
    assert [x["teks"] for x in h["setara"]] == ["presentasi AI", "tenggat laporan 20.00"]
    assert sum(x["jam"] for x in h["setara"]) == 2.5
    # Sehari sebelumnya: tekanan bobot/jarak
    assert beban.beban_deadline(HARI - timedelta(days=1), [presentasi, laporan]) == 4


def test_tekanan_dibatasi_dan_hanya_7_hari():
    jauh = R("UAS Jauh", HARI + timedelta(days=8), 3)
    assert beban.beban_deadline(HARI, [jauh]) == 0
    berat = [R(f"Ujian {i}", HARI + timedelta(days=1), 3) for i in range(4)]
    h = hitung(deadline=berat)
    assert h["setara"][0]["jam"] == 1.5
    assert h["setara"][0]["teks"] == "Ujian 0 H-1"


def test_lebih_dari_100_persen_tetap_penuh():
    h = hitung([kuliah((7, 0), (17, 0))], [kegiatan("Shift", (18, 0), (22, 0), "berat", "kerja")])
    assert h["persen"] > 100
    assert h["level"] == "penuh"
    assert h["keterangan"] == "melebihi jam aktif 3,8 jam"


def test_alasan_dua_kontributor_terbesar_dan_catatan():
    h = hitung([kuliah((8, 0), (10, 0))], [kegiatan("Rapat BEM", (13, 0), (16, 0))], persiapan=1,
               kumpul=[(R("Laporan Praktikum Basis Data", HARI, 1), time(23, 59))])
    assert h["alasan"] == "rapat BEM 3 jam + kuliah 2 jam"
    assert h["catatan"] == "+ tenggat laporan Praktikum… 23.59"
    # Jam setara di bawah 0,5 jam tidak disebut
    kecil = hitung([kuliah((8, 0), (10, 0))], deadline=[R("Kuis", HARI + timedelta(days=6), 1)])
    assert kecil["catatan"] == ""


def test_hari_kosong():
    h = hitung()
    assert (h["persen"], h["level"], h["alasan"]) == (0, "longgar", "tanpa kegiatan")


def test_jam_aktif_mengubah_persen():
    assert hitung([kuliah((8, 0), (13, 0))], persiapan=2, jam_aktif=14)["persen"] == 50


def test_nama_pendek():
    assert beban.nama_pendek("Presentasi Kecerdasan Buatan", 22) == "Presentasi Kecerdasan…"
    assert beban.nama_pendek("UAS Basis Data") == "UAS Basis Data"
    assert beban.nama_pendek("Presentasi Kecerdasan Buatan", singkatan="Presentasi AI") == "Presentasi AI"


# ---------------------------------------------------------------------------
# Dari database
# ---------------------------------------------------------------------------

def test_beban_hari_dari_database(db, jadwal_contoh):
    rabu = senin_depan() + timedelta(days=2)
    ai = jadwal_contoh[1]
    db.session.add(Deadline(user_id=DEFAULT_USER_ID, judul="Presentasi Kecerdasan Buatan", singkatan="Presentasi AI",
                            jenis="presentasi", tempat="kelas", jadwal_id=ai.id, jam=time(10, 0), tanggal=rabu,
                            bobot=2, estimasi_jam=4))
    db.session.add(Kegiatan(user_id=DEFAULT_USER_ID, judul="Rapat BEM", kategori="organisasi", tingkat="normal",
                            berulang="mingguan", hari=2, jam_mulai=time(19, 0), jam_selesai=time(21, 0),
                            berlaku_mulai=rabu - timedelta(days=14)))
    db.session.commit()
    h = beban.beban_hari(rabu)
    # Kuliah 3 jam + rapat 2 jam + presentasi 0,75 x 2 = 6,5 jam dari 12
    assert h["persen"] == 54
    assert h["level"] == "normal"
    assert h["alasan"] == "kuliah 3 jam + rapat BEM 2 jam"
    assert h["catatan"] == "+ presentasi AI"
    assert h["komponen"]["jam_kegiatan_efektif"] == 2
    assert [s["kategori"] for s in h["segmen"]] == ["akademik", "organisasi", "setara"]


def test_prakiraan_beban_tujuh_hari(db, jadwal_contoh):
    hasil = beban.prakiraan_beban(senin_depan())
    assert len(hasil["hari"]) == 7
    assert hasil["terberat"]["hari"] == "Rabu"
    assert {h["level"] for h in hasil["hari"]} <= {"longgar", "normal", "padat", "penuh"}
