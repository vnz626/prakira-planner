"""/checkin: tombol tidur, lalu stres, lalu ajakan bercerita (balasan ke pesan itu)."""

from __future__ import annotations

from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import ContextTypes

from bot import pesan, tombol
from bot.handlers import ambil_klien, chat_id, kirim, tambah
from bot.handlers.galat import aman


@aman
async def checkin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/checkin"""
    await kirim(update, pesan.tanya_tidur(), tombol.tidur())


@aman
async def tombol_checkin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """kt:<jam> simpan tidur lalu tanya stres; ks:<nilai> simpan stres lalu ajak cerita."""
    aksi = tombol.baca(update.callback_query.data)
    klien = ambil_klien(context)
    if aksi.awalan == "kt":
        await klien.checkin(chat_id(update), tidur=int(aksi.arg[0]))
        await kirim(update, pesan.tanya_stres(), tombol.stres())
    elif aksi.awalan == "ks":
        await klien.checkin(chat_id(update), stres=int(aksi.arg[0]))
        await kirim(update, pesan.tanya_cerita())
    else:
        await kirim(update, pesan.data_berubah())


def balasan_untuk_cerita(update: Update, bot_id: int) -> bool:
    """True kalau pesan ini membalas ajakan cerita dari bot."""
    dibalas = update.effective_message.reply_to_message
    return (
        dibalas is not None
        and dibalas.from_user is not None
        and dibalas.from_user.id == bot_id
        and (dibalas.text or "") == pesan.tanya_cerita()
    )


@aman
async def cerita(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Balasan untuk ajakan cerita: dikirim sebagai cerita check-in (ekstraksi sama dengan web).

    Balasan ke pesan lain diperlakukan seperti teks bebas biasa."""
    if not balasan_untuk_cerita(update, context.bot.id):
        await tambah.teks_bebas(update, context)
        return
    await update.effective_chat.send_action(ChatAction.TYPING)
    hasil = await ambil_klien(context).checkin(
        chat_id(update), cerita=update.effective_message.text
    )
    await kirim(update, pesan.balasan_server(hasil.pesan))
    await tambah.kirim_konfirmasi(update, context, hasil)
