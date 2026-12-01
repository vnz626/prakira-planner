"""Konfigurasi bot dari environment (.env), divalidasi saat bot mulai."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

API_URL_DEFAULT = "http://127.0.0.1:5000"
LOG_LEVEL_DEFAULT = "INFO"
LEVEL_LOG = ("DEBUG", "INFO", "WARNING", "ERROR")
# Isian contoh dari .env.example dianggap kosong
AWALAN_CONTOH = ("isi-", "ganti-")


class KonfigurasiGalat(Exception):
    """Konfigurasi bot tidak lengkap atau tidak valid; pesannya ditampilkan saat bot mulai."""


def _baca(env: Mapping[str, str], *nama: str) -> str:
    """Nilai pertama yang terisi dari beberapa nama variabel (nama baru dulu, lalu nama lama)."""
    for n in nama:
        nilai = (env.get(n) or "").strip()
        if nilai and not nilai.startswith(AWALAN_CONTOH):
            return nilai
    return ""


@dataclass(frozen=True, slots=True)
class BotConfig:
    """Semua pengaturan yang dibutuhkan bot."""

    token: str
    rahasia_api: str
    api_url: str
    web_url: str
    log_level: str

    @classmethod
    def dari_env(cls, env: Mapping[str, str] | None = None) -> BotConfig:
        """Membaca dan memvalidasi konfigurasi. Raise KonfigurasiGalat dengan pesan yang jelas."""
        env = os.environ if env is None else env
        token = _baca(env, "TELEGRAM_BOT_TOKEN", "BOT_TOKEN")
        rahasia = _baca(env, "BOT_API_SECRET", "BOT_SECRET")
        kurang = [
            nama
            for nama, nilai in (("TELEGRAM_BOT_TOKEN", token), ("BOT_API_SECRET", rahasia))
            if not nilai
        ]
        if kurang:
            raise KonfigurasiGalat(f"Isi {' dan '.join(kurang)} di .env dulu (lihat .env.example).")
        api_url = (_baca(env, "PRAKIRA_API_URL") or API_URL_DEFAULT).rstrip("/")
        web_url = (_baca(env, "PRAKIRA_WEB_URL") or api_url).rstrip("/")
        if not api_url.startswith(("http://", "https://")) or not web_url.startswith(
            ("http://", "https://")
        ):
            raise KonfigurasiGalat(
                "PRAKIRA_API_URL dan PRAKIRA_WEB_URL harus diawali http:// atau https://."
            )
        log_level = (_baca(env, "BOT_LOG_LEVEL") or LOG_LEVEL_DEFAULT).upper()
        if log_level not in LEVEL_LOG:
            raise KonfigurasiGalat(f"BOT_LOG_LEVEL harus salah satu dari {', '.join(LEVEL_LOG)}.")
        return cls(
            token=token, rahasia_api=rahasia, api_url=api_url, web_url=web_url, log_level=log_level
        )
