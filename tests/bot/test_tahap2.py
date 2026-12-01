"""Bot tahap 2: tombol catat/check-in/pengingat, pesan notifikasi, handler, dan tugas notifikasi."""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
import respx
from telegram.error import Forbidden

from bot import format as fmt
from bot import pesan, tombol
from bot.config import BotConfig
from bot.handlers import catat, checkin, notifikasi
from bot.klien import PrakiraClient, PrakiraGalat
from bot.model import (
    Besok,
    DaftarSesi,
    Dicatat,
    HasilAksi,
    HasilCatatSemua,
    Notifikasi,
    NotifMalam,
    NotifMingguan,
    NotifPagi,
    NotifPengingat,
    Peringatan,
    PerluCheckin,
    RingkasanHari,
    Sesi,
)

CHAT = 42
WEB = "http://127.0.0.1:5000"
SELASA = date(2026, 12, 1)
AI = Sesi(1, 7, "Presentasi AI", SELASA, "13.30", "15.00", 90, 40)
UAS = Sesi(2, 8, "UAS Basis Data", SELASA, "19.00", "21.00", 120, 50)
KURANG = Peringatan(
    8,
    "UAS Basis Data",
    "1,5",
    date(2026, 12, 3),
    90,
    "Tambah 1,5 jam Kamis",
    date(2026, 12, 6),
    "Pakai hari Minggu",
    "Prioritaskan UAS",
)


# ---------------------------------------------------------------------------
# Tombol
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "data, arg",
    [
        ("ca:20261201", ("20261201",)),
        ("cs:42", ("42",)),
        ("cr:42", ("42",)),
        ("cd:42:s", ("42", "s")),
        ("cm:42:60", ("42", "60")),
        ("cp:42:60:70", ("42", "60", "70")),
        ("cp:42:60:-1", ("42", "60", "-1")),
        ("ct:42", ("42",)),
        ("kt:9", ("9",)),
        ("ks:5", ("5",)),
        ("pm:42", ("42",)),
        ("pt:42:1900", ("42", "1900")),
        ("ph:42", ("42",)),
        ("kk:20261203:90", ("20261203", "90")),
        ("kl:20261206", ("20261206",)),
        ("pr:5", ("5",)),
    ],
)
def test_awalan_tahap2_bolak_balik(data, arg):
    assert len(data.encode()) <= tombol.BATAS_BYTE
    assert tombol.baca(data).arg == arg


@pytest.mark.parametrize("data", ["ks:4", "kt:3", "cd:42:x", "ca:2026-12-01", "pt:42", "cp:42:60"])
def test_awalan_tahap2_rusak(data):
    assert not tombol.baca(data).dikenal


def test_semua_tombol_papan_tahap2_valid():
    papan = [
        tombol.rangkuman_sesi(SELASA, 42),
        tombol.catat_sesi(42),
        tombol.tidur(),
        tombol.stres(),
        tombol.pilih_durasi(42, (30, 60)),
        tombol.pilih_progres(42, 60, 40),
        tombol.pengingat(42, "19.00"),
        tombol.peringatan(KURANG),
    ]
    for p in papan:
        for baris in p.inline_keyboard:
            assert len(baris) <= tombol.PER_BARIS
            for b in baris:
                assert tombol.baca(b.callback_data).dikenal


def test_pilihan_durasi_dan_progres():
    assert tombol.pilihan_durasi(90, "s") == (30, 60)
    assert tombol.pilihan_durasi(90, "l") == (120, 150, 180, 240)
    assert tombol.pilihan_progres(40) == (50, 60, 70, 80)
    assert tombol.pilihan_progres(85) == (90,)
    assert tombol.pilihan_progres(95) == ()
    stres = [b.text for baris in tombol.stres().inline_keyboard for b in baris]
    assert stres == ["1–3", "4–6", "7–8", "9–10"]
    assert tombol.tidur().inline_keyboard[-1][-1].callback_data == "kt:9"


# ---------------------------------------------------------------------------
# Pesan
# ---------------------------------------------------------------------------


