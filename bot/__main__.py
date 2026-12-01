"""python -m bot : memuat konfigurasi dari .env, membangun Application, dan menjalankan polling."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from dotenv import load_dotenv
from telegram import Update

from bot.aplikasi import buat_aplikasi
from bot.config import BotConfig, KonfigurasiGalat

log = logging.getLogger("bot")
ROOT = Path(__file__).resolve().parent.parent
# Library yang mencatat URL permintaan (termasuk token bot) hanya boleh bicara saat ada masalah
LOGGER_BERISIK = ("httpx", "httpcore", "telegram.ext.Application")


def siapkan_logging(level: str) -> None:
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for nama in LOGGER_BERISIK:
        logging.getLogger(nama).setLevel(logging.WARNING)


def main() -> int:
    load_dotenv(ROOT / ".env")
    try:
        config = BotConfig.dari_env()
    except KonfigurasiGalat as e:
        siapkan_logging("ERROR")
        log.error("Bot tidak bisa mulai: %s", e)
        return 1
    siapkan_logging(config.log_level)
    log.info("Bot mulai (polling), API %s", config.api_url)
    buat_aplikasi(config).run_polling(allowed_updates=Update.ALL_TYPES)
    return 0


if __name__ == "__main__":
    sys.exit(main())
