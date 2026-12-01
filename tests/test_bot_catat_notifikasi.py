"""Bot tahap 2 di server: endpoint web dipakai ulang, catat sesi, pindah hari, dan notifikasi."""

from __future__ import annotations

from datetime import datetime, time, timedelta

import pytest

from models import (
    DEFAULT_USER_ID,
    CatatanHarian,
    ChatHistory,
    Deadline,
    Kegiatan,
    Profil,
    SesiPersiapan,
)
from services import notifikasi, penjadwal
from tests.conftest import senin_depan

RAHASIA = "rahasia-uji"
CHAT = 555123
KEPALA = {"X-Prakira-Bot-Token": RAHASIA, "X-Telegram-Chat-Id": str(CHAT)}


@pytest.fixture
def tertaut(db):
    profil = db.session.get(Profil, DEFAULT_USER_ID)
    profil.telegram_chat_id = CHAT
    db.session.commit()
    return profil


def _deadline(db, judul="Laporan", hari_ke=4, estimasi=4):
    d = Deadline(
        user_id=DEFAULT_USER_ID,
        judul=judul,
        jenis="tugas",
        tempat="kumpul",
        tanggal=senin_depan() + timedelta(days=hari_ke),
        jam=time(20, 0),
        bobot=2,
        estimasi_jam=estimasi,
    )
    db.session.add(d)
    db.session.flush()
    return d


def _sesi(db, d, tanggal, mulai, selesai, **lain):
    s = SesiPersiapan(
        user_id=DEFAULT_USER_ID,
        deadline_id=d.id,
        tanggal=tanggal,
        jam_mulai=time(*mulai),
        jam_selesai=time(*selesai),
        **lain,
    )
    db.session.add(s)
    db.session.commit()
    return s


# ---------------------------------------------------------------------------
# Endpoint web yang dipakai ulang
# ---------------------------------------------------------------------------


def test_web_tanpa_header_tidak_berubah(client, db, jadwal_contoh):
    d = _deadline(db)
    s = _sesi(db, d, senin_depan() + timedelta(days=1), (14, 0), (16, 0))
    r = client.patch(f"/api/sesi/{s.id}", json={"dikunci": True})
    assert r.status_code == 200 and r.get_json()["ok"] is True and "data" not in r.get_json()


def test_bot_rahasia_salah_dan_chat_belum_tertaut(client, db, tertaut):
    d = _deadline(db)
    s = _sesi(db, d, senin_depan(), (14, 0), (15, 0))
    salah = {**KEPALA, "X-Prakira-Bot-Token": "salah"}
    assert (
        client.patch(f"/api/sesi/{s.id}", json={"dikunci": True}, headers=salah).status_code == 401
    )
    lain = {**KEPALA, "X-Telegram-Chat-Id": "999"}
    r = client.post("/api/checkin", json={"tidur": 7}, headers=lain)
    assert r.status_code == 403 and r.get_json()["kode"] == "belum_tertaut"


def test_bot_catat_sesi_bentuk_standar_dan_tombol_lama(client, db, tertaut):
    d = _deadline(db)
    s = _sesi(db, d, senin_depan(), (14, 0), (15, 0))
    r = client.patch(f"/api/sesi/{s.id}", json={"catat": {"menit": 60}}, headers=KEPALA)
    isi = r.get_json()
    assert r.status_code == 200 and isi["ok"] is True and isi["data"]["progres"] > 0
    # Tombol lama: sesi sudah dicatat
    r = client.patch(f"/api/sesi/{s.id}", json={"catat": {"menit": 60}}, headers=KEPALA)
    assert r.get_json()["kode"] == "sudah_dicatat"
    r = client.patch("/api/sesi/9999", json={"catat": {"menit": 60}}, headers=KEPALA)
    assert r.status_code == 404 and r.get_json()["kode"] == "sudah_berubah"


def test_bot_checkin_tersimpan_dengan_sumber_telegram(client, db, tertaut):
    r = client.post(
        "/api/checkin", json={"cerita": "capek habis rapat", "tidur": 6}, headers=KEPALA
    )
    assert r.get_json()["ok"] is True
    from services import waktu

    catatan = CatatanHarian.query.filter_by(tanggal=waktu.hari_ini()).one()
    assert catatan.tidur == 6
    assert ChatHistory.query.one().sumber == "telegram"


def test_pindah_sesi_bentrok_kegiatan_ditolak(client, db, tertaut):
    senin = senin_depan()
    db.session.add(
        Kegiatan(
            user_id=DEFAULT_USER_ID,
            judul="Rapat BEM",
            kategori="organisasi",
            berulang="sekali",
            tanggal=senin,
            jam_mulai=time(15, 0),
            jam_selesai=time(17, 0),
        )
    )
    d = _deadline(db)
    s = _sesi(db, d, senin, (13, 0), (14, 0))
    r = client.patch(
        f"/api/sesi/{s.id}",
        json={"tanggal": senin.isoformat(), "jam_mulai": "14:30"},
        headers=KEPALA,
    )
    assert r.get_json()["kode"] == "slot_tidak_kosong"
    assert "Rapat BEM" in r.get_json()["pesan"]


