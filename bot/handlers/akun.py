"""Akun: /start, kode tautan 6 digit, /berhenti, /bantuan, dan pesan yang tidak dikenali."""

from __future__ import annotations

import logging
import re

from telegram import Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from bot import pesan, tombol
from bot.handlers import ambil_config, ambil_klien, chat_id, kirim
from bot.handlers.galat import aman
from bot.klien import PrakiraGalat

log = logging.getLogger(__name__)

POLA_KODE = re.compile(r"\s*(\d{6})\s*")


@aman
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/start: menautkan dengan kode (``/start 482913``) atau menjelaskan cara menautkan."""
    if context.args and POLA_KODE.fullmatch(context.args[0]):
        await _tautkan(update, context, context.args[0])
        return
    try:
        await ambil_klien(context).pengaturan(chat_id(update))
    except PrakiraGalat as e:
        if e.kode != "belum_tertaut":
            raise
        web = ambil_config(context).web_url
        teks = pesan.dengan_tautan(pesan.sambutan(), "Buka Profil", f"{web}/profil")
        await kirim(update, teks, tombol.mulai(web))
        return
    await kirim(update, pesan.sudah_tertaut())


@aman
async def kode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Pesan berisi kode 6 digit dari Profil."""
    await _tautkan(update, context, update.effective_message.text)


async def _tautkan(update: Update, context: ContextTypes.DEFAULT_TYPE, teks: str) -> None:
    hasil = await ambil_klien(context).tautkan(chat_id(update), teks.strip())
    log.info("Akun ditautkan ke chat %s", chat_id(update))
    await kirim(update, pesan.tertaut(hasil))
    if hasil.chat_lama is not None:
        try:
            await context.bot.send_message(hasil.chat_lama, pesan.dipindahkan_ke_chat_lain())
        except TelegramError as e:
            log.warning("Gagal memberi tahu chat lama: %s", type(e).__name__)


async def berhenti(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/berhenti: minta konfirmasi dulu."""
    await kirim(update, pesan.konfirmasi_berhenti(), tombol.konfirmasi_berhenti())


@aman
async def tombol_akun(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Tombol konfirmasi /berhenti (ak:putus, ak:batal)."""
    aksi = tombol.baca(update.callback_query.data)
    if aksi.arg != ("putus",):
        await kirim(update, pesan.dibatalkan())
        return
    await ambil_klien(context).putuskan(chat_id(update))
    log.info("Tautan chat %s diputus", chat_id(update))
    await kirim(update, pesan.sudah_diputus())


async def bantuan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await kirim(update, pesan.bantuan())


async def tidak_dikenal(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await kirim(update, pesan.perintah_tidak_dikenal())


async def bukan_teks(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await kirim(update, pesan.bukan_teks())


async def teks_bebas(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Teks bebas baru didukung di tahap 3 (/tambah); untuk sekarang arahkan ke perintah."""
    await kirim(update, pesan.teks_belum_didukung())
