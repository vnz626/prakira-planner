"""Penjadwal greedy dan helper slot waktu (fungsi murni)."""

from datetime import date, time, timedelta

from services import penjadwal
from services.penjadwal import JEDA_ANTAR_SESI, JEDA_SETELAH_KULIAH, sibuk_sesi

AWAL = date(2026, 12, 7)  # Senin


def hari(sibuk=(), buka=8 * 60, tutup=22 * 60, kapasitas=240, libur=False, beban=0):
    return {"kapasitas": kapasitas, "beban": beban, "skor": beban, "stres": None, "libur": libur,
            "buka": buka, "tutup": tutup, "sibuk": list(sibuk), "awal": True}


def tugas(id, sisa, akhir, urutan=None, jam_akhir=None):
    return {"id": id, "sisa": sisa, "akhir": akhir, "jam_akhir": jam_akhir,
            "tenggat": akhir + timedelta(days=1), "bobot": 2, "urutan": urutan or (akhir, id)}


class DeadlinePalsu:
    def __init__(self, tempat, tanggal, jam=None):
        self.tempat, self.tanggal, self.jam = tempat, tanggal, jam


# ---------------------------------------------------------------------------
# cari_slot
# ---------------------------------------------------------------------------

def test_cari_slot_menghindari_kuliah_dan_jeda_setelahnya():
    kuliah = (8 * 60, 10 * 60 + JEDA_SETELAH_KULIAH)  # kuliah 08.00-10.00 + jeda
    assert penjadwal.cari_slot(hari([kuliah]), 60) == 10 * 60 + 30


def test_cari_slot_memberi_jeda_antar_sesi_di_kedua_sisi():
    sesi = sibuk_sesi(10 * 60, 11 * 60)  # sesi 10.00-11.00
    h = hari([sesi], buka=9 * 60)
    # 09.00-10.00 berdempetan dengan awal sesi, jadi slot pertama baru 11.30
    assert penjadwal.cari_slot(h, 60) == 11 * 60 + JEDA_ANTAR_SESI
    # Sesi 30 menit masih muat 09.00-09.30 (jeda 30 menit sebelum 10.00)
    assert penjadwal.cari_slot(h, 30) == 9 * 60


def test_cari_slot_menghormati_batas_jam_tenggat():
    assert penjadwal.cari_slot(hari(), 120, selesai_maks=9 * 60) is None
    assert penjadwal.cari_slot(hari(), 60, selesai_maks=9 * 60) == 8 * 60


# ---------------------------------------------------------------------------
# batas_deadline
# ---------------------------------------------------------------------------

def test_batas_deadline_kelas_selesai_h_min_1():
    assert penjadwal.batas_deadline(DeadlinePalsu("kelas", AWAL, time(10, 0))) == (AWAL - timedelta(days=1), None)


def test_batas_deadline_kumpul_satu_jam_sebelum_tenggat():
    assert penjadwal.batas_deadline(DeadlinePalsu("kumpul", AWAL, time(20, 0))) == (AWAL, 19 * 60)
    # Tanpa jam: dianggap 23.59
    assert penjadwal.batas_deadline(DeadlinePalsu("kumpul", AWAL)) == (AWAL, 23 * 60 - 1)


# ---------------------------------------------------------------------------
# susun_greedy
# ---------------------------------------------------------------------------

def test_greedy_mendahulukan_tenggat_terdekat():
    # Satu hari, kapasitas hanya cukup untuk satu deadline: yang tenggatnya lebih dekat menang
    hari_hari = {AWAL: hari(kapasitas=60)}
    sesi, kurang = penjadwal.susun_greedy(
        [tugas(1, 60, AWAL, urutan=(AWAL + timedelta(days=5), 1)), tugas(2, 60, AWAL, urutan=(AWAL, 2))],
        hari_hari)
    assert [s["deadline_id"] for s in sesi] == [2]
    assert kurang == {1: 60}


def test_greedy_satu_blok_per_hari_per_deadline():
    hari_hari = {AWAL + timedelta(days=i): hari() for i in range(4)}
    sesi, kurang = penjadwal.susun_greedy([tugas(1, 300, AWAL + timedelta(days=3))], hari_hari)
    tanggal = [s["tanggal"] for s in sesi]
    assert not kurang
    assert len(tanggal) == len(set(tanggal))
    assert sum(s["selesai"] - s["mulai"] for s in sesi) == 300


