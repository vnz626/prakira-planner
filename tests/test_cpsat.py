"""Penjadwal CP-SAT: batasan tidak pernah dilanggar, dan beban puncak tidak lebih buruk dari greedy."""

import contextlib
import io
from datetime import date, timedelta

import pytest

from services import cpsat, penjadwal

pytest.importorskip("ortools")

AWAL = date(2026, 12, 7)


def hari_contoh():
    """Delapan hari dengan beban dasar berbeda, kuliah pagi di beberapa hari, dan satu hari libur."""
    hasil = {}
    for i in range(8):
        sibuk = [(8 * 60, 10 * 60 + 30)] if i % 2 == 0 else []
        hasil[AWAL + timedelta(days=i)] = {
            "kapasitas": 180 if i % 2 == 0 else 240, "beban": i % 3 * 2.0, "skor": i % 3 * 2.0, "stres": None,
            "libur": i == 6, "buka": 8 * 60, "tutup": 22 * 60, "sibuk": sibuk, "awal": True}
    return hasil


def tugas_contoh():
    return [
        {"id": 1, "sisa": 360, "akhir": AWAL + timedelta(days=4), "jam_akhir": None,
         "tenggat": AWAL + timedelta(days=5), "bobot": 3, "urutan": (4, 1)},
        {"id": 2, "sisa": 240, "akhir": AWAL + timedelta(days=6), "jam_akhir": 19 * 60,
         "tenggat": AWAL + timedelta(days=6), "bobot": 2, "urutan": (6, 2)},
        {"id": 3, "sisa": 180, "akhir": AWAL + timedelta(days=7), "jam_akhir": None,
         "tenggat": AWAL + timedelta(days=8), "bobot": 1, "urutan": (7, 3)},
    ]


def test_cpsat_mematuhi_semua_batasan():
    hari = hari_contoh()
    tugas = tugas_contoh()
    sesi, kurang = cpsat.susun_cpsat(tugas, hari_contoh())
    batas = {t["id"]: t for t in tugas}

    assert not kurang
    for t in tugas:
        assert sum(s["selesai"] - s["mulai"] for s in sesi if s["deadline_id"] == t["id"]) == t["sisa"]
    for s in sesi:
        t = batas[s["deadline_id"]]
        assert s["tanggal"] <= t["akhir"]  # rentang hari
        if s["tanggal"] == t["akhir"] and t["jam_akhir"] is not None:
            assert s["selesai"] <= t["jam_akhir"]  # jam tenggat
        h = hari[s["tanggal"]]
        assert h["buka"] <= s["mulai"] and s["selesai"] <= h["tutup"]  # jendela jam belajar
        assert all(not (s["mulai"] < b and a < s["selesai"]) for a, b in h["sibuk"])  # tidak menabrak kuliah
    for tgl, h in hari.items():
        harian = sorted((s["mulai"], s["selesai"]) for s in sesi if s["tanggal"] == tgl)
        assert sum(b - a for a, b in harian) <= h["kapasitas"]  # kapasitas
        assert all(b[0] - a[1] >= penjadwal.JEDA_ANTAR_SESI for a, b in zip(harian, harian[1:]))  # jeda


def test_cpsat_deterministik():
    hasil = [sorted((s["deadline_id"], s["tanggal"], s["mulai"]) for s in cpsat.susun_cpsat(tugas_contoh(), hari_contoh())[0])
             for _ in range(3)]
    assert hasil[0] == hasil[1] == hasil[2]


def test_beban_puncak_cpsat_tidak_lebih_buruk_dari_greedy_pada_data_contoh(app):
    import seed

    with contextlib.redirect_stdout(io.StringIO()):
        seed.seed()
    hasil = penjadwal.bandingkan()["hasil"]
    assert hasil["cpsat"]["metode"] == "cpsat"
    assert hasil["cpsat"]["beban_puncak"] <= hasil["greedy"]["beban_puncak"]
    assert hasil["cpsat"]["kurang"] <= hasil["greedy"]["kurang"]


# ---------------------------------------------------------------------------
# Bagian 10.3: Skenario A–G penyesuaian lintas tugas (kapasitas 3 jam, darurat 2 jam)
# ---------------------------------------------------------------------------

def _hari_skenario(jumlah=6, kapasitas=180, darurat=120, libur_idx=(), sebelumnya=None):
    sebelumnya = sebelumnya or {}
    hasil = {}
    for i in range(jumlah):
        tgl = AWAL + timedelta(days=i)  # AWAL = Senin
        hasil[tgl] = {
            "kapasitas": kapasitas,
            "kapasitas_normal": kapasitas,
            "darurat": darurat,
            "sebelumnya": dict(sebelumnya.get(tgl, {})),
            "beban": 0.0,
            "skor": 0.0,
            "stres": None,
            "libur": i in libur_idx,
            "buka": 8 * 60,
            "tutup": 22 * 60,
            "sibuk": [],
            "awal": True,
        }
    return hasil


