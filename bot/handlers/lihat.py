"""Perintah lihat: /hariini, /besok, /minggu, /deadline, /luang, dan tombol navigasinya."""

from __future__ import annotations

from datetime import timedelta

from telegram import Update
from telegram.ext import ContextTypes

from bot import format as fmt
from bot import pesan, tombol
from bot.handlers import ambil_config, ambil_klien, chat_id, kirim
from bot.handlers.galat import aman

BATAS_DEADLINE = 5


async def _hari(update: Update, context: ContextTypes.DEFAULT_TYPE, besok: bool) -> None:
    tanggal = fmt.sekarang().date() + timedelta(days=1 if besok else 0)
    ringkasan = await ambil_klien(context).ringkasan_hari(chat_id(update), tanggal)
    web = ambil_config(context).web_url
    teks = pesan.dengan_tautan(pesan.ringkasan_hari(ringkasan), "Buka Rencana", f"{web}/rencana")
    await kirim(update, teks, tombol.ringkasan_hari(web, besok))


@aman
async def hari_ini(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/hariini"""
    await _hari(update, context, besok=False)


@aman
async def besok(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/besok"""
    await _hari(update, context, besok=True)


@aman
async def minggu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/minggu: Senin-Minggu minggu ini."""
    await _minggu(update, context)


async def _minggu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    ringkasan = await ambil_klien(context).ringkasan_minggu(chat_id(update), fmt.sekarang().date())
    web = ambil_config(context).web_url
    teks = pesan.dengan_tautan(pesan.ringkasan_minggu(ringkasan), "Buka Rencana", f"{web}/rencana")
    await kirim(update, teks, tombol.buka_rencana(web))


@aman
async def deadline(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/deadline: maksimal 5 deadline aktif terdekat."""
    daftar = await ambil_klien(context).deadline(chat_id(update), BATAS_DEADLINE)
    web = ambil_config(context).web_url
    teks = pesan.dengan_tautan(pesan.daftar_deadline(daftar), "Buka Rencana", f"{web}/rencana")
    await kirim(update, teks, tombol.buka_rencana(web))


@aman
async def luang(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/luang, /luang besok, /luang kamis, /luang minggu."""
    permintaan = fmt.baca_argumen_luang(" ".join(context.args or []), fmt.sekarang())
    if permintaan is None:
        await kirim(update, pesan.contoh_luang())
        return
    hasil = await ambil_klien(context).luang(
        chat_id(update), permintaan.tanggal, permintaan.jumlah_hari
    )
    await kirim(update, pesan.waktu_luang(hasil, permintaan.sebutan))


@aman
async def tombol_lihat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Tombol navigasi lh:ini, lh:besok, lh:minggu: pesan yang sama diedit."""
    aksi = tombol.baca(update.callback_query.data)
    if aksi.arg == ("minggu",):
        await _minggu(update, context)
        return
    if not aksi.dikenal:
        await kirim(update, pesan.data_berubah())
        return
    await _hari(update, context, besok=aksi.arg == ("besok",))
