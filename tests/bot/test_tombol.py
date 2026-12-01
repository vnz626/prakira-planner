"""bot.tombol: callback_data bolak-balik, batas 64 byte, dan papan tombol."""

from __future__ import annotations

import pytest

from bot import tombol

WEB_PUBLIK = "https://prakira.example.com"
WEB_LOKAL = "http://127.0.0.1:5000"


@pytest.mark.parametrize(
    "data, awalan, arg",
    [
        (tombol.buat_lihat("besok"), "lh", ("besok",)),
        (tombol.buat_lihat("minggu"), "lh", ("minggu",)),
        (tombol.buat_akun("putus"), "ak", ("putus",)),
        (tombol.buat_atur_jam("menu"), "st", ("menu",)),
        (tombol.buat_atur_jam("pagi"), "st", ("pagi",)),
        (tombol.buat_atur_jam("pagi", "0630"), "st", ("pagi", "0630")),
        (tombol.buat_saklar("pengingat", True), "sn", ("pengingat", "1")),
        (tombol.buat_saklar("mingguan", False), "sn", ("mingguan", "0")),
    ],
)
def test_bolak_balik(data, awalan, arg):
    assert len(data.encode()) <= tombol.BATAS_BYTE
    assert tombol.baca(data) == tombol.Aksi(awalan, arg)


@pytest.mark.parametrize(
    "data",
    [
        None,
        "",
        "lh",
        "lh:lusa",
        "zz:1",
        "st:pagi:2599",
        "sn:pengingat:2",
        "ak:putus:lagi",
        "x" * 80,
    ],
)
def test_data_rusak_tidak_dikenal(data):
    assert tombol.baca(data) is tombol.TIDAK_DIKENAL
    assert not tombol.baca(data).dikenal


def test_semua_pilihan_jam_valid_dan_pendek():
    for jenis in ("pagi", "malam"):
        papan = tombol.pilih_jam(jenis)
        data = [b.callback_data for baris in papan.inline_keyboard for b in baris]
        assert data[-1] == "st:menu"
        assert all(tombol.baca(d).dikenal and len(d.encode()) <= 64 for d in data)
        assert all(len(baris) <= tombol.PER_BARIS for baris in papan.inline_keyboard)


def test_tombol_url_hanya_untuk_alamat_publik():
    publik = tombol.ringkasan_hari(WEB_PUBLIK, besok=False).inline_keyboard[0]
    assert [b.text for b in publik] == ["Besok", "Buka Rencana"]
    assert publik[1].url == f"{WEB_PUBLIK}/rencana"
    lokal = tombol.ringkasan_hari(WEB_LOKAL, besok=True).inline_keyboard[0]
    assert [b.text for b in lokal] == ["Hari ini"]
    assert tombol.buka_rencana(WEB_LOKAL) is None


def test_pengaturan_tombol_saklar_mengikuti_keadaan():
    nyala = tombol.pengaturan(WEB_LOKAL, pengingat_nyala=True).inline_keyboard
    assert nyala[1][0].text == "Pengingat sesi: matikan"
    assert nyala[1][0].callback_data == "sn:pengingat:0"
    mati = tombol.pengaturan(WEB_LOKAL, pengingat_nyala=False).inline_keyboard
    assert mati[1][0].callback_data == "sn:pengingat:1"
