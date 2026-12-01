"""Handler penting dengan Update palsu dan klien di-mock."""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from bot import format as fmt
from bot import pesan
from bot.config import BotConfig
from bot.handlers import akun, lihat, pengaturan
from bot.klien import PrakiraGalat, PrakiraTidakTersedia
from bot.model import HasilTautan, Pengaturan, RingkasanHari, Segmen

CHAT = 42
WEB = "http://127.0.0.1:5000"
SEKARANG = datetime(2026, 12, 1, 10, 0)
RINGKASAN = RingkasanHari(
    date(2026, 12, 1), "Selasa, 1 Des", "normal", "Normal", 58, 7, 12,
    (Segmen("Kuliah", 5),), (), (), True,
)  # fmt: skip
PENGATURAN = Pengaturan(True, "06:30", True, "21:00", True, False, 10, "22:00", "06:00")


def buat_update(teks: str | None = None, callback: str | None = None) -> SimpleNamespace:
    pesan_masuk = SimpleNamespace(text=teks, reply_text=AsyncMock())
    query = None
    if callback is not None:
        query = SimpleNamespace(data=callback, answer=AsyncMock(), edit_message_text=AsyncMock())
    return SimpleNamespace(
        update_id=1,
        effective_chat=SimpleNamespace(id=CHAT),
        effective_message=pesan_masuk,
        callback_query=query,
    )


def buat_context(args: list[str] | None = None, **metode_klien: object) -> SimpleNamespace:
    klien = SimpleNamespace(**{nama: AsyncMock(**nilai) for nama, nilai in metode_klien.items()})
    config = BotConfig("token", "rahasia", WEB, WEB, "INFO")
    return SimpleNamespace(
        bot_data={"klien": klien, "config": config},
        args=args or [],
        bot=SimpleNamespace(send_message=AsyncMock()),
    )


def dibalas(update: SimpleNamespace) -> str:
    return update.effective_message.reply_text.call_args.args[0]


def diedit(update: SimpleNamespace) -> str:
    update.callback_query.answer.assert_awaited()
    return update.callback_query.edit_message_text.call_args.args[0]


@pytest.fixture(autouse=True)
def jam_tetap(monkeypatch):
    monkeypatch.setattr(fmt, "sekarang", lambda: SEKARANG)


# ---------------------------------------------------------------------------
# Lihat
# ---------------------------------------------------------------------------


async def test_hariini_meminta_hari_ini_dan_membalas_ringkasan():
    update = buat_update("/hariini")
    context = buat_context(ringkasan_hari={"return_value": RINGKASAN})
    await lihat.hari_ini(update, context)
    context.bot_data["klien"].ringkasan_hari.assert_awaited_once_with(CHAT, date(2026, 12, 1))
    assert dibalas(update) == pesan.dengan_tautan(
        pesan.ringkasan_hari(RINGKASAN), "Buka Rencana", f"{WEB}/rencana"
    )
    papan = update.effective_message.reply_text.call_args.kwargs["reply_markup"]
    assert [b.callback_data for b in papan.inline_keyboard[0]] == ["lh:besok"]


async def test_besok_meminta_tanggal_besok():
    context = buat_context(ringkasan_hari={"return_value": RINGKASAN})
    await lihat.besok(buat_update("/besok"), context)
    context.bot_data["klien"].ringkasan_hari.assert_awaited_once_with(CHAT, date(2026, 12, 2))


async def test_chat_belum_tertaut_diberi_petunjuk():
    update = buat_update("/hariini")
    context = buat_context(ringkasan_hari={"side_effect": PrakiraGalat("belum_tertaut")})
    await lihat.hari_ini(update, context)
    assert dibalas(update) == pesan.perlu_tautan()


async def test_server_mati_dibalas_kalimat_umum():
    update = buat_update("/deadline")
    context = buat_context(deadline={"side_effect": PrakiraTidakTersedia()})
    await lihat.deadline(update, context)
    assert dibalas(update) == pesan.tidak_tersedia()


@pytest.mark.parametrize(
    "args, tanggal, jumlah",
    [
        ([], date(2026, 12, 1), 1),
        (["besok"], date(2026, 12, 2), 1),
        (["minggu"], date(2026, 12, 1), 7),
    ],
)
async def test_luang_membaca_argumen(args, tanggal, jumlah):
    from bot.model import WaktuLuang

    context = buat_context(args, luang={"return_value": WaktuLuang("08.00–22.00", ())})
    await lihat.luang(buat_update("/luang"), context)
    context.bot_data["klien"].luang.assert_awaited_once_with(CHAT, tanggal, jumlah)


