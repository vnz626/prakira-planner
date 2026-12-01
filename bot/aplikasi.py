"""Membangun Application: Defaults, klien HTTP, daftar perintah, handler, dan error handler."""

from __future__ import annotations

from telegram import BotCommand, LinkPreviewOptions
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    Defaults,
    MessageHandler,
    filters,
)

from bot import pesan
from bot.config import BotConfig
from bot.handlers import (
    KUNCI_CONFIG,
    KUNCI_KLIEN,
    akun,
    catat,
    checkin,
    lihat,
    notifikasi,
    pengaturan,
    tambah,
)
from bot.handlers.galat import tangani_galat
from bot.klien import PrakiraClient

PERINTAH_MULAI = ("start", "Mulai dan menautkan akun")


async def _mulai(app: Application) -> None:
    """post_init: satu klien HTTP untuk seluruh umur bot, lalu daftarkan perintah ke Telegram."""
    config: BotConfig = app.bot_data[KUNCI_CONFIG]
    app.bot_data[KUNCI_KLIEN] = PrakiraClient(config.api_url, config.rahasia_api)
    perintah = [PERINTAH_MULAI, *pesan.PERINTAH]
    await app.bot.set_my_commands([BotCommand(nama, keterangan) for nama, keterangan in perintah])


async def _tutup(app: Application) -> None:
    klien: PrakiraClient | None = app.bot_data.get(KUNCI_KLIEN)
    if klien is not None:
        await klien.tutup()


def daftarkan_handler(app: Application) -> None:
    """Urutan penting: perintah dan tombol, kode tautan, lalu pesan yang tidak dikenali."""
    perintah = {
        "start": akun.start,
        "bantuan": akun.bantuan,
        "berhenti": akun.berhenti,
        "hariini": lihat.hari_ini,
        "besok": lihat.besok,
        "minggu": lihat.minggu,
        "deadline": lihat.deadline,
        "luang": lihat.luang,
        "pengaturan": pengaturan.pengaturan,
        "catat": catat.catat,
        "checkin": checkin.checkin,
        "tambah": tambah.tambah,
    }
    for nama, fungsi in perintah.items():
        app.add_handler(CommandHandler(nama, fungsi))
    app.add_handler(CallbackQueryHandler(lihat.tombol_lihat, pattern=r"^lh:"))
    app.add_handler(CallbackQueryHandler(akun.tombol_akun, pattern=r"^ak:"))
    app.add_handler(CallbackQueryHandler(pengaturan.tombol_jam, pattern=r"^st:"))
    app.add_handler(CallbackQueryHandler(pengaturan.tombol_saklar, pattern=r"^sn:"))
    app.add_handler(CallbackQueryHandler(catat.tombol_catat, pattern=r"^c[asrdmpt]:"))
    app.add_handler(CallbackQueryHandler(checkin.tombol_checkin, pattern=r"^k[ts]:"))
    app.add_handler(CallbackQueryHandler(notifikasi.tombol_pengingat, pattern=r"^p[mth]:"))
    app.add_handler(CallbackQueryHandler(notifikasi.tombol_peringatan, pattern=r"^(kk|kl|pr):"))
    app.add_handler(CallbackQueryHandler(tambah.tombol_draf, pattern=r"^d[jsb]:"))
    app.add_handler(CallbackQueryHandler(tambah.tombol_progres, pattern=r"^p[jn]:"))
    app.add_handler(
        MessageHandler(
            filters.TEXT & filters.Regex("^" + akun.POLA_KODE.pattern + "$") & ~filters.COMMAND,
            akun.kode,
        )
    )
    app.add_handler(MessageHandler(filters.COMMAND, akun.tidak_dikenal))
    app.add_handler(MessageHandler(filters.REPLY & filters.TEXT & ~filters.COMMAND, checkin.cerita))
    app.add_handler(MessageHandler(filters.TEXT, tambah.teks_bebas))
    app.add_handler(MessageHandler(~filters.TEXT, akun.bukan_teks))
    app.add_error_handler(tangani_galat)


def buat_aplikasi(config: BotConfig) -> Application:
    """Application siap dijalankan dengan run_polling()."""
    defaults = Defaults(
        parse_mode=ParseMode.HTML, link_preview_options=LinkPreviewOptions(is_disabled=True)
    )
    app = (
        ApplicationBuilder()
        .token(config.token)
        .defaults(defaults)
        .post_init(_mulai)
        .post_shutdown(_tutup)
        .build()
    )
    app.bot_data[KUNCI_CONFIG] = config
    daftarkan_handler(app)
    app.job_queue.run_repeating(
        notifikasi.kirim_notifikasi,
        interval=notifikasi.INTERVAL_DETIK,
        first=notifikasi.JEDA_AWAL_DETIK,
        name="notifikasi",
    )
    return app
