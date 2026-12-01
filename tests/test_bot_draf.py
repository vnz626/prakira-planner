"""Bot tahap 3 di server: draf teks bebas, ekstraksi deadline, dan konfirmasi sebelum disimpan."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from models import DEFAULT_USER_ID, CatatanHarian, Deadline, DrafBot, Kegiatan, Profil
from services import draf as layanan_draf
from services import ekstraksi, llm, waktu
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


@pytest.fixture
def jawaban_llm(monkeypatch):
    """Atur jawaban JSON LLM untuk satu uji."""
    isi: dict = {}

    def chat_json(*args, **kwargs):
        return isi["data"], {}

    monkeypatch.setattr(llm, "chat_json", chat_json)
    return isi


def _buat(client, teks="rapat panitia kamis jam 7 malam di sekre"):
    r = client.post("/api/bot/draf", json={"teks": teks}, headers=KEPALA)
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]["id"]


def _kegiatan_llm():
    return {
        "judul": "Rapat panitia",
        "kategori": "organisasi",
        "berulang": "sekali",
        "tanggal": senin_depan().isoformat(),
        "jam_mulai": "19:00",
        "jam_selesai": None,
        "tempat": "Sekre",
        "tingkat": "normal",
    }


# ---------------------------------------------------------------------------
# Ekstraksi deadline
# ---------------------------------------------------------------------------


def test_rapikan_deadline_mengisi_estimasi_dan_menandai_yang_perlu_dicek(app):
    hari_ini = date(2026, 12, 1)
    hasil = ekstraksi.rapikan_deadline(
        {"judul": "Laporan  Basis Data", "jenis": "tugas", "tanggal": "2026-12-04", "bobot": 3},
        hari_ini,
    )
    assert hasil["judul"] == "Laporan Basis Data"
    assert hasil["tempat"] == "kumpul" and hasil["jam"] == "23:59"
    assert hasil["estimasi_jam"] == 10 and hasil["perlu_dicek"] == ["jam"]
    lewat = ekstraksi.rapikan_deadline({"judul": "X", "tanggal": "2026-11-01"}, hari_ini)
    assert lewat["tanggal"] is None and "tanggal" in lewat["perlu_dicek"]
    # "kelas" hanya untuk akademik; nilai asing diganti default
    aneh = ekstraksi.rapikan_deadline(
        {
            "judul": "LPJ",
            "kategori": "organisasi",
            "tempat": "kelas",
            "jenis": "esai",
            "bobot": True,
        },
        hari_ini,
    )
    assert (aneh["tempat"], aneh["jenis"], aneh["bobot"]) == ("kumpul", "tugas", 2)


def test_ekstrak_deadline_gagal_llm_none(app):
    assert ekstraksi.ekstrak_deadline("laporan jumat", date(2026, 12, 1)) is None


# ---------------------------------------------------------------------------
# Alur draf
# ---------------------------------------------------------------------------


def test_draf_butuh_autentikasi_dan_teks(client, tertaut):
    assert client.post("/api/bot/draf", json={"teks": "x"}).status_code == 401
    r = client.post("/api/bot/draf", json={"teks": "  "}, headers=KEPALA)
    assert r.get_json()["kode"] == "validasi"
    r = client.post("/api/bot/draf", json={"teks": "a" * 301}, headers=KEPALA)
    assert r.get_json()["kode"] == "validasi"


def test_kegiatan_baru_disimpan_hanya_setelah_simpan(client, db, tertaut, jawaban_llm):
    jawaban_llm["data"] = _kegiatan_llm()
    id = _buat(client)
    r = client.patch(f"/api/bot/draf/{id}", json={"jenis": "kegiatan"}, headers=KEPALA)
    p = r.get_json()["data"]
    assert p["judul"] == "Rapat panitia" and p["keterangan"] == "Organisasi"
    assert p["waktu"].endswith("· 19.00–21.00") and p["perlu_dicek"] == ["jam selesai"]
    assert p["bisa_disimpan"] is True and p["tempat"] == "Sekre"
    assert Kegiatan.query.count() == 0  # belum ada yang tersimpan tanpa konfirmasi

    r = client.post(f"/api/bot/draf/{id}/simpan", headers=KEPALA)
    assert r.get_json()["ok"] is True and r.get_json()["data"]["pesan"].startswith("Tersimpan")
    assert Kegiatan.query.one().judul == "Rapat panitia"
    # Tombol Simpan ditekan lagi: tidak dobel
    r = client.post(f"/api/bot/draf/{id}/simpan", headers=KEPALA)
    assert r.get_json()["kode"] == "sudah_disimpan" and Kegiatan.query.count() == 1


def test_kegiatan_bentrok_kuliah_diperingatkan(client, tertaut, jawaban_llm, jadwal_contoh):
    jawaban_llm["data"] = {**_kegiatan_llm(), "jam_mulai": "09:00", "jam_selesai": "11:00"}
    id = _buat(client, "rapat panitia jam 9 pagi di sekre")
    p = client.patch(f"/api/bot/draf/{id}", json={"jenis": "kegiatan"}, headers=KEPALA)
    assert any("Basis Data" in b for b in p.get_json()["data"]["bentrok"])


def test_kegiatan_tanpa_kategori_tidak_bisa_disimpan(client, tertaut, jawaban_llm):
    jawaban_llm["data"] = {**_kegiatan_llm(), "kategori": "lain"}
    id = _buat(client)
    p = client.patch(f"/api/bot/draf/{id}", json={"jenis": "kegiatan"}, headers=KEPALA)
    data = p.get_json()["data"]
    assert data["bisa_disimpan"] is False and "kategori" in data["alasan"]
    r = client.post(f"/api/bot/draf/{id}/simpan", headers=KEPALA)
    assert r.get_json()["kode"] == "validasi" and Kegiatan.query.count() == 0


def test_deadline_disimpan_dan_rencana_disusun(client, tertaut, jawaban_llm):
    jumat = senin_depan() + timedelta(days=4)
    jawaban_llm["data"] = {
        "judul": "Laporan Basis Data",
        "jenis": "tugas",
        "tempat": "kumpul",
        "tanggal": jumat.isoformat(),
        "jam": "23:00",
        "bobot": 2,
    }
    id = _buat(client, "laporan basdat jumat jam 11 malam")
    p = client.patch(f"/api/bot/draf/{id}", json={"jenis": "deadline"}, headers=KEPALA)
    data = p.get_json()["data"]
    assert data["keterangan"] == "Tugas · Akademik" and data["waktu"].endswith("· 23.00")
    assert data["estimasi"] == "6" and data["bisa_disimpan"] is True
    assert Deadline.query.count() == 0
    r = client.post(f"/api/bot/draf/{id}/simpan", headers=KEPALA)
    assert "sesi persiapan disusun" in r.get_json()["data"]["pesan"]
    d = Deadline.query.one()
    assert (d.judul, d.tanggal, d.estimasi_jam, d.user_id) == (
        "Laporan Basis Data",
        jumat,
        6.0,
        DEFAULT_USER_ID,
    )


def test_deadline_di_kelas_diarahkan_ke_web(client, tertaut, jawaban_llm):
    jawaban_llm["data"] = {
        "judul": "Kuis AI",
        "jenis": "kuis",
        "tempat": "kelas",
        "tanggal": senin_depan().isoformat(),
        "bobot": 1,
    }
    id = _buat(client, "kuis AI senin di kelas")
    data = client.patch(f"/api/bot/draf/{id}", json={"jenis": "deadline"}, headers=KEPALA)
    data = data.get_json()["data"]
    assert data["bisa_disimpan"] is False and data["alasan"] == "Pilih pertemuannya di web."
    r = client.post(f"/api/bot/draf/{id}/simpan", headers=KEPALA)
    assert r.get_json()["kode"] == "validasi" and Deadline.query.count() == 0
    # "Ubah di web" membuka dialog deadline yang terisi
    halaman = client.get(f"/rencana?draf={id}").get_data(as_text=True)
    assert 'id="isian-draf"' in halaman and "Kuis AI" in halaman


def test_tidak_terbaca_dan_kedaluwarsa(client, db, tertaut):
    id = _buat(client)
    r = client.patch(f"/api/bot/draf/{id}", json={"jenis": "kegiatan"}, headers=KEPALA)
    assert r.get_json()["kode"] == "tidak_terbaca"  # LLM mati saat pengujian
    draf = db.session.get(DrafBot, id)
    draf.kedaluwarsa = waktu.sekarang() - timedelta(minutes=1)
    db.session.commit()
    r = client.post(f"/api/bot/draf/{id}/simpan", json={"jenis": "cerita"}, headers=KEPALA)
    assert r.get_json()["kode"] == "draf_kedaluwarsa"
    assert "kedaluwarsa" in client.get(f"/rencana?draf={id}").get_data(as_text=True)


def test_cerita_disimpan_sebagai_checkin_telegram(client, db, tertaut):
    id = _buat(client, "hari ini capek banget, cuma tidur 5 jam")
    r = client.post(f"/api/bot/draf/{id}/simpan", json={"jenis": "cerita"}, headers=KEPALA)
    data = r.get_json()["data"]
    assert data["pesan"] and data["konfirmasi"] == []
    catatan = CatatanHarian.query.one()
    assert catatan.tidur == 5


def test_batal_dan_draf_milik_orang_lain(client, db, tertaut):
    id = _buat(client)
    assert client.delete(f"/api/bot/draf/{id}", headers=KEPALA).get_json()["ok"] is True
    r = client.post(f"/api/bot/draf/{id}/simpan", json={"jenis": "cerita"}, headers=KEPALA)
    assert r.get_json()["kode"] == "sudah_disimpan"
    assert client.delete("/api/bot/draf/9999", headers=KEPALA).get_json()["kode"] == (
        "draf_kedaluwarsa"
    )


def test_draf_kedaluwarsa_dibersihkan_saat_draf_baru_dibuat(db, tertaut):
    sekarang = datetime(2026, 12, 1, 10, 0)
    id_lama = layanan_draf.buat(DEFAULT_USER_ID, "lama", sekarang).id
    layanan_draf.buat(DEFAULT_USER_ID, "baru", sekarang + timedelta(minutes=20))
    baru = DrafBot.query.one()
    assert baru.teks == "baru" and baru.id != id_lama  # id tidak dipakai ulang


def test_konfirmasi_progres_dari_bot(client, db, tertaut):
    d = Deadline(
        user_id=DEFAULT_USER_ID,
        judul="Laporan",
        jenis="tugas",
        tempat="kumpul",
        tanggal=senin_depan() + timedelta(days=3),
        bobot=2,
        estimasi_jam=4,
    )
    db.session.add(d)
    db.session.commit()
    r = client.post(
        "/api/checkin/progres",
        json={"deadline_id": d.id, "menit": 60, "persen": None},
        headers=KEPALA,
    )
    assert (
        r.get_json()["ok"] is True and "Progres Laporan dicatat" in r.get_json()["data"]["balasan"]
    )


@pytest.mark.parametrize(
    "teks, dari_llm, hasil",
    [
        ("rapat kamis jam 7", "2026-12-08", "2026-12-03"),  # LLM salah hitung -> dikoreksi
        ("kuis senin depan", "2026-12-07", "2026-12-07"),  # sudah benar -> dibiarkan
        ("tugas selasa depan", None, "2026-12-08"),  # hari ini Selasa: "depan" = minggu depan
        ("presentasi selasa", None, "2026-12-01"),
        ("UAS minggu depan", "2026-12-08", "2026-12-08"),  # "minggu depan" = pekan, bukan Minggu
        ("LPJ hari minggu", None, "2026-12-06"),
        ("rapat kamis dan jumat", "2026-12-08", "2026-12-08"),  # dua hari: tidak ditebak
        ("laporan jum'at", None, "2026-12-04"),
    ],
)
def test_koreksi_tanggal_dari_nama_hari(teks, dari_llm, hasil):
    assert ekstraksi.koreksi_tanggal(teks, dari_llm, date(2026, 12, 1)) == hasil


def test_ekstrak_kegiatan_memakai_koreksi_hari(app, jawaban_llm):
    jawaban_llm["data"] = {**_kegiatan_llm(), "tanggal": "2026-12-08"}
    hasil = ekstraksi.ekstrak_kegiatan("rapat panitia kamis jam 7 malam", date(2026, 12, 1))
    assert hasil["tanggal"] == "2026-12-03"