def test_pesan_catat_sesuai_contoh():
    assert pesan.rangkuman_sesi((AI, UAS)) == (
        "<b>Rangkuman hari ini</b>\nAda 2 sesi persiapan yang belum dicatat:\n"
        "13.30  Presentasi AI · 1,5 jam\n19.00  UAS Basis Data · 2 jam"
    )
    assert pesan.catat_satu(AI) == "<b>Presentasi AI</b> · 13.30–15.00 (1,5 jam)"
    assert pesan.tanya_progres(AI) == "Progres Presentasi AI sekarang? Sebelumnya 40%."
    daftar = (Dicatat("Presentasi AI", 90, 75), Dicatat("UAS Basis Data", 120, 60))
    assert pesan.dicatat(daftar) == (
        "<b>Dicatat</b>\nPresentasi AI · 1,5 jam · 75%\nUAS Basis Data · 2 jam · 60%"
    )
    assert pesan.dicatat(daftar, "Ditambah 1 jam di Kamis 16.00.").endswith("Kamis 16.00.")


def test_pesan_notifikasi():
    hari = RingkasanHari(SELASA, "Selasa, 1 Des", "normal", "Normal", 58, 7, 12, (), (), (), True)
    pagi = pesan.ringkasan_pagi(NotifPagi("Rani", hari, ("UAS Basis Data masih kurang 1,5 jam.",)))
    assert pagi.startswith("<b>Selamat pagi, Rani</b>\n\n<b>Selasa, 1 Des · Normal</b>")
    assert pagi.endswith("Perhatian: UAS Basis Data masih kurang 1,5 jam.")
    mingguan = NotifMingguan(
        "Minggu depan · 7–13 Des", (("Rabu", "Penuh"), ("Kamis", "Padat")), 4, 6, 9, ()
    )
    assert pesan.ringkasan_mingguan(mingguan) == (
        "<b>Minggu depan · 7–13 Des</b>\nHari terberat: Rabu (Penuh) dan Kamis (Padat)\n"
        "Deadline: 4 · Kegiatan: 6 · Persiapan terjadwal: 9 jam\nKurang waktu: tidak ada"
    )
    assert pesan.pengingat(UAS) == (
        "<b>Sebentar lagi</b> · 19.00–21.00\nPersiapan: UAS Basis Data · 2 jam"
    )
    assert pesan.peringatan(KURANG) == "UAS Basis Data masih kurang 1,5 jam sebelum tenggat."


def test_susun_malam_urutan_tetap_dan_judul():
    lengkap = NotifMalam(
        SELASA, (AI,), PerluCheckin(True, True), Besok("Penuh", 99, "kuliah 7 jam"), (KURANG,)
    )
    bagian = notifikasi.susun_malam(lengkap)
    assert [t.split("\n")[0] for t, _ in bagian] == [
        "<b>Rangkuman hari ini</b>",
        "Tidur semalam?",
        "Besok: Penuh (99%) · kuliah 7 jam.",
        "UAS Basis Data masih kurang 1,5 jam sebelum tenggat.",
    ]
    # Tanpa sesi: judul pindah ke bagian pertama; check-in mulai dari stres kalau tidur sudah diisi
    tanpa_sesi = notifikasi.susun_malam(NotifMalam(SELASA, (), PerluCheckin(False, True), None, ()))
    assert tanpa_sesi[0][0] == "<b>Rangkuman hari ini</b>\nStres hari ini?"


# ---------------------------------------------------------------------------
# Handler
# ---------------------------------------------------------------------------


def buat_update(callback: str | None = None, teks: str | None = None, balas=None):
    pesan_masuk = SimpleNamespace(text=teks, reply_text=AsyncMock(), reply_to_message=balas)
    query = None
    if callback:
        query = SimpleNamespace(data=callback, answer=AsyncMock(), edit_message_text=AsyncMock())
    return SimpleNamespace(
        update_id=1,
        effective_chat=SimpleNamespace(id=CHAT, send_action=AsyncMock()),
        effective_message=pesan_masuk,
        callback_query=query,
    )


def buat_context(**metode):
    klien = SimpleNamespace(**{n: AsyncMock(**v) for n, v in metode.items()})
    return SimpleNamespace(
        bot_data={"klien": klien, "config": BotConfig("t", "r", WEB, WEB, "INFO")},
        args=[],
        bot=SimpleNamespace(id=999, send_message=AsyncMock()),
    )


def diedit(update):
    return update.callback_query.edit_message_text.call_args


