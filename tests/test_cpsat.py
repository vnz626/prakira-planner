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
