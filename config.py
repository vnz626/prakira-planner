"""Konfigurasi aplikasi Prakira.

Semua kunci rahasia dibaca dari file .env (lihat .env.example),
tidak pernah ditulis langsung di kode.
"""

import os
import secrets

from dotenv import load_dotenv

# Folder root project, dipakai untuk menentukan lokasi file database
BASE_DIR = os.path.abspath(os.path.dirname(__file__))

# Muat variabel dari .env ke environment (jika file-nya ada)
load_dotenv(os.path.join(BASE_DIR, ".env"))

# Isian contoh dari .env.example dianggap kosong, supaya fitur yang butuh kunci asli
# (misalnya tautan Telegram) tetap tersembunyi sebelum kuncinya benar-benar diisi.
_AWALAN_CONTOH = ("isi-", "ganti-")


def _env(nama, default=""):
    nilai = os.getenv(nama, default) or ""
    return "" if nilai.startswith(_AWALAN_CONTOH) else nilai


class Config:
    # Kunci session Flask. Jika belum diisi di .env, dibuat acak per proses
    # supaya aplikasi tetap jalan saat development (session hilang saat restart).
    SECRET_KEY = _env("SECRET_KEY") or secrets.token_hex(32)

    # Database SQLite di root project (sksehat.db). DATABASE_URL boleh menimpanya,
    # misalnya saat membuat migrasi dari database kosong atau saat pengujian.
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL") or "sqlite:///" + os.path.join(BASE_DIR, "sksehat.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Batas ukuran upload (file jadwal, nanti juga foto/PDF KRS)
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024

    # Kunci layanan eksternal (boleh kosong sampai fiturnya dipakai)
    GROQ_API_KEY = _env("GROQ_API_KEY")
    # Bot Telegram. Nama lama (BOT_TOKEN, BOT_SECRET) tetap dibaca supaya .env lama tetap jalan.
    BOT_TOKEN = _env("TELEGRAM_BOT_TOKEN") or _env("BOT_TOKEN")
    BOT_API_SECRET = _env("BOT_API_SECRET") or _env("BOT_SECRET")
    PRAKIRA_WEB_URL = _env("PRAKIRA_WEB_URL")
