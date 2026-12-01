"""Handler Telegram. Setiap handler tipis: baca update, panggil satu metode klien, kirim hasil."""

from __future__ import annotations

from telegram import InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from bot.config import BotConfig
from bot.klien import PrakiraClient

KUNCI_KLIEN = "klien"
KUNCI_CONFIG = "config"


def ambil_klien(context: ContextTypes.DEFAULT_TYPE) -> PrakiraClient:
    return context.bot_data[KUNCI_KLIEN]


def ambil_config(context: ContextTypes.DEFAULT_TYPE) -> BotConfig:
    return context.bot_data[KUNCI_CONFIG]


def chat_id(update: Update) -> int:
    return update.effective_chat.id


async def kirim(update: Update, teks: str, markup: InlineKeyboardMarkup | None = None) -> None:
    """Membalas perintah, atau mengedit pesan yang tombolnya ditekan (supaya chat tidak penuh).

    parse_mode HTML dan pratinjau tautan mati diatur lewat Defaults di aplikasi.py.
    """
    query = update.callback_query
    if query is not None:
        await query.answer()
        await query.edit_message_text(teks, reply_markup=markup)
        return
    await update.effective_message.reply_text(teks, reply_markup=markup)
