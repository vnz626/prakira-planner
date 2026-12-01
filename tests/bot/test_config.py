"""bot.config: membaca environment, nama lama sebagai cadangan, dan validasi."""

from __future__ import annotations

import pytest

from bot.config import BotConfig, KonfigurasiGalat


def test_nama_baru_dan_default():
    c = BotConfig.dari_env({"TELEGRAM_BOT_TOKEN": "123:abc", "BOT_API_SECRET": "r"})
    assert (c.token, c.rahasia_api, c.api_url, c.web_url, c.log_level) == (
        "123:abc",
        "r",
        "http://127.0.0.1:5000",
        "http://127.0.0.1:5000",
        "INFO",
    )


def test_nama_lama_dibaca_sebagai_cadangan():
    c = BotConfig.dari_env(
        {"BOT_TOKEN": "123:abc", "BOT_SECRET": "r", "PRAKIRA_WEB_URL": "https://p.id/"}
    )
    assert (c.token, c.rahasia_api, c.web_url) == ("123:abc", "r", "https://p.id")


@pytest.mark.parametrize(
    "env, pesan",
    [
        ({}, "TELEGRAM_BOT_TOKEN dan BOT_API_SECRET"),
        ({"BOT_TOKEN": "isi-token-bot-telegram", "BOT_SECRET": "r"}, "TELEGRAM_BOT_TOKEN"),
        ({"BOT_TOKEN": "1:a", "BOT_SECRET": "r", "PRAKIRA_API_URL": "ftp://x"}, "http://"),
        ({"BOT_TOKEN": "1:a", "BOT_SECRET": "r", "BOT_LOG_LEVEL": "berisik"}, "BOT_LOG_LEVEL"),
    ],
)
def test_konfigurasi_salah_ditolak_dengan_pesan_jelas(env, pesan):
    with pytest.raises(KonfigurasiGalat, match=pesan):
        BotConfig.dari_env(env)
