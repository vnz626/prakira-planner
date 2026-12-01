"""API bot Telegram (/api/bot/*): autentikasi, menautkan akun, ringkasan, dan pengaturan."""

from __future__ import annotations

from datetime import datetime, time, timedelta

import pytest

from models import DEFAULT_USER_ID, Deadline, Kegiatan, PercobaanTautan, Profil, SesiPersiapan
from services import bot as layanan_bot
from services import penjadwal, waktu
from tests.conftest import senin_depan

RAHASIA = "rahasia-uji"
CHAT = 555123


def kepala(chat_id: int | None = CHAT, rahasia: str = RAHASIA) -> dict[str, str]:
    hasil = {"X-Prakira-Bot-Token": rahasia}
    if chat_id is not None:
        hasil["X-Telegram-Chat-Id"] = str(chat_id)
    return hasil


@pytest.fixture
def tertaut(db):
    profil = db.session.get(Profil, DEFAULT_USER_ID)
    profil.telegram_chat_id = CHAT
    db.session.commit()
    return profil


# ---------------------------------------------------------------------------
# Autentikasi
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "/api/bot/hari",
        "/api/bot/minggu",
        "/api/bot/deadline",
        "/api/bot/luang",
        "/api/bot/pengaturan",
    ],
)
def test_rahasia_salah_ditolak(client, tertaut, url):
    r = client.get(url, headers=kepala(rahasia="salah"))
    assert r.status_code == 401
    assert r.get_json() == {"ok": False, "kode": "tidak_sah", "pesan": "Permintaan bot tidak sah."}


@pytest.mark.parametrize(
    "url",
    [
        "/api/bot/hari",
        "/api/bot/minggu",
        "/api/bot/deadline",
        "/api/bot/luang",
        "/api/bot/pengaturan",
    ],
)
def test_chat_belum_tertaut_tidak_bisa_melihat_data(client, tertaut, url):
    for chat in (999, None):
        r = client.get(url, headers=kepala(chat_id=chat))
        assert r.status_code == 403
        assert r.get_json()["kode"] == "belum_tertaut"


def test_rahasia_kosong_di_server_menolak_semua(app, client, tertaut):
    app.config["BOT_API_SECRET"] = ""
    assert client.get("/api/bot/hari", headers=kepala(rahasia="")).status_code == 401


# ---------------------------------------------------------------------------
# Menautkan dan memutus akun
# ---------------------------------------------------------------------------


def test_tautkan_dengan_kode_dari_profil(client, db):
    profil = db.session.get(Profil, DEFAULT_USER_ID)
    kode = layanan_bot.buat_kode_tautan(profil)
    r = client.post(
        "/api/bot/tautkan", json={"chat_id": CHAT, "kode": kode}, headers=kepala(chat_id=None)
    )
    assert r.status_code == 200
    assert r.get_json() == {
        "ok": True,
        "data": {"chat_lama": None, "jam_pagi": "06:30", "jam_malam": "21:00"},
    }
    profil = db.session.get(Profil, DEFAULT_USER_ID)
    assert profil.telegram_chat_id == CHAT and profil.kode_tautan is None
    # Kode sekali pakai
    r = client.post(
        "/api/bot/tautkan", json={"chat_id": 777, "kode": kode}, headers=kepala(chat_id=None)
    )
    assert r.get_json()["kode"] == "kode_salah"


def test_kode_kedaluwarsa_ditolak(client, db):
    profil = db.session.get(Profil, DEFAULT_USER_ID)
    kode = layanan_bot.buat_kode_tautan(profil, sekarang=waktu.sekarang() - timedelta(minutes=11))
    r = client.post(
        "/api/bot/tautkan", json={"chat_id": CHAT, "kode": kode}, headers=kepala(chat_id=None)
    )
    assert r.status_code == 400 and r.get_json()["kode"] == "kode_salah"


def test_pindah_chat_memberi_tahu_chat_lama(client, db, tertaut):
    kode = layanan_bot.buat_kode_tautan(tertaut)
    r = client.post(
        "/api/bot/tautkan", json={"chat_id": 888, "kode": kode}, headers=kepala(chat_id=None)
    )
    assert r.get_json()["data"]["chat_lama"] == CHAT
    assert db.session.get(Profil, DEFAULT_USER_ID).telegram_chat_id == 888


def test_batas_lima_percobaan_dalam_sepuluh_menit(client, db):
    profil = db.session.get(Profil, DEFAULT_USER_ID)
    kode = layanan_bot.buat_kode_tautan(profil)
    for _ in range(layanan_bot.BATAS_PERCOBAAN):
        r = client.post(
            "/api/bot/tautkan",
            json={"chat_id": CHAT, "kode": "000000"},
            headers=kepala(chat_id=None),
        )
        assert r.get_json()["kode"] == "kode_salah"
    # Kode yang benar pun ditolak selama 10 menit
    r = client.post(
        "/api/bot/tautkan", json={"chat_id": CHAT, "kode": kode}, headers=kepala(chat_id=None)
    )
    assert r.status_code == 429 and r.get_json()["kode"] == "terlalu_banyak_percobaan"
    # Setelah 10 menit boleh mencoba lagi
    percobaan = db.session.get(PercobaanTautan, CHAT)
    percobaan.sejak = waktu.sekarang() - timedelta(minutes=11)
    db.session.commit()
    r = client.post(
        "/api/bot/tautkan", json={"chat_id": CHAT, "kode": kode}, headers=kepala(chat_id=None)
    )
    assert r.get_json()["ok"] is True


