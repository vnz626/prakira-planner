"""Fixture pytest: aplikasi dengan database SQLite di memori, tanpa memanggil LLM."""

import os
import sys
from datetime import date, time, timedelta

# Harus diset sebelum config.py dibaca
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["GROQ_API_KEY"] = ""
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app import create_app  # noqa: E402
from config import Config  # noqa: E402
from models import DEFAULT_USER_ID, JadwalKuliah, Profil  # noqa: E402
from models import db as _db  # noqa: E402
from services import llm  # noqa: E402


class ConfigUji(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    GROQ_API_KEY = ""
    BOT_TOKEN = ""
    BOT_API_SECRET = "rahasia-uji"


@pytest.fixture
def app():
    aplikasi = create_app(ConfigUji)
    with aplikasi.app_context():
        _db.create_all()
        _db.session.add(Profil(id=DEFAULT_USER_ID, nama="Uji"))
        _db.session.commit()
        yield aplikasi
        _db.session.remove()
        _db.drop_all()


@pytest.fixture
def db(app):
    return _db


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture(autouse=True)
def tanpa_llm(monkeypatch):
    """Semua panggilan LLM gagal, sehingga jalur cadangan (regex) yang diuji."""
    def gagal(*args, **kwargs):
        raise llm.LLMError("LLM dimatikan saat pengujian")

    monkeypatch.setattr(llm, "chat_json", gagal)
    monkeypatch.setattr(llm, "vision_json", gagal)


def senin_depan():
    """Senin minggu depan: tanggal yang pasti di masa depan, apa pun hari ini."""
    hari_ini = date.today()
    return hari_ini + timedelta(days=7 - hari_ini.weekday())


@pytest.fixture
def jadwal_contoh(db):
    """Senin 08.00-10.00 dan Rabu 10.00-13.00."""
    daftar = [
        JadwalKuliah(user_id=DEFAULT_USER_ID, matkul="Basis Data", hari=0, jam_mulai=time(8, 0), jam_selesai=time(10, 0)),
        JadwalKuliah(user_id=DEFAULT_USER_ID, matkul="Kecerdasan Buatan", hari=2, jam_mulai=time(10, 0), jam_selesai=time(13, 0)),
    ]
    db.session.add_all(daftar)
    db.session.commit()
    return daftar