def test_greedy_memasukkan_yang_tidak_muat_ke_kurang():
    hari_hari = {AWAL: hari(kapasitas=120)}
    sesi, kurang = penjadwal.susun_greedy([tugas(1, 600, AWAL)], hari_hari)
    # Blok ideal 90 menit masuk; sisa kapasitas 30 menit tidak dipakai karena potongan di bawah
    # 60 menit hanya boleh untuk sisa kerja terakhir
    assert sum(s["selesai"] - s["mulai"] for s in sesi) == 90
    assert kurang == {1: 510}


def test_greedy_hari_libur_hanya_sebagai_pelonggaran():
    hari_hari = {AWAL: hari(libur=True), AWAL + timedelta(days=1): hari()}
    sesi, _ = penjadwal.susun_greedy([tugas(1, 90, AWAL + timedelta(days=1))], hari_hari)
    assert [s["tanggal"] for s in sesi] == [AWAL + timedelta(days=1)]

    # Kalau hari biasa tidak cukup, hari libur dipakai dan ditandai pelonggaran
    hari_hari = {AWAL: hari(libur=True), AWAL + timedelta(days=1): hari(kapasitas=60)}
    sesi, kurang = penjadwal.susun_greedy([tugas(1, 120, AWAL + timedelta(days=1))], hari_hari)
    assert not kurang
    assert any(s["pelonggaran"] for s in sesi)


def test_greedy_tidak_membuat_sesi_berdempetan():
    hari_hari = {AWAL: hari(kapasitas=600)}
    sesi, _ = penjadwal.susun_greedy([tugas(i, 120, AWAL) for i in range(1, 4)], hari_hari)
    urut = sorted((s["mulai"], s["selesai"]) for s in sesi)
    assert all(b[0] - a[1] >= JEDA_ANTAR_SESI for a, b in zip(urut, urut[1:]))


def test_ukuran_blok_tidak_menyisakan_potongan_kecil():
    def pecah(sisa):
        hasil = []
        while sisa:
            hasil.append(penjadwal.ukuran_blok(sisa))
            sisa -= hasil[-1]
        return hasil

    assert pecah(360) == [90, 90, 90, 90]
    assert pecah(150) == [90, 60]
    assert pecah(30) == [30]


# ---------------------------------------------------------------------------
# Bagian 10.2: Target progres dan status "Tertinggal"
# ---------------------------------------------------------------------------

def test_hitung_target_sesi_pembulatan_setengah_ke_atas():
    # Tiga sesi 60, 90, 90 dari progres 0% -> target 25, 63 (62.5 dibulatkan ke atas), 100
    assert penjadwal.hitung_target_sesi(0, [60, 90, 90]) == [25, 63, 100]


def test_status_tertinggal_dan_toleransi_10_poin():
    class SesiPalsu:
        def __init__(self, status, target_progres, tanggal=AWAL):
            self.status = status
            self.target_progres = target_progres
            self.tanggal = tanggal
            self.menit = 60
            self.menit_realisasi = 60 if status == "selesai" else None

    class DlPalsu:
        def __init__(self, progres, sesi):
            self.selesai = False
            self.tanggal = AWAL + timedelta(days=5)
            self.tempat = "kumpul"
            self.jam = time(23, 59)
            self.estimasi_jam = 4.0
            self.progres = progres
            self.cara_sisa = "gabungan"
            self.sesi = sesi

    # Target 25, tercatat 10 -> tertinggal (sisa gabungan 4,95 jam = 300 menit sudah terjadwal)
    d1 = DlPalsu(10, [SesiPalsu("selesai", 25), SesiPalsu("rencana", 63, AWAL + timedelta(days=2)),
                      SesiPalsu("rencana", 100, AWAL + timedelta(days=3))])
    d1.sesi[1].menit = 150
    d1.sesi[2].menit = 150
    st1 = penjadwal.status_deadline(d1, hari_ini=AWAL)
    assert st1["kode"] == "tertinggal"
    assert st1["keterangan"] == "10% dari target 25%"

    # Target 25, tercatat 20 -> masih dalam toleransi 10 poin (bukan tertinggal)
    d2 = DlPalsu(20, [SesiPalsu("selesai", 25), SesiPalsu("rencana", 100, AWAL + timedelta(days=2))])
    d2.sesi[1].menit = 240
    assert penjadwal.status_deadline(d2, hari_ini=AWAL)["kode"] != "tertinggal"

    # Sesi terlewat target 40 dengan progres 0 -> tertinggal
    d3 = DlPalsu(0, [SesiPalsu("terlewat", 40), SesiPalsu("rencana", 100, AWAL + timedelta(days=2))])
    d3.sesi[1].menit = 240
    assert penjadwal.status_deadline(d3, hari_ini=AWAL)["kode"] == "tertinggal"
