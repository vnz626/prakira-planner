"""Bot tahap 3: teks bebas dan /tambah (draf), pratinjau, simpan/batal, konfirmasi progres."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
import respx

from bot import pesan, tombol
from bot.config import BotConfig
from bot.handlers import checkin, tambah
from bot.klien import PrakiraClient, PrakiraGalat
from bot.model import HasilAksi, Konfirmasi, Pratinjau

CHAT = 42
WEB_LOKAL = "http://127.0.0.1:5000"
WEB_PUBLIK = "https://prakira.contoh.id"

KEGIATAN = Pratinjau(
    id=18,
    jenis="kegiatan",
    judul="Rapat panitia",
    keterangan="Organisasi",
    waktu="Kam, 3 Des · 19.00–21.00",
    tempat="Sekre",
    tingkat="normal",
    estimasi=None,
    perlu_dicek=("jam selesai",),
    bentrok=("Bentrok dengan Basis Data 13.00–15.30.",),
    bisa_disimpan=True,
    alasan=None,
)
DEADLINE_KELAS = Pratinjau(
    id=19,
    jenis="deadline",
    judul="Kuis AI",
    keterangan="Kuis · Akademik",
    waktu="Sen, 7 Des · 13.00",
    tempat=None,
    tingkat=None,
    estimasi="2,5",
    perlu_dicek=(),
    bentrok=(),
    bisa_disimpan=False,
    alasan="Pilih pertemuannya di web.",
)
RAGU = Konfirmasi(5, "Laporan Basis Data", "laporan basdat", 120, None)


# ---------------------------------------------------------------------------
# Tombol dan pesan
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "data, arg",
    [
        ("dj:k:18", ("k", "18")),
        ("dj:c:18", ("c", "18")),
        ("ds:18", ("18",)),
        ("db:18", ("18",)),
        ("pj:5:120:-1", ("5", "120", "-1")),
        ("pj:5:60:70", ("5", "60", "70")),
        ("pn:5", ("5",)),
    ],
)
def test_awalan_tahap3_bolak_balik(data, arg):
    assert len(data.encode()) <= tombol.BATAS_BYTE
    assert tombol.baca(data).arg == arg


@pytest.mark.parametrize("data", ["dj:x:18", "dj:18", "ds:abc", "pj:5:60"])
def test_awalan_tahap3_rusak(data):
    assert not tombol.baca(data).dikenal


def test_papan_jenis_dan_pratinjau():
    jenis = tombol.jenis_draf(18)
    assert [[b.text for b in r] for r in jenis.inline_keyboard] == [
        ["Kegiatan", "Deadline"],
        ["Cerita hari ini"],
        ["Batal"],
    ]
    # Alamat lokal tidak boleh jadi tombol URL; publik boleh
    lokal = tombol.pratinjau(18, True, WEB_LOKAL).inline_keyboard[0]
    assert [b.text for b in lokal] == ["Simpan", "Batal"]
    publik = tombol.pratinjau(19, False, WEB_PUBLIK).inline_keyboard[0]
    assert [b.text for b in publik] == ["Ubah di web", "Batal"]
    assert publik[0].url == f"{WEB_PUBLIK}/rencana?draf=19"
    for papan in (jenis, tombol.konfirmasi_progres(5, 120, None)):
        for b in (b for r in papan.inline_keyboard for b in r):
            assert tombol.baca(b.callback_data).dikenal


def test_pesan_pratinjau_sesuai_rancangan():
    assert pesan.pratinjau(KEGIATAN) == (
        "<b>Kegiatan baru</b>\nRapat panitia · Organisasi\n"
        "Kam, 3 Des · 19.00–21.00 (jam selesai perlu dicek)\nSekre · Tingkat normal\n"
        "Bentrok dengan Basis Data 13.00–15.30."
    )
    assert pesan.pratinjau(DEADLINE_KELAS) == (
        "<b>Deadline baru</b>\nKuis AI · Kuis · Akademik\nSen, 7 Des · 13.00\n"
        "Perkiraan waktu 2,5 jam\nPilih pertemuannya di web."
    )
    teks = pesan.pratinjau_dengan_tautan(DEADLINE_KELAS, f"{WEB_LOKAL}/rencana?draf=19")
    assert teks.endswith(f'<a href="{WEB_LOKAL}/rencana?draf=19">Ubah di web</a>')
    assert pesan.tanya_jenis("rapat <BEM>") == "Mau dicatat sebagai apa?\n<i>rapat &lt;BEM&gt;</i>"
    assert pesan.konfirmasi_progres(RAGU) == (
        'Progres "laporan basdat" (2 jam) untuk <b>Laporan Basis Data</b>?'
    )


def test_konfirmasi_dari_bentuk_web_dan_bot():
    web = {
        "balasan": "Tercatat.",
        "konfirmasi": [
            {
                "sebutan": "basdat",
                "menit": 60,
                "persen": 70,
                "kandidat": [{"deadline_id": 5, "judul": "Laporan Basis Data"}],
            }
        ],
    }
    hasil = HasilAksi.dari_json(web)
    assert hasil.konfirmasi == (Konfirmasi(5, "Laporan Basis Data", "basdat", 60, 70),)
    bot = {
        "pesan": "x",
        "konfirmasi": [
            {"deadline_id": 5, "judul": "L", "sebutan": "l", "menit": 30, "persen": None}
        ],
    }
    assert HasilAksi.dari_json(bot).konfirmasi[0].persen is None


# ---------------------------------------------------------------------------
# Handler
# ---------------------------------------------------------------------------


def buat_update(callback: str | None = None, teks: str | None = None):
    pesan_masuk = SimpleNamespace(text=teks, reply_text=AsyncMock(), reply_to_message=None)
    query = None
    if callback:
        query = SimpleNamespace(data=callback, answer=AsyncMock(), edit_message_text=AsyncMock())
    return SimpleNamespace(
        update_id=1,
        effective_chat=SimpleNamespace(id=CHAT, send_action=AsyncMock()),
        effective_message=pesan_masuk,
        callback_query=query,
    )


def buat_context(args=(), web=WEB_LOKAL, **metode):
    klien = SimpleNamespace(**{n: AsyncMock(**v) for n, v in metode.items()})
    return SimpleNamespace(
        bot_data={"klien": klien, "config": BotConfig("t", "r", WEB_LOKAL, web, "INFO")},
        args=list(args),
        bot=SimpleNamespace(id=999, send_message=AsyncMock()),
    )


def diedit(update):
    return update.callback_query.edit_message_text.call_args


def klien(context):
    return context.bot_data["klien"]


async def test_tambah_tanpa_teks_memberi_contoh():
    context = buat_context(buat_draf={})
    update = buat_update(teks="/tambah")
    await tambah.tambah(update, context)
    assert update.effective_message.reply_text.call_args.args[0] == pesan.contoh_tambah()
    klien(context).buat_draf.assert_not_awaited()


async def test_teks_bebas_selalu_ditanya_jenisnya():
    context = buat_context(args=("rapat", "BEM", "kamis"), buat_draf={"return_value": 18})
    update = buat_update(teks="/tambah rapat BEM kamis")
    await tambah.tambah(update, context)
    klien(context).buat_draf.assert_awaited_once_with(CHAT, "rapat BEM kamis")
    kiriman = update.effective_message.reply_text.call_args
    assert kiriman.args[0] == pesan.tanya_jenis("rapat BEM kamis")
    assert kiriman.kwargs["reply_markup"].inline_keyboard[0][0].callback_data == "dj:k:18"


async def test_pilih_kegiatan_menampilkan_pratinjau_tanpa_menyimpan():
    context = buat_context(baca_draf={"return_value": KEGIATAN}, simpan_draf={})
    update = buat_update("dj:k:18")
    await tambah.tombol_draf(update, context)
    klien(context).baca_draf.assert_awaited_once_with(CHAT, 18, "kegiatan")
    klien(context).simpan_draf.assert_not_awaited()
    assert diedit(update).args[0].startswith(pesan.pratinjau(KEGIATAN))
    assert diedit(update).kwargs["reply_markup"].inline_keyboard[0][0].callback_data == "ds:18"


async def test_tidak_terbaca_diarahkan_ke_web():
    context = buat_context(baca_draf={"side_effect": PrakiraGalat("tidak_terbaca")})
    update = buat_update("dj:d:18")
    await tambah.tombol_draf(update, context)
    assert diedit(update).args[0].startswith(pesan.tidak_terbaca())


async def test_simpan_dan_draf_kedaluwarsa():
    context = buat_context(simpan_draf={"return_value": HasilAksi("Tersimpan.")})
    update = buat_update("ds:18")
    await tambah.tombol_draf(update, context)
    klien(context).simpan_draf.assert_awaited_once_with(CHAT, 18, None)
    assert diedit(update).args[0] == "Tersimpan."

    context = buat_context(simpan_draf={"side_effect": PrakiraGalat("draf_kedaluwarsa")})
    update = buat_update("ds:18")
    await tambah.tombol_draf(update, context)
    assert diedit(update).args[0] == pesan.draf_kedaluwarsa()


async def test_simpan_ditolak_validasi_menampilkan_alasan_server():
    galat = PrakiraGalat("validasi", "Pilih kategori: Organisasi, Kerja, UKM/hobi, atau Pribadi.")
    context = buat_context(simpan_draf={"side_effect": galat})
    update = buat_update("ds:18")
    await tambah.tombol_draf(update, context)
    assert diedit(update).args[0].startswith("Pilih kategori")


async def test_cerita_langsung_disimpan_lalu_tanya_progres_yang_ragu():
    hasil = HasilAksi("Makasih sudah cerita.", (RAGU,))
    context = buat_context(simpan_draf={"return_value": hasil})
    update = buat_update("dj:c:18")
    await tambah.tombol_draf(update, context)
    klien(context).simpan_draf.assert_awaited_once_with(CHAT, 18, "cerita")
    assert diedit(update).args[0] == "Makasih sudah cerita."
    kiriman = context.bot.send_message.call_args
    assert kiriman.args == (CHAT, pesan.konfirmasi_progres(RAGU))
    assert [b.callback_data for b in kiriman.kwargs["reply_markup"].inline_keyboard[0]] == [
        "pj:5:120:-1",
        "pn:5",
    ]


async def test_batal_dan_tombol_progres():
    context = buat_context(
        batal_draf={},
        konfirmasi_progres={"return_value": HasilAksi("Progres Laporan dicatat, sekarang 40%.")},
    )
    update = buat_update("db:18")
    await tambah.tombol_draf(update, context)
    assert diedit(update).args[0] == pesan.draf_dibatalkan()

    update = buat_update("pj:5:120:-1")
    await tambah.tombol_progres(update, context)
    klien(context).konfirmasi_progres.assert_awaited_once_with(CHAT, 5, 120, None)
    update = buat_update("pn:5")
    await tambah.tombol_progres(update, context)
    assert diedit(update).args[0] == pesan.progres_tidak_dicatat()


async def test_balasan_cerita_check_in_juga_menanyakan_progres_ragu():
    ajakan = SimpleNamespace(from_user=SimpleNamespace(id=999), text=pesan.tanya_cerita())
    context = buat_context(checkin={"return_value": HasilAksi("Oke.", (RAGU,))})
    update = buat_update(teks="nyicil laporan basdat 2 jam")
    update.effective_message.reply_to_message = ajakan
    await checkin.cerita(update, context)
    assert context.bot.send_message.call_args.args[1] == pesan.konfirmasi_progres(RAGU)


# ---------------------------------------------------------------------------
# Klien
# ---------------------------------------------------------------------------


@respx.mock
async def test_klien_alur_draf():
    api = "http://api.uji"
    k = PrakiraClient(api, "r", httpx.AsyncClient(base_url=api), jeda_ulang=0)
    respx.post(f"{api}/api/bot/draf").mock(
        return_value=httpx.Response(201, json={"ok": True, "data": {"id": 18}})
    )
    assert await k.buat_draf(CHAT, "rapat") == 18
    data = {
        "id": 18,
        "jenis": "kegiatan",
        "judul": "Rapat",
        "keterangan": "Organisasi",
        "waktu": "Kam, 3 Des · 19.00–21.00",
        "perlu_dicek": ["jam selesai"],
        "bentrok": [],
        "bisa_disimpan": True,
        "alasan": None,
    }
    rute = respx.patch(f"{api}/api/bot/draf/18").mock(
        return_value=httpx.Response(200, json={"ok": True, "data": data})
    )
    p = await k.baca_draf(CHAT, 18, "kegiatan")
    assert rute.calls.last.request.content == b'{"jenis":"kegiatan"}'
    assert p.perlu_dicek == ("jam selesai",) and p.bisa_disimpan
    respx.post(f"{api}/api/bot/draf/18/simpan").mock(
        return_value=httpx.Response(
            400, json={"ok": False, "kode": "draf_kedaluwarsa", "pesan": "Kedaluwarsa."}
        )
    )
    with pytest.raises(PrakiraGalat) as e:
        await k.simpan_draf(CHAT, 18)
    assert e.value.kode == "draf_kedaluwarsa"
    await k.tutup()