def _skenario_a_inputs():
    # AWAL=Senin, AWAL+1=Selasa, AWAL+2=Rabu, AWAL+3=Kamis, AWAL+4=Jumat, AWAL+5=Sabtu
    # Senin 60 mnt, Selasa penuh; Rabu ada Kuis Statistika (3 jam = 6 blok), Kamis-Sabtu kosong.
    # Tubes RPL kejar butuh 3,5 jam (210 menit) sebelum Kamis (akhir = Rabu).
    hari = _hari_skenario(
        jumlah=6,
        kapasitas=180,
        darurat=120,
        sebelumnya={AWAL + timedelta(days=2): {2: 6}},
    )
    hari[AWAL]["kapasitas"] = 60
    hari[AWAL]["kapasitas_normal"] = 60
    hari[AWAL]["darurat"] = 0
    hari[AWAL + timedelta(days=1)]["kapasitas"] = 0
    hari[AWAL + timedelta(days=1)]["kapasitas_normal"] = 0
    hari[AWAL + timedelta(days=1)]["darurat"] = 0

    tugas = [
        {"id": 1, "sisa": 210, "akhir": AWAL + timedelta(days=2), "jam_akhir": None,
         "tenggat": AWAL + timedelta(days=3), "bobot": 3, "kejar": True, "prioritas": False,
         "hari_ke_batas": 2, "urutan": (AWAL + timedelta(days=3), 1)},
        {"id": 2, "sisa": 180, "akhir": AWAL + timedelta(days=5), "jam_akhir": None,
         "tenggat": AWAL + timedelta(days=7), "bobot": 2, "kejar": False, "prioritas": False,
         "hari_ke_batas": 5, "urutan": (AWAL + timedelta(days=7), 2)},
    ]
    return tugas, hari


def test_skenario_a_geser_kuis_tanpa_jam_darurat():
    tugas, hari = _skenario_a_inputs()
    sesi, kurang = cpsat.susun_cpsat(tugas, hari)
    assert not kurang
    rabu = AWAL + timedelta(days=2)
    kuis_tgl = [s["tanggal"] for s in sesi if s["deadline_id"] == 2]
    assert kuis_tgl and all(t > rabu for t in kuis_tgl)
    assert any(s["tanggal"] == rabu and s["deadline_id"] == 1 for s in sesi)
    assert not any(s.get("darurat") for s in sesi)


def test_skenario_b_penuh_memakai_jam_darurat_tanpa_melanggar_batas_lain():
    # Semua hari sebelum Kamis penuh oleh tugas lain yang tenggatnya juga Rabu
    hari = _hari_skenario(jumlah=5, kapasitas=180, darurat=120)
    tugas = [
        {"id": 1, "sisa": 240, "akhir": AWAL + timedelta(days=2), "jam_akhir": None,
         "tenggat": AWAL + timedelta(days=3), "bobot": 3, "kejar": True, "prioritas": False,
         "hari_ke_batas": 2, "urutan": (AWAL + timedelta(days=3), 1)},
        {"id": 2, "sisa": 180, "akhir": AWAL + timedelta(days=2), "jam_akhir": None,
         "tenggat": AWAL + timedelta(days=3), "bobot": 2, "kejar": False, "prioritas": False,
         "hari_ke_batas": 2, "urutan": (AWAL + timedelta(days=3), 2)},
        {"id": 3, "sisa": 180, "akhir": AWAL + timedelta(days=2), "jam_akhir": None,
         "tenggat": AWAL + timedelta(days=3), "bobot": 2, "kejar": False, "prioritas": False,
         "hari_ke_batas": 2, "urutan": (AWAL + timedelta(days=3), 3)},
    ]
    sesi, kurang = cpsat.susun_cpsat(tugas, hari)
    assert not kurang
    assert any(s.get("darurat") and s["deadline_id"] == 1 for s in sesi)
    for s in sesi:
        assert s["tanggal"] <= AWAL + timedelta(days=2)


def test_skenario_c_tanpa_darurat_dan_libur_deadline_dekat_utuh():
    hari = _hari_skenario(jumlah=3, kapasitas=120, darurat=0)
    hari[AWAL]["kapasitas"] = 0
    hari[AWAL + timedelta(days=1)]["kapasitas"] = 0
    # Hanya Rabu yang punya kapasitas 120 menit; tugas 2 tenggat lebih dekat dan non-kejar
    tugas = [
        {"id": 1, "sisa": 120, "akhir": AWAL + timedelta(days=2), "jam_akhir": None,
         "tenggat": AWAL + timedelta(days=4), "bobot": 2, "kejar": True, "prioritas": False,
         "hari_ke_batas": 3, "urutan": (AWAL + timedelta(days=4), 1)},
        {"id": 2, "sisa": 120, "akhir": AWAL + timedelta(days=2), "jam_akhir": None,
         "tenggat": AWAL + timedelta(days=3), "bobot": 2, "kejar": False, "prioritas": False,
         "hari_ke_batas": 1, "urutan": (AWAL + timedelta(days=3), 2)},
    ]
    sesi, kurang = cpsat.susun_cpsat(tugas, hari)
    assert kurang.get(1, 0) == 120
    assert 2 not in kurang