# ---------------------------------------------------------------------------
# Catat sesi dari bot
# ---------------------------------------------------------------------------


def test_sesi_belum_dicatat_dan_catat_semua(db, tertaut):
    senin = senin_depan()
    sekarang = datetime.combine(senin, time(21, 0))
    d1, d2 = _deadline(db, "Presentasi AI"), _deadline(db, "UAS Basis Data", estimasi=8)
    _sesi(db, d1, senin, (13, 30), (15, 0))
    _sesi(db, d2, senin, (19, 0), (21, 0))
    _sesi(db, d2, senin, (21, 30), (22, 30))  # belum mulai: tidak ikut
    belum = penjadwal.sesi_belum_dicatat(DEFAULT_USER_ID, sekarang)
    assert [s.deadline.judul for s in belum] == ["Presentasi AI", "UAS Basis Data"]
    hasil = penjadwal.catat_semua_sesuai_rencana(senin, DEFAULT_USER_ID, sekarang)
    assert [(x["judul"], x["menit"]) for x in hasil["dicatat"]] == [
        ("Presentasi AI", 90),
        ("UAS Basis Data", 120),
    ]
    assert penjadwal.sesi_belum_dicatat(DEFAULT_USER_ID, sekarang) == []


def test_endpoint_catat_semua(client, db, tertaut):
    from services import waktu

    hari_ini = waktu.hari_ini()
    d = _deadline(db)
    d.tanggal = hari_ini + timedelta(days=3)
    _sesi(db, d, hari_ini, (0, 0), (0, 30))
    r = client.post("/api/bot/catat-semua", json={"tanggal": hari_ini.isoformat()}, headers=KEPALA)
    assert r.get_json()["data"]["dicatat"][0]["menit"] == 30
    data = client.get("/api/bot/sesi-belum-dicatat", headers=KEPALA).get_json()["data"]
    assert data["sesi"] == [] and data["dicatat"][0]["menit"] == 30


def test_pindah_hari_otomatis_bukan_hari_ini(db, tertaut, jadwal_contoh):
    senin = senin_depan()
    sekarang = datetime.combine(senin, time(13, 50))
    d = _deadline(db, estimasi=2)
    s = _sesi(db, d, senin, (14, 0), (16, 0))
    pengganti = penjadwal.pindah_hari_otomatis(s, DEFAULT_USER_ID, sekarang)
    assert s.status == "terlewat"
    assert pengganti is not None and pengganti.tanggal != senin


# ---------------------------------------------------------------------------
# Notifikasi jatuh tempo
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "t, hasil",
    [((23, 0), True), ((5, 59), True), ((6, 0), False), ((21, 59), False), ((12, 0), False)],
)
def test_dalam_jam_tenang_melewati_tengah_malam(t, hasil):
    assert notifikasi.dalam_jam_tenang(time(*t), time(22, 0), time(6, 0)) is hasil


def _jenis(sekarang):
    return [n["jenis"] for n in notifikasi.notifikasi_jatuh_tempo(sekarang)]


def test_pagi_dikirim_sekali_dan_terlambat_dilewati(db, tertaut, jadwal_contoh):
    senin = senin_depan()  # Basis Data 08.00
    assert _jenis(datetime.combine(senin, time(6, 0))) == []
    item = notifikasi.notifikasi_jatuh_tempo(datetime.combine(senin, time(6, 31)))[0]
    assert item["jenis"] == "pagi" and item["chat_id"] == CHAT and item["kunci"] == f"pagi:{senin}"
    assert item["data"]["hari"]["isi"][0]["teks"] == "Basis Data"
    notifikasi.tandai_terkirim(DEFAULT_USER_ID, item["kunci"])
    notifikasi.tandai_terkirim(DEFAULT_USER_ID, item["kunci"])  # aman dipanggil dua kali
    assert "pagi" not in _jenis(datetime.combine(senin, time(6, 45)))
    # Hari lain, bot mati sampai lewat 2 jam dari jam pagi
    rabu = senin + timedelta(days=2)
    assert "pagi" not in _jenis(datetime.combine(rabu, time(8, 31)))


def test_pagi_hari_kosong_tidak_dikirim(db, tertaut, jadwal_contoh):
    selasa = senin_depan() + timedelta(days=1)  # tidak ada kuliah
    assert "pagi" not in _jenis(datetime.combine(selasa, time(6, 40)))


