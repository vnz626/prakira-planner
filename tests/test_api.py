"""Endpoint API: perubahan sesi dan validasi check-in."""

from datetime import date, time, timedelta

import pytest

from models import DEFAULT_USER_ID, Deadline, SesiPersiapan
from services import penjadwal
from tests.conftest import senin_depan


@pytest.fixture
def sesi(db, jadwal_contoh):
    """Satu sesi persiapan Selasa minggu depan untuk tugas yang dikumpulkan Jumat minggu depan."""
    senin = senin_depan()
    d = Deadline(user_id=DEFAULT_USER_ID, judul="Laporan Basis Data", jenis="tugas", tempat="kumpul",
                 tanggal=senin + timedelta(days=4), jam=time(20, 0), bobot=2, estimasi_jam=2)
    db.session.add(d)
    db.session.flush()
    s = SesiPersiapan(user_id=DEFAULT_USER_ID, deadline_id=d.id, tanggal=senin + timedelta(days=1),
                      jam_mulai=time(14, 0), jam_selesai=time(16, 0))
    db.session.add(s)
    db.session.commit()
    return s


def test_pindah_ke_hari_yang_sudah_lewat_ditolak(client, sesi):
    kemarin = date.today() - timedelta(days=1)
    r = client.patch(f"/api/sesi/{sesi.id}", json={"tanggal": kemarin.isoformat(), "jam_mulai": "14:00"})
    assert r.status_code == 400
    assert "sudah lewat" in r.get_json()["error"]


def test_pindah_yang_bentrok_dengan_kuliah_ditolak(client, sesi):
    senin = senin_depan()  # Basis Data 08.00-10.00
    r = client.patch(f"/api/sesi/{sesi.id}", json={"tanggal": senin.isoformat(), "jam_mulai": "09:00"})
    assert r.status_code == 400
    assert "Bentrok dengan kuliah" in r.get_json()["error"]


def test_pindah_ke_slot_kosong_mengunci_sesi(client, db, sesi):
    senin = senin_depan()
    r = client.patch(f"/api/sesi/{sesi.id}", json={"tanggal": senin.isoformat(), "jam_mulai": "13:00"})
    assert r.status_code == 200
    s = db.session.get(SesiPersiapan, sesi.id)
    assert (s.tanggal, s.jam_mulai, s.dikunci) == (senin, time(13, 0), True)


def test_centang_tidak_menyusun_ulang(client, sesi, monkeypatch):
    dipanggil = []
    monkeypatch.setattr(penjadwal, "susun_rencana", lambda *a, **k: dipanggil.append(1))
    r = client.patch(f"/api/sesi/{sesi.id}", json={"catat": {"menit": 120, "persen": None}})
    assert r.status_code == 200
    assert r.get_json()["progres"] == 100
    assert not dipanggil


def test_sesi_tidak_ditemukan(client, app):
    assert client.patch("/api/sesi/9999", json={"catat": {"menit": 60, "persen": None}}).status_code == 404


@pytest.mark.parametrize("badan", [
    {},
    {"tidur": 30},
    {"stres": 0},
    {"stres": "tinggi"},
    {"sesi_selesai": "1"},
    {"sesi_selesai": ["1"]},
    {"cerita": "x" * 1001},
])
def test_checkin_menolak_isian_tidak_valid(client, badan):
    r = client.post("/api/checkin", json=badan)
    assert r.status_code == 400
    assert "error" in r.get_json()


def test_checkin_isian_cepat_tersimpan(client):
    r = client.post("/api/checkin", json={"tidur": 6.5, "stres": 7})
    assert r.status_code == 200
    data = r.get_json()
    assert data["mode"] == "isian"
    assert data["tersimpan"] == {"tidur": 6.5, "stres": 7}
    assert data["dipindah"] == 0
    assert len(data["prakiraan"]["hari"]) == 7


def test_checkin_cerita_memakai_cadangan_regex(client):
    data = client.post("/api/checkin", json={"cerita": "semalem cuma tidur 4 jam"}).get_json()
    assert data["mode"] == "regex"
    assert data["tersimpan"]["tidur"] == 4


# ---------------------------------------------------------------------------
# Bagian 10.4: Pratinjau sesi, kapasitas khusus, dan prioritas
# ---------------------------------------------------------------------------

def test_pratinjau_sesi_tidak_mengubah_database(client, db, sesi):
    d = db.session.get(Deadline, sesi.deadline_id)
    progres_awal = d.progres
    jumlah_sesi_awal = SesiPersiapan.query.count()

    r = client.post(
        f"/api/sesi/{sesi.id}/pratinjau",
        json={"catat": {"menit": 60, "persen": 25, "cara_sisa": "gabungan"}},
    )
    assert r.status_code == 200
    body = r.get_json()
    assert "perubahan" in body and "kurang" in body

    db.session.expire_all()
    assert db.session.get(Deadline, d.id).progres == progres_awal
    assert db.session.get(SesiPersiapan, sesi.id).status == "rencana"
    assert SesiPersiapan.query.count() == jumlah_sesi_awal


@pytest.mark.parametrize("badan", [
    {"tanggal": (date.today() - timedelta(days=1)).isoformat(), "tambah_menit": 60},
    {"tanggal": date.today().isoformat(), "tambah_menit": 15},
    {"tanggal": date.today().isoformat(), "tambah_menit": 300},
    {"tanggal": date.today().isoformat(), "tambah_menit": True},
    {"tanggal": date.today().isoformat()},
])
def test_kapasitas_khusus_menolak_isian_tidak_valid(client, badan):
    r = client.post("/api/rencana/kapasitas", json=badan)
    assert r.status_code == 400
    assert "error" in r.get_json()


def test_prioritas_hanya_untuk_deadline_aktif(client, db, sesi):
    d = db.session.get(Deadline, sesi.deadline_id)
    r_ok = client.post(f"/api/deadline/{d.id}/prioritas", json={"prioritas": True})
    assert r_ok.status_code == 200
    assert r_ok.get_json()["prioritas"] is True

    d.selesai = True
    db.session.commit()
    r_err = client.post(f"/api/deadline/{d.id}/prioritas", json={"prioritas": False})
    assert r_err.status_code == 400
    assert "selesai" in r_err.get_json()["error"]