def test_skenario_d_prioritas_mengalahkan_deadline_lain():
    hari = _hari_skenario(jumlah=3, kapasitas=120, darurat=0)
    hari[AWAL]["kapasitas"] = 0
    hari[AWAL + timedelta(days=1)]["kapasitas"] = 0
    tugas = [
        {"id": 1, "sisa": 120, "akhir": AWAL + timedelta(days=2), "jam_akhir": None,
         "tenggat": AWAL + timedelta(days=4), "bobot": 2, "kejar": True, "prioritas": True,
         "hari_ke_batas": 3, "urutan": (AWAL + timedelta(days=4), 1)},
        {"id": 2, "sisa": 120, "akhir": AWAL + timedelta(days=2), "jam_akhir": None,
         "tenggat": AWAL + timedelta(days=5), "bobot": 2, "kejar": False, "prioritas": False,
         "hari_ke_batas": 4, "urutan": (AWAL + timedelta(days=5), 2)},
    ]
    sesi, kurang = cpsat.susun_cpsat(tugas, hari)
    assert 1 not in kurang
    assert kurang.get(2, 0) == 120


def test_skenario_e_tidak_ada_tertinggal_tidak_pakai_darurat_atau_libur():
    hari = _hari_skenario(jumlah=5, kapasitas=180, darurat=120, libur_idx=(4,))
    tugas = [
        {"id": 1, "sisa": 180, "akhir": AWAL + timedelta(days=4), "jam_akhir": None,
         "tenggat": AWAL + timedelta(days=5), "bobot": 2, "kejar": False, "prioritas": False,
         "hari_ke_batas": 4, "urutan": (AWAL + timedelta(days=5), 1)},
    ]
    sesi, kurang = cpsat.susun_cpsat(tugas, hari)
    assert not kurang
    assert not any(s.get("darurat") or s.get("pelonggaran") for s in sesi)


def test_skenario_f_stabilitas_tidak_menggeser_tugas_lain():
    hari = _hari_skenario(
        jumlah=5,
        kapasitas=180,
        darurat=120,
        sebelumnya={
            AWAL: {1: 4},
            AWAL + timedelta(days=2): {2: 4},
        },
    )
    tugas = [
        {"id": 1, "sisa": 120, "akhir": AWAL + timedelta(days=3), "jam_akhir": None,
         "tenggat": AWAL + timedelta(days=4), "bobot": 2, "kejar": False, "prioritas": False,
         "hari_ke_batas": 3, "urutan": (AWAL + timedelta(days=4), 1)},
        {"id": 2, "sisa": 120, "akhir": AWAL + timedelta(days=4), "jam_akhir": None,
         "tenggat": AWAL + timedelta(days=5), "bobot": 2, "kejar": False, "prioritas": False,
         "hari_ke_batas": 4, "urutan": (AWAL + timedelta(days=5), 2)},
    ]
    sesi, _ = cpsat.susun_cpsat(tugas, hari)
    assert [s["tanggal"] for s in sesi if s["deadline_id"] == 2] == [AWAL + timedelta(days=2)]


def test_skenario_g_greedy_cadangan_menghasilkan_rencana_sah():
    for builder in (_skenario_a_inputs,):
        tugas, hari = builder()
        sesi, _ = penjadwal.susun_greedy(tugas, hari)
        batas = {t["id"]: t for t in tugas}
        for s in sesi:
            assert s["tanggal"] <= batas[s["deadline_id"]]["akhir"]
            assert s["selesai"] > s["mulai"]
        per_hari = {}
        for s in sesi:
            per_hari.setdefault(s["tanggal"], []).append((s["mulai"], s["selesai"]))
        for harian in per_hari.values():
            harian.sort()
            assert all(b[0] - a[1] >= penjadwal.JEDA_ANTAR_SESI for a, b in zip(harian, harian[1:]))


def test_urutan_biaya_darurat_lebih_murah_dari_hari_libur():
    # Hari ke-0 normal (punya darurat 120), hari ke-1 adalah hari libur (kapasitas 180)
    hari = _hari_skenario(jumlah=3, kapasitas=180, darurat=120, libur_idx=(1,))
    hari[AWAL]["kapasitas"] = 60
    hari[AWAL]["kapasitas_normal"] = 60
    hari[AWAL + timedelta(days=2)]["kapasitas"] = 0
    hari[AWAL + timedelta(days=2)]["kapasitas_normal"] = 0
    hari[AWAL + timedelta(days=2)]["darurat"] = 0
    tugas = [
        {"id": 1, "sisa": 180, "akhir": AWAL + timedelta(days=2), "jam_akhir": None,
         "tenggat": AWAL + timedelta(days=3), "bobot": 3, "kejar": True, "prioritas": False,
         "hari_ke_batas": 2, "urutan": (AWAL + timedelta(days=3), 1)},
    ]
    sesi, kurang = cpsat.susun_cpsat(tugas, hari)
    assert not kurang
    # Harus memakai jam darurat di hari ke-0 daripada memakai hari libur ke-1
    assert any(s.get("darurat") and s["tanggal"] == AWAL for s in sesi)
    assert not any(s["tanggal"] == AWAL + timedelta(days=1) for s in sesi)
