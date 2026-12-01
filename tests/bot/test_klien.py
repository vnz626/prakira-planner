"""bot.klien dengan respx (mock httpx): sukses, galat dengan kode, timeout, retry hanya GET."""

from __future__ import annotations

from datetime import date

import httpx
import pytest
import respx

from bot.klien import PrakiraClient, PrakiraGalat, PrakiraTidakTersedia

API = "http://api.uji"
CHAT = 42
HARI = {
    "tanggal": "2026-12-01",
    "judul": "Selasa, 1 Des",
    "level": "normal",
    "level_nama": "Normal",
    "persen": 58,
    "jam_terisi": 7,
    "jam_aktif": 12,
    "segmen": [{"nama": "Kuliah", "jam": 5}],
    "isi": [{"jam": "07.00", "teks": "Basis Data", "jenis": "kuliah", "selesai": False}],
    "catatan": [],
    "kosong": False,
}


@pytest.fixture
async def klien():
    k = PrakiraClient(API, "rahasia", httpx.AsyncClient(base_url=API, timeout=1), jeda_ulang=0)
    yield k
    await k.tutup()


@respx.mock
async def test_ringkasan_hari_mengirim_header_dan_membaca_data(klien):
    rute = respx.get(f"{API}/api/bot/hari").mock(
        return_value=httpx.Response(200, json={"ok": True, "data": HARI})
    )
    hasil = await klien.ringkasan_hari(CHAT, date(2026, 12, 1))
    permintaan = rute.calls.last.request
    assert permintaan.headers["X-Prakira-Bot-Token"] == "rahasia"
    assert permintaan.headers["X-Telegram-Chat-Id"] == "42"
    assert permintaan.url.params["tanggal"] == "2026-12-01"
    assert hasil.judul == "Selasa, 1 Des" and hasil.isi[0].teks == "Basis Data"


@respx.mock
async def test_galat_dengan_kode(klien):
    respx.get(f"{API}/api/bot/hari").mock(
        return_value=httpx.Response(
            403, json={"ok": False, "kode": "belum_tertaut", "pesan": "Akun belum tertaut."}
        )
    )
    with pytest.raises(PrakiraGalat) as e:
        await klien.ringkasan_hari(CHAT, date(2026, 12, 1))
    assert e.value.kode == "belum_tertaut"


@respx.mock
async def test_get_diulang_dua_kali_setelah_timeout(klien):
    rute = respx.get(f"{API}/api/bot/deadline").mock(
        side_effect=[
            httpx.ConnectTimeout("lambat"),
            httpx.ConnectError("putus"),
            httpx.Response(200, json={"ok": True, "data": {"deadline": [], "lainnya": 0}}),
        ]
    )
    hasil = await klien.deadline(CHAT)
    assert rute.call_count == 3 and hasil.deadline == ()


@respx.mock
async def test_get_menyerah_setelah_tiga_kali(klien):
    rute = respx.get(f"{API}/api/bot/pengaturan").mock(side_effect=httpx.ConnectTimeout("lambat"))
    with pytest.raises(PrakiraTidakTersedia):
        await klien.pengaturan(CHAT)
    assert rute.call_count == 3


@respx.mock
async def test_post_tidak_diulang(klien):
    rute = respx.post(f"{API}/api/bot/tautkan").mock(side_effect=httpx.ConnectTimeout("lambat"))
    with pytest.raises(PrakiraTidakTersedia):
        await klien.tautkan(CHAT, "123456")
    assert rute.call_count == 1


@respx.mock
async def test_server_galat_500_dan_bukan_json(klien):
    respx.get(f"{API}/api/bot/minggu").mock(return_value=httpx.Response(500, text="Internal"))
    with pytest.raises(PrakiraTidakTersedia):
        await klien.ringkasan_minggu(CHAT, date(2026, 12, 1))
    respx.get(f"{API}/api/bot/luang").mock(return_value=httpx.Response(200, text="<html>"))
    with pytest.raises(PrakiraTidakTersedia):
        await klien.luang(CHAT, date(2026, 12, 1))


@respx.mock
async def test_ubah_pengaturan_mengirim_json(klien):
    data = {
        "notif_pagi": True,
        "jam_pagi": "07:00",
        "notif_malam": True,
        "jam_malam": "21:00",
        "notif_mingguan": True,
        "notif_pengingat": False,
        "menit_pengingat": 10,
        "jam_tenang_mulai": "22:00",
        "jam_tenang_selesai": "06:00",
    }
    rute = respx.patch(f"{API}/api/bot/pengaturan").mock(
        return_value=httpx.Response(200, json={"ok": True, "data": data})
    )
    hasil = await klien.ubah_pengaturan(CHAT, jam_pagi="07:00")
    assert rute.calls.last.request.content == b'{"jam_pagi":"07:00"}'
    assert hasil.jam_pagi == "07:00"