def test_tautkan_tanpa_rahasia_dan_isian_salah(client):
    assert client.post("/api/bot/tautkan", json={"chat_id": CHAT, "kode": "1"}).status_code == 401
    r = client.post(
        "/api/bot/tautkan", json={"chat_id": "abc", "kode": "1"}, headers=kepala(chat_id=None)
    )
    assert r.get_json()["kode"] == "validasi"


def test_putuskan(client, db, tertaut):
    assert client.post("/api/bot/putuskan", headers=kepala()).get_json() == {"ok": True, "data": {}}
    assert db.session.get(Profil, DEFAULT_USER_ID).telegram_chat_id is None
    assert client.get("/api/bot/hari", headers=kepala()).status_code == 403


# ---------------------------------------------------------------------------
# Ringkasan
# ---------------------------------------------------------------------------


def test_hari_berisi_level_segmen_dan_isi(client, db, tertaut, jadwal_contoh):
    senin = senin_depan()
    db.session.add(
        Kegiatan(
            user_id=DEFAULT_USER_ID,
            judul="Rapat BEM",
            kategori="organisasi",
            berulang="sekali",
            tanggal=senin,
            jam_mulai=time(19, 0),
            jam_selesai=time(21, 0),
            tempat="Sekre",
        )
    )
    db.session.commit()
    data = client.get(f"/api/bot/hari?tanggal={senin.isoformat()}", headers=kepala()).get_json()[
        "data"
    ]
    assert data["judul"].startswith("Senin, ")
    assert data["segmen"] == [{"nama": "Kuliah", "jam": 2.0}, {"nama": "Organisasi", "jam": 2.0}]
    assert [(x["jam"], x["teks"]) for x in data["isi"]] == [
        ("08.00", "Basis Data"),
        ("19.00", "Rapat BEM · Sekre"),
    ]
    assert data["level_nama"] == "Longgar" and data["kosong"] is False


def test_hari_kosong_dan_tanggal_salah(client, tertaut):
    selasa = senin_depan() + timedelta(days=1)
    data = client.get(f"/api/bot/hari?tanggal={selasa.isoformat()}", headers=kepala()).get_json()[
        "data"
    ]
    assert data["kosong"] is True and data["isi"] == []
    assert (
        client.get("/api/bot/hari?tanggal=besok", headers=kepala()).get_json()["kode"] == "validasi"
    )


def test_minggu_tujuh_hari_dan_terberat(client, tertaut, jadwal_contoh):
    data = client.get(
        f"/api/bot/minggu?mulai={senin_depan().isoformat()}", headers=kepala()
    ).get_json()["data"]
    assert len(data["hari"]) == 7
    assert data["hari"][0]["nama"].startswith("Sen ")
    assert data["terberat"]["hari"] == "Rabu"


def test_deadline_terdekat_dengan_batas(client, db, tertaut):
    senin = senin_depan()
    for i in range(3):
        db.session.add(
            Deadline(
                user_id=DEFAULT_USER_ID,
                judul=f"Tugas {i}",
                jenis="tugas",
                tempat="kumpul",
                tanggal=senin + timedelta(days=i),
                jam=time(20, 0),
                bobot=2,
                estimasi_jam=1,
            )
        )
    db.session.commit()
    data = client.get("/api/bot/deadline?batas=2", headers=kepala()).get_json()["data"]
    assert [d["judul"] for d in data["deadline"]] == ["Tugas 0", "Tugas 1"]
    assert data["lainnya"] == 1
    assert data["deadline"][0]["tenggat"].endswith("20.00")
    assert (
        client.get("/api/bot/deadline?batas=99", headers=kepala()).get_json()["kode"] == "validasi"
    )


# ---------------------------------------------------------------------------
# Waktu kosong
# ---------------------------------------------------------------------------


def test_celah_kosong_murni():
    assert penjadwal.celah_kosong(480, 1320, [(600, 690), (780, 900)]) == [
        (480, 600),
        (690, 780),
        (900, 1320),
    ]
    # Celah di bawah 30 menit dibuang, sibuk yang tumpang tindih digabung
    assert penjadwal.celah_kosong(480, 600, [(500, 560), (540, 590)]) == []
    assert penjadwal.celah_kosong(480, 720, [], min_menit=60) == [(480, 720)]