async def test_luang_argumen_salah_memberi_contoh():
    update = buat_update("/luang lusa")
    context = buat_context(["lusa"], luang={})
    await lihat.luang(update, context)
    assert dibalas(update) == pesan.contoh_luang()
    context.bot_data["klien"].luang.assert_not_awaited()


async def test_tombol_lama_diedit_dengan_pesan_data_berubah():
    update = buat_update(callback="lh:kemarin")
    await lihat.tombol_lihat(update, buat_context())
    assert diedit(update) == pesan.data_berubah()


async def test_tombol_besok_mengedit_pesan_yang_sama():
    update = buat_update(callback="lh:besok")
    context = buat_context(ringkasan_hari={"return_value": RINGKASAN})
    await lihat.tombol_lihat(update, context)
    context.bot_data["klien"].ringkasan_hari.assert_awaited_once_with(CHAT, date(2026, 12, 2))
    assert diedit(update).startswith("<b>Selasa, 1 Des")
    update.effective_message.reply_text.assert_not_awaited()


# ---------------------------------------------------------------------------
# Akun
# ---------------------------------------------------------------------------


async def test_start_belum_tertaut_menjelaskan_cara():
    update = buat_update("/start")
    context = buat_context(pengaturan={"side_effect": PrakiraGalat("belum_tertaut")})
    await akun.start(update, context)
    assert dibalas(update).startswith(pesan.sambutan())


async def test_kode_benar_menautkan_dan_memberi_tahu_chat_lama():
    update = buat_update(" 482913 ")
    context = buat_context(tautkan={"return_value": HasilTautan(777, "06:30", "21:00")})
    await akun.kode(update, context)
    context.bot_data["klien"].tautkan.assert_awaited_once_with(CHAT, "482913")
    assert dibalas(update) == pesan.tertaut(HasilTautan(777, "06:30", "21:00"))
    context.bot.send_message.assert_awaited_once_with(777, pesan.dipindahkan_ke_chat_lain())


@pytest.mark.parametrize(
    "kode_galat, kalimat",
    [
        ("kode_salah", pesan.kode_salah()),
        ("terlalu_banyak_percobaan", pesan.terlalu_banyak_percobaan()),
    ],
)
async def test_kode_ditolak(kode_galat, kalimat):
    update = buat_update("000000")
    context = buat_context(tautkan={"side_effect": PrakiraGalat(kode_galat)})
    await akun.kode(update, context)
    assert dibalas(update) == kalimat


async def test_berhenti_putuskan_dan_batal():
    update = buat_update(callback="ak:putus")
    context = buat_context(putuskan={})
    await akun.tombol_akun(update, context)
    context.bot_data["klien"].putuskan.assert_awaited_once_with(CHAT)
    assert diedit(update) == pesan.sudah_diputus()

    batal = buat_update(callback="ak:batal")
    context = buat_context(putuskan={})
    await akun.tombol_akun(batal, context)
    context.bot_data["klien"].putuskan.assert_not_awaited()
    assert diedit(batal) == pesan.dibatalkan()


# ---------------------------------------------------------------------------
# Pengaturan
# ---------------------------------------------------------------------------


async def test_pilih_dan_simpan_jam_pagi():
    buka = buat_update(callback="st:pagi")
    await pengaturan.tombol_jam(buka, buat_context())
    assert diedit(buka) == pesan.pilih_jam("pagi")

    simpan = buat_update(callback="st:pagi:0700")
    context = buat_context(ubah_pengaturan={"return_value": PENGATURAN})
    await pengaturan.tombol_jam(simpan, context)
    context.bot_data["klien"].ubah_pengaturan.assert_awaited_once_with(CHAT, jam_pagi="07:00")
    assert diedit(simpan).startswith("<b>Pengaturan notifikasi</b>")


async def test_saklar_pengingat():
    update = buat_update(callback="sn:pengingat:1")
    context = buat_context(ubah_pengaturan={"return_value": PENGATURAN})
    await pengaturan.tombol_saklar(update, context)
    context.bot_data["klien"].ubah_pengaturan.assert_awaited_once_with(CHAT, notif_pengingat=True)
