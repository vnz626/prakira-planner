"""Pengujian Catat Hasil Sesi (layanan, batas 3x estimasi, API, check-in, dan tampilan)."""

from datetime import date, time, timedelta

import pytest

from models import DEFAULT_USER_ID, Deadline, SesiPersiapan
from services import estimasi, insight, penjadwal, progres
from tests.conftest import senin_depan


@pytest.fixture
def dua_sesi(db, jadwal_contoh):
    """Kasus acuan bagian 7: deadline estimasi 4 jam, progres 0%, 2 sesi rencana @ 2 jam."""
    senin = senin_depan()
    d = Deadline(
        user_id=DEFAULT_USER_ID,
        judul="UAS Basis Data",
        jenis="ujian",
        tempat="kumpul",
        tanggal=senin + timedelta(days=5),
        jam=time(23, 59),
        bobot=3,
        estimasi_jam=4.0,
        progres=0,
    )
    db.session.add(d)
    db.session.flush()
    s1 = SesiPersiapan(
        user_id=DEFAULT_USER_ID,
        deadline_id=d.id,
        tanggal=senin + timedelta(days=1),
        jam_mulai=time(14, 0),
        jam_selesai=time(16, 0),
    )
    s2 = SesiPersiapan(
        user_id=DEFAULT_USER_ID,
        deadline_id=d.id,
        tanggal=senin + timedelta(days=3),
        jam_mulai=time(14, 0),
        jam_selesai=time(16, 0),
    )
    db.session.add_all([s1, s2])
    db.session.commit()
    return d, s1, s2


# ---------------------------------------------------------------------------
# Bagian 7: Semua kasus perhitungan (estimasi 4 jam, 2 sesi @ 2 jam)
# ---------------------------------------------------------------------------

def test_bagian_7_sesuai_rencana(client, db, dua_sesi):
    d, s1, s2 = dua_sesi
    sebelum = penjadwal.potret_selisih([d])
    hasil = penjadwal.catat_sesi(s1, 120)
    db.session.commit()
    assert hasil["progres"] == 50
    assert hasil["sisa_jam"] == 2.0
    assert not penjadwal.susun_ulang_jika_perlu(sebelum)
    s2_db = db.session.get(SesiPersiapan, s2.id)
    assert s2_db is not None and s2_db.menit == 120


def test_bagian_7_lebih_singkat_otomatis_menambah_sisa(client, db, dua_sesi):
    d, s1, _ = dua_sesi
    sebelum = penjadwal.potret_selisih([d])
    hasil = penjadwal.catat_sesi(s1, 60)
    db.session.commit()
    assert hasil["progres"] == 25
    assert hasil["sisa_jam"] == 3.0
    penjadwal.susun_ulang_jika_perlu(sebelum)
    total_rencana = sum(
        s.menit for s in SesiPersiapan.query.filter_by(deadline_id=d.id, status="rencana")
    )
    assert total_rencana == 180  # 3 jam


def test_bagian_7_lebih_singkat_tapi_cepat_75_persen(client, db, dua_sesi):
    d, s1, _ = dua_sesi
    sebelum = penjadwal.potret_selisih([d])
    hasil = penjadwal.catat_sesi(s1, 60, persen=75)
    db.session.commit()
    assert hasil["progres"] == 75
    assert hasil["sisa_jam"] == pytest.approx(0.33, abs=0.02)
    assert penjadwal.bulatkan_kerja(hasil["sisa_jam"]) == 30
    penjadwal.susun_ulang_jika_perlu(sebelum)
    sisa_sesi = SesiPersiapan.query.filter_by(deadline_id=d.id, status="rencana").all()
    assert sum(s.menit for s in sisa_sesi) == 30