def test_luang_satu_hari_mengurangi_kuliah_dan_sesi(client, db, tertaut, jadwal_contoh):
    senin = senin_depan()  # Basis Data 08.00-10.00 (+30 menit jeda)
    d = Deadline(
        user_id=DEFAULT_USER_ID,
        judul="Laporan",
        jenis="tugas",
        tempat="kumpul",
        tanggal=senin + timedelta(days=4),
        jam=time(20, 0),
        bobot=2,
        estimasi_jam=2,
    )
    db.session.add(d)
    db.session.flush()
    db.session.add(
        SesiPersiapan(
            user_id=DEFAULT_USER_ID,
            deadline_id=d.id,
            tanggal=senin,
            jam_mulai=time(14, 0),
            jam_selesai=time(15, 0),
            dikunci=True,
        )
    )
    db.session.commit()
    data = client.get(f"/api/bot/luang?tanggal={senin.isoformat()}", headers=kepala()).get_json()[
        "data"
    ]
    assert data["jendela"] == "08.00–22.00"
    slot = [(s["mulai"], s["selesai"]) for s in data["hari"][0]["slot"]]
    assert slot == [("10.30", "13.30"), ("15.30", "22.00")]


def test_luang_seminggu_hanya_slot_panjang(client, tertaut, jadwal_contoh):
    data = client.get(
        f"/api/bot/luang?tanggal={senin_depan().isoformat()}&hari=7", headers=kepala()
    ).get_json()["data"]
    assert len(data["hari"]) == 7
    for h in data["hari"]:
        assert len(h["slot"]) <= penjadwal.LUANG_MINGGU_MAKS_SLOT
        assert all(s["menit"] >= 60 for s in h["slot"])
    assert client.get("/api/bot/luang?hari=9", headers=kepala()).get_json()["kode"] == "validasi"


def test_luang_hari_ini_mulai_dari_sekarang(db, tertaut):
    hari_ini = senin_depan()
    sekarang = datetime.combine(hari_ini, time(20, 10))
    data = penjadwal.slot_luang(hari_ini, 1, sekarang=sekarang)
    assert [(s["mulai"], s["selesai"]) for s in data["hari"][0]["slot"]] == [("20.30", "22.00")]


# ---------------------------------------------------------------------------
# Pengaturan
# ---------------------------------------------------------------------------


def test_baca_dan_ubah_pengaturan(client, db, tertaut):
    data = client.get("/api/bot/pengaturan", headers=kepala()).get_json()["data"]
    assert data == {
        "notif_pagi": True,
        "jam_pagi": "06:30",
        "notif_malam": True,
        "jam_malam": "21:00",
        "notif_mingguan": True,
        "notif_pengingat": False,
        "menit_pengingat": 10,
        "jam_tenang_mulai": "22:00",
        "jam_tenang_selesai": "06:00",
    }
    r = client.patch(
        "/api/bot/pengaturan", json={"jam_pagi": "07:00", "notif_pengingat": True}, headers=kepala()
    )
    assert r.get_json()["data"]["jam_pagi"] == "07:00"
    profil = db.session.get(Profil, DEFAULT_USER_ID)
    assert profil.jam_prakiraan == time(7, 0) and profil.notif_pengingat is True


@pytest.mark.parametrize(
    "isian", [{}, {"jam_pagi": "7 pagi"}, {"notif_pagi": "ya"}, {"menit_pengingat": 0}]
)
def test_pengaturan_tidak_valid(client, tertaut, isian):
    r = client.patch("/api/bot/pengaturan", json=isian, headers=kepala())
    assert r.status_code == 400 and r.get_json()["kode"] == "validasi"


# ---------------------------------------------------------------------------
# Profil web
# ---------------------------------------------------------------------------


def test_profil_hubungkan_telegram_menampilkan_kode(app, client, db):
    app.config["BOT_TOKEN"] = "token-uji"
    assert client.post("/profil/tautkan").status_code == 302
    profil = db.session.get(Profil, DEFAULT_USER_ID)
    assert len(profil.kode_tautan) == 6 and profil.kode_tautan.isdigit()
    assert profil.kode_tautan_kedaluwarsa > waktu.sekarang() + timedelta(minutes=9)
    html = client.get("/profil").get_data(as_text=True)
    assert profil.kode_tautan in html and "Berlaku sampai" in html


def test_profil_menyimpan_pengaturan_notifikasi(client, db):
    form = {
        "nama": "Uji",
        "jam_checkin": "21:30",
        "jam_prakiraan": "07:00",
        "maks_jam_belajar": "4",
        "jam_darurat": "2",
        "jam_aktif": "12",
        "jam_belajar_mulai": "08:00",
        "jam_belajar_selesai": "22:00",
        "notif_form": "1",
        "notif_pagi": "1",
        "notif_pengingat": "1",
        "menit_pengingat": "15",
        "jam_tenang_mulai": "23:00",
        "jam_tenang_selesai": "05:30",
    }
    assert client.post("/profil", data=form).status_code == 302
    profil = db.session.get(Profil, DEFAULT_USER_ID)
    assert (
        profil.notif_pagi,
        profil.notif_malam,
        profil.notif_mingguan,
        profil.notif_pengingat,
    ) == (True, False, False, True)
    assert (profil.menit_pengingat, profil.jam_tenang_mulai, profil.jam_checkin) == (
        15,
        time(23, 0),
        time(21, 30),
    )
    assert client.post("/profil", data=dict(form, menit_pengingat="7")).status_code == 400