def test_malam_menunggu_sesi_terakhir_dan_isi_bagian(db, tertaut, jadwal_contoh):
    senin = senin_depan()
    d = _deadline(db)
    _sesi(db, d, senin, (20, 0), (21, 30))
    assert "malam" not in _jenis(datetime.combine(senin, time(21, 10)))
    item = next(
        n
        for n in notifikasi.notifikasi_jatuh_tempo(datetime.combine(senin, time(21, 31)))
        if n["jenis"] == "malam"
    )
    data = item["data"]
    assert [s["judul"] for s in data["sesi"]] == ["Laporan"]
    assert data["checkin"] == {"tidur": True, "stres": True}


def test_malam_tidak_relevan_tidak_dikirim(db, tertaut):
    selasa = senin_depan() + timedelta(days=1)
    db.session.add(CatatanHarian(user_id=DEFAULT_USER_ID, tanggal=selasa, tidur=7, stres=4))
    db.session.commit()
    assert "malam" not in _jenis(datetime.combine(selasa, time(21, 5)))


def test_mingguan_minggu_malam(db, tertaut, jadwal_contoh):
    minggu = senin_depan() + timedelta(days=6)
    assert "mingguan" not in _jenis(datetime.combine(minggu, time(18, 59)))
    item = next(
        n
        for n in notifikasi.notifikasi_jatuh_tempo(datetime.combine(minggu, time(19, 0)))
        if n["jenis"] == "mingguan"
    )
    assert item["data"]["judul"].startswith("Minggu depan · ")


def test_pengingat_satu_per_hari(db, tertaut):
    tertaut.notif_pengingat = True
    senin = senin_depan()
    d = _deadline(db)
    s1 = _sesi(db, d, senin, (14, 0), (15, 0))
    _sesi(db, d, senin, (16, 0), (17, 0))
    assert "pengingat" not in _jenis(datetime.combine(senin, time(13, 49)))
    item = next(
        n
        for n in notifikasi.notifikasi_jatuh_tempo(datetime.combine(senin, time(13, 52)))
        if n["jenis"] == "pengingat"
    )
    assert item["kunci"] == f"pengingat:sesi-{s1.id}"
    notifikasi.tandai_terkirim(DEFAULT_USER_ID, item["kunci"])
    assert "pengingat" not in _jenis(datetime.combine(senin, time(15, 55)))


def test_jam_tenang_menahan_kecuali_malam_di_dalamnya(db, tertaut, jadwal_contoh):
    senin = senin_depan()
    tertaut.jam_prakiraan = time(5, 30)  # di jam tenang 22.00-06.00
    tertaut.jam_checkin = time(22, 30)
    db.session.commit()
    assert "pagi" not in _jenis(datetime.combine(senin, time(5, 40)))
    assert "malam" in _jenis(datetime.combine(senin, time(22, 35)))


def test_malam_tetap_dikirim_kalau_sesi_terakhir_selesai_di_jam_tenang(db, tertaut, jadwal_contoh):
    senin = senin_depan()
    _sesi(db, _deadline(db), senin, (21, 0), (22, 30))  # jam tenang mulai 22.00
    assert "malam" not in _jenis(datetime.combine(senin, time(22, 0)))
    assert "malam" in _jenis(datetime.combine(senin, time(22, 35)))
    assert "pagi" not in _jenis(datetime.combine(senin, time(22, 35)))


def test_hari_biasa_paling_banyak_tiga_notifikasi(db, tertaut, jadwal_contoh):
    tertaut.notif_pengingat = True
    senin = senin_depan()
    d = _deadline(db)
    for jam in (14, 16, 18):
        _sesi(db, d, senin, (jam, 0), (jam + 1, 0))
    terkirim = []
    waktu_cek = datetime.combine(senin, time(0, 0))
    while waktu_cek.date() == senin:
        for n in notifikasi.notifikasi_jatuh_tempo(waktu_cek):
            notifikasi.tandai_terkirim(DEFAULT_USER_ID, n["kunci"])
            terkirim.append(n["jenis"])
        waktu_cek += timedelta(minutes=5)
    assert sorted(terkirim) == ["malam", "pagi", "pengingat"]


def test_endpoint_notifikasi_dan_terkirim(client, db, tertaut):
    assert client.get("/api/bot/notifikasi").status_code == 401
    r = client.get("/api/bot/notifikasi", headers={"X-Prakira-Bot-Token": RAHASIA})
    assert r.get_json()["ok"] is True and isinstance(r.get_json()["data"]["notifikasi"], list)
    r = client.post(
        "/api/bot/notifikasi/terkirim",
        json={"chat_id": CHAT, "kunci": "pagi:2026-12-02"},
        headers={"X-Prakira-Bot-Token": RAHASIA},
    )
    assert r.get_json()["ok"] is True
    assert notifikasi.sudah_terkirim(DEFAULT_USER_ID, "pagi:2026-12-02")
    r = client.post(
        "/api/bot/notifikasi/terkirim",
        json={"chat_id": 1, "kunci": "x"},
        headers={"X-Prakira-Bot-Token": RAHASIA},
    )
    assert r.get_json()["kode"] == "validasi"