def test_bagian_7_selesai_satu_sesi_100_persen(client, db, dua_sesi, monkeypatch):
    d, s1, s2 = dua_sesi
    dipanggil = []
    monkeypatch.setattr(penjadwal, "susun_rencana", lambda *a, **k: dipanggil.append(1))
    r = client.patch(
        f"/api/sesi/{s1.id}",
        json={"catat": {"menit": 90, "persen": 100, "jam_nyata": 1.5}},
    )
    assert r.status_code == 200
    body = r.get_json()
    assert body["progres"] == 100
    assert body["deadline_selesai"] is True
    assert body["sesi_dihapus"] == 1
    assert not dipanggil  # tidak susun ulang penuh
    d_db = db.session.get(Deadline, d.id)
    assert d_db.selesai is True
    assert d_db.jam_nyata == 1.5
    assert db.session.get(SesiPersiapan, s2.id) is None
    assert db.session.get(SesiPersiapan, s1.id).menyelesaikan is True


def test_bagian_7_lambat_kena_batas_tiga_kali_estimasi(db, dua_sesi):
    d, s1, _ = dua_sesi
    hasil = penjadwal.catat_sesi(s1, 120, persen=10)
    db.session.commit()
    assert hasil["progres"] == 10
    # 2 jam untuk 10% -> mentah 20 jam, dibatasi 3 x 4 = 12 jam; sisa = 12 - 2 = 10 jam
    assert hasil["sisa_jam"] == 10.0
    assert estimasi.kena_batas_estimasi(4.0, 10, 120) is True
    assert estimasi.kena_batas_estimasi(4.0, 75, 60) is False


def test_bagian_7_tidak_sempat_menjadwalkan_ulang(client, db, dua_sesi):
    d, s1, _ = dua_sesi
    r = client.patch(f"/api/sesi/{s1.id}", json={"tidak_sempat": True})
    assert r.status_code == 200
    body = r.get_json()
    assert body["progres"] == 0
    assert "tidak sempat" in body["pesan"].lower()
    s1_db = db.session.get(SesiPersiapan, s1.id)
    assert s1_db.status == "terlewat"
    total_rencana = sum(
        s.menit for s in SesiPersiapan.query.filter_by(deadline_id=d.id, status="rencana")
    )
    assert total_rencana == 240  # 4 jam tetap terjadwal


def test_bagian_7_batalkan_catatan_75_mengembalikan_progres_dan_mengunci(client, db, dua_sesi):
    d, s1, _ = dua_sesi
    assert client.patch(f"/api/sesi/{s1.id}", json={"catat": {"menit": 60, "persen": 75}}).status_code == 200
    r = client.patch(f"/api/sesi/{s1.id}", json={"batalkan_catatan": True})
    assert r.status_code == 200
    body = r.get_json()
    assert body["progres"] == 0
    s1_db = db.session.get(SesiPersiapan, s1.id)
    assert s1_db.status == "rencana"
    assert s1_db.dikunci is True
    assert s1_db.menit_realisasi is None
    assert s1_db.progres_sebelum is None
    assert s1_db.progres_sesudah is None
    total_rencana = sum(
        s.menit for s in SesiPersiapan.query.filter_by(deadline_id=d.id, status="rencana")
    )
    assert total_rencana == 240


# ---------------------------------------------------------------------------
# Pembatalan, validasi API, check-in, insight, dan tampilan HTML
# ---------------------------------------------------------------------------

def test_batalkan_catatan_100_mengaktifkan_deadline_lagi(client, db, dua_sesi):
    d, s1, _ = dua_sesi
    client.patch(f"/api/sesi/{s1.id}", json={"catat": {"menit": 90, "persen": 100, "jam_nyata": 2}})
    r = client.patch(f"/api/sesi/{s1.id}", json={"batalkan_catatan": True})
    assert r.status_code == 200
    d_db = db.session.get(Deadline, d.id)
    assert d_db.selesai is False
    assert d_db.progres == 0
    assert d_db.jam_nyata is None


def test_batalkan_catatan_lama_ditolak(client, db, dua_sesi):
    d, s1, s2 = dua_sesi
    assert client.patch(f"/api/sesi/{s1.id}", json={"catat": {"menit": 60, "persen": 30}}).status_code == 200
    s2_aktif = SesiPersiapan.query.filter_by(deadline_id=d.id, status="rencana").first()
    assert client.patch(f"/api/sesi/{s2_aktif.id}", json={"catat": {"menit": 60, "persen": 70}}).status_code == 200

    r = client.patch(f"/api/sesi/{s1.id}", json={"batalkan_catatan": True})
    assert r.status_code == 400
    assert "lebih baru" in r.get_json()["error"]


