"""/tambah dan teks bebas: selalu ditanya jenisnya, lalu dibaca server, lalu dikonfirmasi.

Teksnya disimpan sebagai draf di server (berlaku 15 menit); tombol hanya membawa id draf.
Tidak ada kegiatan atau deadline yang tersimpan sebelum pengguna menekan Simpan.
"""

from __future__ import annotations

from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import ContextTypes

from bot import pesan, tombol
from bot.handlers import ambil_config, ambil_klien, chat_id, kirim
from bot.handlers.galat import aman
from bot.klien import PrakiraGalat
from bot.model import HasilAksi


async def _tanya_jenis(update: Update, context: ContextTypes.DEFAULT_TYPE, teks: str) -> None:
    draf_id = await ambil_klien(context).buat_draf(chat_id(update), teks)
    await kirim(update, pesan.tanya_jenis(teks), tombol.jenis_draf(draf_id))


@aman
async def tambah(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/tambah <teks>, atau /tambah saja untuk contoh penulisan."""
    teks = " ".join(context.args or ())
    if not teks:
        await kirim(update, pesan.contoh_tambah())
        return
    await _tanya_jenis(update, context, teks)


@aman
async def teks_bebas(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Teks yang bukan perintah dan bukan balasan untuk ajakan cerita."""
    await _tanya_jenis(update, context, update.effective_message.text)


async def kirim_konfirmasi(
    update: Update, context: ContextTypes.DEFAULT_TYPE, hasil: HasilAksi
) -> None:
    """Satu pesan per progres yang deadline-nya belum pasti, dengan tombol Benar / Bukan."""
    for k in hasil.konfirmasi:
        papan = tombol.konfirmasi_progres(k.deadline_id, k.menit, k.persen)
        await context.bot.send_message(
            chat_id(update), pesan.konfirmasi_progres(k), reply_markup=papan
        )


@aman
async def tombol_draf(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """dj:<k|d|c>:<id> pilih jenis, ds:<id> simpan, db:<id> batal."""
    aksi = tombol.baca(update.callback_query.data)
    if not aksi.dikenal:
        await kirim(update, pesan.data_berubah())
    elif aksi.awalan == "db":
        await ambil_klien(context).batal_draf(chat_id(update), int(aksi.arg[0]))
        await kirim(update, pesan.draf_dibatalkan())
    elif aksi.awalan == "ds":
        await _simpan(update, context, int(aksi.arg[0]))
    elif tombol.JENIS_DRAF[aksi.arg[0]] == "cerita":
        await _simpan(update, context, int(aksi.arg[1]), "cerita")
    else:
        await _baca(update, context, int(aksi.arg[1]), tombol.JENIS_DRAF[aksi.arg[0]])


async def _baca(
    update: Update, context: ContextTypes.DEFAULT_TYPE, draf_id: int, jenis: str
) -> None:
    await update.effective_chat.send_action(ChatAction.TYPING)
    try:
        p = await ambil_klien(context).baca_draf(chat_id(update), draf_id, jenis)
    except PrakiraGalat as e:
        if e.kode != "tidak_terbaca":
            raise
        web = ambil_config(context).web_url
        teks = pesan.dengan_tautan(pesan.tidak_terbaca(), "Buka Rencana", f"{web}/rencana")
        await kirim(update, teks, tombol.buka_rencana(web))
        return
    url = tombol.url_draf(ambil_config(context).web_url, p.id)
    papan = tombol.pratinjau(p.id, p.bisa_disimpan, ambil_config(context).web_url)
    await kirim(update, pesan.pratinjau_dengan_tautan(p, url), papan)


async def _simpan(
    update: Update, context: ContextTypes.DEFAULT_TYPE, draf_id: int, jenis: str | None = None
) -> None:
    await update.effective_chat.send_action(ChatAction.TYPING)
    try:
        hasil = await ambil_klien(context).simpan_draf(chat_id(update), draf_id, jenis)
    except PrakiraGalat as e:
        if e.kode != "validasi":
            raise
        await kirim(update, pesan.balasan_server(e.pesan))
        return
    await kirim(update, pesan.balasan_server(hasil.pesan))
    await kirim_konfirmasi(update, context, hasil)


@aman
async def tombol_progres(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """pj:<deadline>:<menit>:<persen|-1> catat progres yang dipastikan; pn:<deadline> abaikan."""
    aksi = tombol.baca(update.callback_query.data)
    if not aksi.dikenal:
        await kirim(update, pesan.data_berubah())
    elif aksi.awalan == "pn":
        await kirim(update, pesan.progres_tidak_dicatat())
    else:
        persen = None if int(aksi.arg[2]) == tombol.PERSEN_KOSONG else int(aksi.arg[2])
        hasil = await ambil_klien(context).konfirmasi_progres(
            chat_id(update), int(aksi.arg[0]), int(aksi.arg[1]), persen
        )
        await kirim(update, pesan.balasan_server(hasil.pesan))
