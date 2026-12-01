"""/catat dan tombol catat sesi: semua sesuai rencana, atau satu per satu.

Tidak ada state di bot: setiap tombol membawa id sesi (dan durasi/progres) di callback_data,
lalu daftar sesi yang belum dicatat diambil ulang dari server.
"""

from __future__ import annotations

from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import ContextTypes

from bot import pesan, tombol
from bot.handlers import ambil_klien, chat_id, kirim
from bot.handlers.galat import aman
from bot.model import Sesi


async def _cari(update: Update, context: ContextTypes.DEFAULT_TYPE, sesi_id: int) -> Sesi | None:
    """Sesi dengan id itu kalau masih belum dicatat; kalau tidak, pesan diedit (tombol lama)."""
    daftar = await ambil_klien(context).sesi_belum_dicatat(chat_id(update))
    sesi = next((s for s in daftar.sesi if s.id == sesi_id), None)
    if sesi is None:
        await kirim(update, pesan.sudah_dicatat())
    return sesi


async def _lanjut(update: Update, context: ContextTypes.DEFAULT_TYPE, keterangan: str = "") -> None:
    """Tampilkan sesi berikutnya yang belum dicatat, atau ringkasan "Dicatat" kalau sudah habis."""
    daftar = await ambil_klien(context).sesi_belum_dicatat(chat_id(update))
    if daftar.sesi:
        berikut = daftar.sesi[0]
        await kirim(update, pesan.catat_satu(berikut), tombol.catat_sesi(berikut.id))
        return
    await kirim(update, pesan.dicatat(daftar.dicatat, keterangan))


@aman
async def catat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/catat: daftar sesi yang belum dicatat dengan pilihan semua sekaligus atau satu per satu."""
    daftar = await ambil_klien(context).sesi_belum_dicatat(chat_id(update))
    if not daftar.sesi:
        await kirim(update, pesan.dicatat(daftar.dicatat))
        return
    papan = tombol.rangkuman_sesi(daftar.sesi[0].tanggal, daftar.sesi[0].id)
    await kirim(update, pesan.rangkuman_sesi(daftar.sesi), papan)


@aman
async def tombol_catat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Semua tombol catat sesi (ca, cs, cr, cd, cm, cp, ct)."""
    aksi = tombol.baca(update.callback_query.data)
    if not aksi.dikenal:
        await kirim(update, pesan.data_berubah())
        return
    await PENANGAN[aksi.awalan](update, context, aksi.arg)


async def _semua(update: Update, context: ContextTypes.DEFAULT_TYPE, arg: tuple[str, ...]) -> None:
    await update.effective_chat.send_action(ChatAction.TYPING)
    hasil = await ambil_klien(context).catat_semua(chat_id(update), tombol.baca_tanggal(arg[0]))
    await kirim(update, pesan.dicatat(hasil.dicatat, hasil.pesan))


async def _satu_per_satu(
    update: Update, context: ContextTypes.DEFAULT_TYPE, arg: tuple[str, ...]
) -> None:
    sesi = await _cari(update, context, int(arg[0]))
    if sesi is not None:
        await kirim(update, pesan.catat_satu(sesi), tombol.catat_sesi(sesi.id))


async def _sesuai(update: Update, context: ContextTypes.DEFAULT_TYPE, arg: tuple[str, ...]) -> None:
    sesi = await _cari(update, context, int(arg[0]))
    if sesi is not None:
        hasil = await ambil_klien(context).catat_sesi(chat_id(update), sesi.id, sesi.menit)
        await _lanjut(update, context, hasil.pesan)


async def _durasi(update: Update, context: ContextTypes.DEFAULT_TYPE, arg: tuple[str, ...]) -> None:
    sesi = await _cari(update, context, int(arg[0]))
    if sesi is not None:
        pilihan = tombol.pilihan_durasi(sesi.menit, arg[1])
        await kirim(update, pesan.pilih_durasi(sesi), tombol.pilih_durasi(sesi.id, pilihan))


async def _menit(update: Update, context: ContextTypes.DEFAULT_TYPE, arg: tuple[str, ...]) -> None:
    sesi = await _cari(update, context, int(arg[0]))
    if sesi is not None:
        await kirim(
            update,
            pesan.tanya_progres(sesi),
            tombol.pilih_progres(sesi.id, int(arg[1]), sesi.progres),
        )


async def _progres(
    update: Update, context: ContextTypes.DEFAULT_TYPE, arg: tuple[str, ...]
) -> None:
    persen = None if int(arg[2]) == tombol.PROGRES_LEWATI else int(arg[2])
    hasil = await ambil_klien(context).catat_sesi(chat_id(update), int(arg[0]), int(arg[1]), persen)
    await _lanjut(update, context, hasil.pesan)


async def _tidak_sempat(
    update: Update, context: ContextTypes.DEFAULT_TYPE, arg: tuple[str, ...]
) -> None:
    hasil = await ambil_klien(context).tidak_sempat(chat_id(update), int(arg[0]))
    await _lanjut(update, context, hasil.pesan)


PENANGAN = {
    "ca": _semua,
    "cs": _satu_per_satu,
    "cr": _sesuai,
    "cd": _durasi,
    "cm": _menit,
    "cp": _progres,
    "ct": _tidak_sempat,
}
