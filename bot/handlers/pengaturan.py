"""/pengaturan: lihat dan ubah jam notifikasi serta nyala/mati pengingat sesi."""

from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from bot import pesan, tombol
from bot.handlers import ambil_config, ambil_klien, chat_id, kirim
from bot.handlers.galat import aman
from bot.model import Pengaturan

KOLOM_JAM = {"pagi": "jam_pagi", "malam": "jam_malam"}


async def _tampilkan(update: Update, context: ContextTypes.DEFAULT_TYPE, p: Pengaturan) -> None:
    web = ambil_config(context).web_url
    teks = pesan.dengan_tautan(
        pesan.pengaturan(p), "Buka Profil di web", f"{web}/profil#notifikasi-bot"
    )
    await kirim(update, teks, tombol.pengaturan(web, p.notif_pengingat))


@aman
async def pengaturan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/pengaturan"""
    await _tampilkan(update, context, await ambil_klien(context).pengaturan(chat_id(update)))


@aman
async def tombol_jam(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """st:menu kembali, st:pagi/st:malam buka pilihan jam, st:pagi:0630 simpan jam."""
    aksi = tombol.baca(update.callback_query.data)
    klien = ambil_klien(context)
    if not aksi.dikenal:
        await kirim(update, pesan.data_berubah())
    elif aksi.arg == ("menu",):
        await _tampilkan(update, context, await klien.pengaturan(chat_id(update)))
    elif len(aksi.arg) == 1:
        await kirim(update, pesan.pilih_jam(aksi.arg[0]), tombol.pilih_jam(aksi.arg[0]))
    else:
        jenis, jam = aksi.arg
        ubahan = {KOLOM_JAM[jenis]: f"{jam[:2]}:{jam[2:]}"}
        await _tampilkan(update, context, await klien.ubah_pengaturan(chat_id(update), **ubahan))


@aman
async def tombol_saklar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """sn:<jenis>:<0|1> menyalakan atau mematikan satu jenis notifikasi."""
    aksi = tombol.baca(update.callback_query.data)
    if not aksi.dikenal:
        await kirim(update, pesan.data_berubah())
        return
    jenis, nyala = aksi.arg
    p = await ambil_klien(context).ubah_pengaturan(
        chat_id(update), **{f"notif_{jenis}": nyala == "1"}
    )
    await _tampilkan(update, context, p)
