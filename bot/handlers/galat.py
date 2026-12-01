"""Penanganan galat: dekorator `aman` untuk handler dan error handler global."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from functools import wraps

from telegram import Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from bot import pesan
from bot.handlers import kirim
from bot.klien import PrakiraGalat, PrakiraTidakTersedia

log = logging.getLogger(__name__)

Handler = Callable[[Update, ContextTypes.DEFAULT_TYPE], Awaitable[None]]

# Kode galat dari server -> kalimat untuk pengguna
KALIMAT_GALAT: dict[str, Callable[[], str]] = {
    "belum_tertaut": pesan.perlu_tautan,
    "sudah_berubah": pesan.data_berubah,
    "kode_salah": pesan.kode_salah,
    "terlalu_banyak_percobaan": pesan.terlalu_banyak_percobaan,
    "draf_kedaluwarsa": pesan.draf_kedaluwarsa,
    "sudah_disimpan": pesan.draf_sudah_diproses,
    "tidak_terbaca": pesan.tidak_terbaca,
}


def kalimat_untuk(galat: PrakiraGalat) -> str:
    return KALIMAT_GALAT.get(galat.kode, pesan.galat_umum)()


def aman(handler: Handler) -> Handler:
    """Membungkus handler: galat dari server diubah menjadi kalimat yang sesuai."""

    @wraps(handler)
    async def pembungkus(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        try:
            await handler(update, context)
        except PrakiraTidakTersedia:
            await kirim(update, pesan.tidak_tersedia())
        except PrakiraGalat as e:
            log.info("Server menolak %s: %s", handler.__name__, e.kode)
            await kirim(update, kalimat_untuk(e))

    return pembungkus


async def tangani_galat(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Error handler global: catat jenis galat dan update_id (tanpa isi pesan), lalu kabari."""
    update_id = update.update_id if isinstance(update, Update) else None
    log.warning(
        "Galat tak tertangani pada update %s: %s",
        update_id,
        type(context.error).__name__,
        exc_info=context.error,
    )
    if isinstance(update, Update) and update.effective_chat is not None:
        try:
            await context.bot.send_message(update.effective_chat.id, pesan.galat_umum())
        except TelegramError as e:
            log.warning("Gagal mengirim pesan galat: %s", type(e).__name__)