async def test_semua_sesuai_rencana():
    hasil = HasilCatatSemua((Dicatat("Presentasi AI", 90, 75),), "")
    context = buat_context(catat_semua={"return_value": hasil})
    update = buat_update("ca:20261201")
    await catat.tombol_catat(update, context)
    context.bot_data["klien"].catat_semua.assert_awaited_once_with(CHAT, SELASA)
    assert diedit(update).args[0] == "<b>Dicatat</b>\nPresentasi AI · 1,5 jam · 75%"


async def test_tombol_lama_sesi_sudah_dicatat():
    context = buat_context(sesi_belum_dicatat={"return_value": DaftarSesi((), ())}, catat_sesi={})
    update = buat_update("cr:1")
    await catat.tombol_catat(update, context)
    assert diedit(update).args[0] == pesan.sudah_dicatat()
    context.bot_data["klien"].catat_sesi.assert_not_awaited()


async def test_progres_lewati_lalu_sesi_berikutnya():
    context = buat_context(
        catat_sesi={"return_value": HasilAksi("Dicatat.")},
        sesi_belum_dicatat={"return_value": DaftarSesi((UAS,), ())},
    )
    update = buat_update("cp:1:60:-1")
    await catat.tombol_catat(update, context)
    context.bot_data["klien"].catat_sesi.assert_awaited_once_with(CHAT, 1, 60, None)
    assert diedit(update).args[0] == pesan.catat_satu(UAS)


async def test_sesi_terakhir_menampilkan_ringkasan_dan_penyesuaian():
    context = buat_context(
        tidak_sempat={"return_value": HasilAksi("Waktunya dipindah ke Kamis 16.00.")},
        sesi_belum_dicatat={"return_value": DaftarSesi((), (Dicatat("Presentasi AI", 90, 75),))},
    )
    update = buat_update("ct:2")
    await catat.tombol_catat(update, context)
    assert diedit(update).args[0].endswith("Waktunya dipindah ke Kamis 16.00.")


async def test_checkin_tidur_lalu_stres_lalu_cerita():
    context = buat_context(checkin={"return_value": HasilAksi("Tersimpan.")})
    update = buat_update("kt:7")
    await checkin.tombol_checkin(update, context)
    context.bot_data["klien"].checkin.assert_awaited_once_with(CHAT, tidur=7)
    assert diedit(update).args[0] == pesan.tanya_stres()

    update = buat_update("ks:9")
    await checkin.tombol_checkin(update, context)
    context.bot_data["klien"].checkin.assert_awaited_with(CHAT, stres=9)
    assert diedit(update).args[0] == pesan.tanya_cerita()


async def test_cerita_hanya_dari_balasan_ajakan():
    ajakan = SimpleNamespace(from_user=SimpleNamespace(id=999), text=pesan.tanya_cerita())
    context = buat_context(checkin={"return_value": HasilAksi("Makasih sudah cerita.")})
    update = buat_update(teks="capek habis rapat", balas=ajakan)
    await checkin.cerita(update, context)
    context.bot_data["klien"].checkin.assert_awaited_once_with(CHAT, cerita="capek habis rapat")
    assert update.effective_message.reply_text.call_args.args[0] == "Makasih sudah cerita."

    lain = SimpleNamespace(from_user=SimpleNamespace(id=999), text="Tidur semalam?")
    update = buat_update(teks="halo", balas=lain)
    context = buat_context(checkin={}, buat_draf={"return_value": 18})
    await checkin.cerita(update, context)
    context.bot_data["klien"].checkin.assert_not_awaited()
    # Balasan ke pesan lain = teks bebas: ditanya jenisnya
    assert update.effective_message.reply_text.call_args.args[0] == pesan.tanya_jenis("halo")


async def test_tunda_slot_tidak_kosong(monkeypatch):
    monkeypatch.setattr(fmt, "sekarang", lambda: datetime(2026, 12, 1, 18, 50))
    context = buat_context(pindah_sesi={"side_effect": PrakiraGalat("slot_tidak_kosong")})
    update = buat_update("pt:2:1900")
    await notifikasi.tombol_pengingat(update, context)
    context.bot_data["klien"].pindah_sesi.assert_awaited_once_with(CHAT, 2, SELASA, "20:00")
    assert diedit(update).args[0] == "Jam 20.00 tidak kosong. Pilih Pindah hari?"
    papan = diedit(update).kwargs["reply_markup"]
    assert papan.inline_keyboard[0][0].callback_data == "ph:2"


