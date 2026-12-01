"""Notifikasi: tugas JobQueue (ambil, kirim, laporkan terkirim), tombol pengingat dan peringatan.

Rangkuman malam dikirim sebagai beberapa pesan berurutan, tetapi hanya pesan pertama yang
berbunyi (`disable_notification=True` untuk sisanya), jadi tetap dihitung satu notifikasi.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from telegram import InlineKeyboardMarkup, Update
from telegram.error import Forbidden, TelegramError
from telegram.ext import ContextTypes

from bot import format as fmt
from bot import pesan, tombol
from bot.handlers import ambil_klien, chat_id, kirim
from bot.handlers.galat import aman
from bot.klien import PrakiraClient, PrakiraGalat, PrakiraTidakTersedia
from bot.model import Notifikasi, NotifMalam, NotifMingguan, NotifPagi, NotifPengingat

log = logging.getLogger(__name__)

INTERVAL_DETIK = 60
JEDA_AWAL_DETIK = 10
TUNDA = timedelta(hours=1)

Bagian = tuple[str, InlineKeyboardMarkup | None]


def susun_malam(n: NotifMalam) -> list[Bagian]:
    """Rangkuman malam dalam urutan tetap: catat sesi, check-in, besok dan peringatan."""
    bagian: list[Bagian] = []
    if n.sesi:
        bagian.append(
            (pesan.rangkuman_sesi(n.sesi), tombol.rangkuman_sesi(n.tanggal, n.sesi[0].id))
        )
    if n.checkin:
        teks, papan = (
            (pesan.tanya_tidur(), tombol.tidur())
            if n.checkin.tidur
            else (pesan.tanya_stres(), tombol.stres())
        )
        bagian.append((teks, papan))
    if n.besok:
        bagian.append((pesan.besok(n.besok), None))
    bagian += [(pesan.peringatan(p), tombol.peringatan(p)) for p in n.peringatan]
    if bagian and not n.sesi:
        teks, papan = bagian[0]
        bagian[0] = (f"{pesan.JUDUL_RANGKUMAN}\n{teks}", papan)
    return bagian


def susun(notif: Notifikasi) -> list[Bagian]:
    """Notifikasi -> pesan-pesan yang dikirim (fungsi murni)."""
    isi = notif.isi
    if isinstance(isi, NotifPagi):
        return [(pesan.ringkasan_pagi(isi), None)]
    if isinstance(isi, NotifMalam):
        return susun_malam(isi)
    if isinstance(isi, NotifMingguan):
        return [(pesan.ringkasan_mingguan(isi), None)]
    if isinstance(isi, NotifPengingat):
        return [(pesan.pengingat(isi.sesi), tombol.pengingat(isi.sesi.id, isi.sesi.jam_mulai))]
    return []


async def _kirim_satu(
    context: ContextTypes.DEFAULT_TYPE, klien: PrakiraClient, notif: Notifikasi
) -> None:
    try:
        for ke, (teks, papan) in enumerate(susun(notif)):
            await context.bot.send_message(
                notif.chat_id, teks, reply_markup=papan, disable_notification=ke > 0
            )
        log.info("Notifikasi %s terkirim", notif.jenis)
    except Forbidden:
        log.warning("Bot diblokir oleh chat; tautan diputus")
        await klien.putuskan(notif.chat_id)
    except TelegramError as e:
        log.warning("Gagal mengirim notifikasi %s: %s", notif.jenis, type(e).__name__)
    # Tetap ditandai supaya tidak diulang terus
    await klien.notifikasi_terkirim(notif.chat_id, notif.kunci)


async def kirim_notifikasi(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Tugas JobQueue tiap 60 detik: ambil notifikasi jatuh tempo dari server lalu kirim."""
    klien = ambil_klien(context)
    try:
        daftar = await klien.notifikasi()
        for notif in daftar:
            await _kirim_satu(context, klien, notif)
    except (PrakiraTidakTersedia, PrakiraGalat) as e:
        log.warning("Notifikasi dilewati: %s", type(e).__name__)


# ---------------------------------------------------------------------------
# Tombol pengingat dan peringatan
# ---------------------------------------------------------------------------


def jam_tunda(sesi_mulai: str, sekarang: datetime) -> tuple[date, str] | None:
    """Tanggal dan jam (HH:MM) satu jam setelah jadwal sesi, selama masih di hari yang sama."""
    awal = datetime.combine(sekarang.date(), datetime.strptime(sesi_mulai, "%H.%M").time())
    baru = awal + TUNDA
    return (baru.date(), baru.strftime("%H:%M")) if baru.date() == awal.date() else None


@aman
async def tombol_pengingat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """pm: mulai, pt: tunda 1 jam (kalau kosong), ph: pindah ke hari lain."""
    aksi = tombol.baca(update.callback_query.data)
    if not aksi.dikenal:
        await kirim(update, pesan.data_berubah())
    elif aksi.awalan == "pm":
        await kirim(update, pesan.mulai_sesi())
    elif aksi.awalan == "pt":
        await _tunda(update, context, int(aksi.arg[0]), aksi.arg[1])
    else:
        pengganti = await ambil_klien(context).pindah_hari(chat_id(update), int(aksi.arg[0]))
        await kirim(update, pesan.dipindah_ke(pengganti))


async def _tunda(
    update: Update, context: ContextTypes.DEFAULT_TYPE, sesi_id: int, jam: str
) -> None:
    tujuan = jam_tunda(f"{jam[:2]}.{jam[2:]}", fmt.sekarang())
    if tujuan is None:
        await kirim(update, pesan.data_berubah())
        return
    try:
        await ambil_klien(context).pindah_sesi(chat_id(update), sesi_id, *tujuan)
    except PrakiraGalat as e:
        if e.kode != "slot_tidak_kosong":
            raise
        papan = tombol.pindah_hari(sesi_id)
        await kirim(update, pesan.jam_tidak_kosong(tujuan[1].replace(":", ".")), papan)
        return
    await kirim(update, pesan.ditunda_ke(tujuan[1].replace(":", ".")))


@aman
async def tombol_peringatan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """kk: tambah jam belajar, kl: buka hari libur, pr: prioritaskan deadline."""
    aksi = tombol.baca(update.callback_query.data)
    klien, chat = ambil_klien(context), chat_id(update)
    if not aksi.dikenal:
        await kirim(update, pesan.data_berubah())
        return
    if aksi.awalan == "kk":
        hasil = await klien.tambah_kapasitas(
            chat, tombol.baca_tanggal(aksi.arg[0]), int(aksi.arg[1])
        )
    elif aksi.awalan == "kl":
        hasil = await klien.buka_libur(chat, tombol.baca_tanggal(aksi.arg[0]))
    else:
        hasil = await klien.prioritaskan(chat, int(aksi.arg[0]))
    await kirim(update, pesan.balasan_server(hasil.pesan))