def test_catat_ulang_sesi_selesai_ditolak(client, dua_sesi):
    _, s1, _ = dua_sesi
    assert client.patch(f"/api/sesi/{s1.id}", json={"catat": {"menit": 60, "persen": 40}}).status_code == 200
    r = client.patch(f"/api/sesi/{s1.id}", json={"catat": {"menit": 60, "persen": 50}})
    assert r.status_code == 400
    assert "sudah dicatat" in r.get_json()["error"]


@pytest.mark.parametrize("badan", [
    {"catat": {"menit": 2, "persen": None}},
    {"catat": {"menit": 800, "persen": None}},
    {"catat": {"menit": True, "persen": None}},
    {"catat": {"menit": 60, "persen": 10}},  # lebih kecil dari progres sekarang (20)
    {"catat": {"menit": 60, "persen": 120}},
    {"catat": {"menit": 60, "persen": 50, "jam_nyata": 2}},  # jam_nyata tanpa 100%
    {"catat": {"menit": 60, "persen": 100, "jam_nyata": 0.1}},
])
def test_validasi_api_catat_sesi(client, db, dua_sesi, badan):
    d, s1, _ = dua_sesi
    d.progres = 20
    db.session.commit()
    r = client.patch(f"/api/sesi/{s1.id}", json=badan)
    assert r.status_code == 400
    assert "error" in r.get_json()


def test_checkin_progres_memakai_jalur_catat_sesi(db, jadwal_contoh):
    hari_ini = date.today()
    d = Deadline(
        user_id=DEFAULT_USER_ID,
        judul="Laporan Praktikum",
        jenis="tugas",
        tempat="kumpul",
        tanggal=hari_ini + timedelta(days=3),
        jam=time(20, 0),
        bobot=2,
        estimasi_jam=4.0,
        progres=0,
    )
    db.session.add(d)
    db.session.flush()
    s_hari_ini = SesiPersiapan(
        user_id=DEFAULT_USER_ID,
        deadline_id=d.id,
        tanggal=hari_ini,
        jam_mulai=time(14, 0),
        jam_selesai=time(16, 0),
    )
    s_besok = SesiPersiapan(
        user_id=DEFAULT_USER_ID,
        deadline_id=d.id,
        tanggal=hari_ini + timedelta(days=1),
        jam_mulai=time(14, 0),
        jam_selesai=time(16, 0),
    )
    db.session.add_all([s_hari_ini, s_besok])
    db.session.commit()

    progres.catat_progres(d, menit=60, persen=100)
    db.session.commit()

    assert d.progres == 100
    assert d.selesai is True
    assert s_hari_ini.status == "selesai"
    assert s_hari_ini.progres_sebelum == 0
    assert s_hari_ini.progres_sesudah == 100
    assert s_hari_ini.menyelesaikan is True
    assert db.session.get(SesiPersiapan, s_besok.id) is None


def test_insight_dan_tampilan_sesi_tercatat(client, db, dua_sesi):
    d, s1, s2 = dua_sesi
    penjadwal.catat_sesi(s1, 60, persen=70)
    db.session.commit()

    keb = insight.kebiasaan_persiapan()
    assert keb["rata_nyata"] == 60
    assert keb["rata_rencana"] == 120
    assert keb["lebih_singkat"] == 1

    html_rencana = client.get(f"/rencana?minggu={senin_depan().isoformat()}").get_data(as_text=True)
    assert "1 jam · 70%" in html_rencana
    assert 'id="dialog-catat-sesi"' in html_rencana

    html_insight = client.get("/insight").get_data(as_text=True)
    assert "Rata-rata kamu mengerjakan 60 menit dari 120 menit yang direncanakan" in html_insight

    html_beranda = client.get("/").get_data(as_text=True)
    assert 'id="dialog-catat-sesi"' in html_beranda