async def test_pindah_hari_dan_peringatan():
    pengganti = Sesi(5, 8, "UAS Basis Data", date(2026, 12, 4), "13.00", "15.00", 120, 50)
    context = buat_context(
        pindah_hari={"return_value": pengganti},
        tambah_kapasitas={"return_value": HasilAksi("Jam belajar Kamis ditambah.")},
    )
    update = buat_update("ph:2")
    await notifikasi.tombol_pengingat(update, context)
    assert diedit(update).args[0] == "Dipindah ke Jum, 4 Des 13.00."
    update = buat_update("kk:20261203:90")
    await notifikasi.tombol_peringatan(update, context)
    context.bot_data["klien"].tambah_kapasitas.assert_awaited_once_with(CHAT, date(2026, 12, 3), 90)


# ---------------------------------------------------------------------------
# Tugas notifikasi
# ---------------------------------------------------------------------------

MALAM = Notifikasi(
    CHAT, "malam:2026-12-01", "malam", NotifMalam(SELASA, (AI,), PerluCheckin(True, True), None, ())
)


async def test_malam_satu_bunyi_lalu_ditandai_terkirim():
    context = buat_context(notifikasi={"return_value": (MALAM,)}, notifikasi_terkirim={})
    await notifikasi.kirim_notifikasi(context)
    kiriman = context.bot.send_message.await_args_list
    assert [k.kwargs["disable_notification"] for k in kiriman] == [False, True]
    context.bot_data["klien"].notifikasi_terkirim.assert_awaited_once_with(CHAT, "malam:2026-12-01")


async def test_diblokir_memutus_tautan_dan_tetap_ditandai():
    context = buat_context(
        notifikasi={"return_value": (MALAM,)}, notifikasi_terkirim={}, putuskan={}
    )
    context.bot.send_message = AsyncMock(side_effect=Forbidden("blocked"))
    await notifikasi.kirim_notifikasi(context)
    context.bot_data["klien"].putuskan.assert_awaited_once_with(CHAT)
    context.bot_data["klien"].notifikasi_terkirim.assert_awaited_once()


async def test_pengingat_berisi_tombol_dengan_jam():
    notif = Notifikasi(CHAT, "pengingat:sesi-2", "pengingat", NotifPengingat(UAS))
    [(teks, papan)] = notifikasi.susun(notif)
    assert [b.callback_data for b in papan.inline_keyboard[0]] == ["pm:2", "pt:2:1900", "ph:2"]


# ---------------------------------------------------------------------------
# Klien
# ---------------------------------------------------------------------------


@respx.mock
async def test_klien_catat_sesi_dan_notifikasi():
    api = "http://api.uji"
    klien = PrakiraClient(api, "r", httpx.AsyncClient(base_url=api), jeda_ulang=0)
    rute = respx.patch(f"{api}/api/sesi/42").mock(
        return_value=httpx.Response(200, json={"ok": True, "data": {"pesan": "Dicatat: 1 jam."}})
    )
    hasil = await klien.catat_sesi(CHAT, 42, 60, 70)
    assert rute.calls.last.request.content == b'{"catat":{"menit":60,"persen":70}}'
    assert hasil.pesan == "Dicatat: 1 jam."
    data = {
        "chat_id": CHAT,
        "kunci": "pengingat:sesi-2",
        "jenis": "pengingat",
        "data": {
            "sesi": {
                "id": 2,
                "deadline_id": 8,
                "judul": "UAS",
                "tanggal": "2026-12-01",
                "jam_mulai": "19.00",
                "jam_selesai": "21.00",
                "menit": 120,
                "progres": 0,
            }
        },
    }
    respx.get(f"{api}/api/bot/notifikasi").mock(
        return_value=httpx.Response(200, json={"ok": True, "data": {"notifikasi": [data]}})
    )
    [notif] = await klien.notifikasi()
    assert isinstance(notif.isi, NotifPengingat) and notif.isi.sesi.menit == 120
    await klien.tutup()
