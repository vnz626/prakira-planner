"""bot.format: nilai murni."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from bot import format as fmt

SELASA = datetime(2026, 12, 1, 10, 0)


@pytest.mark.parametrize(
    "persen, hasil",
    [
        (0, "□□□□□□□□□□"),
        (29, "■■■□□□□□□□"),
        (71, "■■■■■■■□□□"),
        (99, "■■■■■■■■■■"),
        (100, "■■■■■■■■■■"),
        (140, "■■■■■■■■■■"),
    ],
)
def test_batang_beban(persen, hasil):
    assert fmt.batang_beban(persen) == hasil


def test_angka_durasi_tanggal():
    assert (fmt.angka(8.5), fmt.angka(7.0), fmt.angka(1.25)) == ("8,5", "7", "1,2")
    assert (fmt.durasi(30), fmt.durasi(60), fmt.durasi(150)) == ("30 mnt", "1 jam", "2,5 jam")
    assert fmt.durasi(255) == "4 jam 15 mnt"
    assert fmt.tanggal_pendek(date(2026, 12, 3)) == "Kam, 3 Des"


def test_escape_dan_tautan():
    assert fmt.escape("<b>Rapat & kumpul</b>") == "&lt;b&gt;Rapat &amp; kumpul&lt;/b&gt;"
    assert fmt.tautan("Buka", 'http://x/a?b="c"') == '<a href="http://x/a?b=&quot;c&quot;">Buka</a>'


@pytest.mark.parametrize(
    "url, publik",
    [
        ("http://127.0.0.1:5000", False),
        ("http://localhost:5000/rencana", False),
        ("http://192.168.1.5:5000", False),
        ("https://prakira.example.com", True),
    ],
)
def test_url_publik(url, publik):
    assert fmt.url_publik(url) is publik


def test_potong_di_batas_baris():
    teks = "\n".join(f"baris {i}" for i in range(1000))
    hasil = fmt.potong(teks, batas=100)
    assert len(hasil) <= 100 and hasil.endswith("\n…")
    assert fmt.potong("pendek") == "pendek"


@pytest.mark.parametrize(
    "argumen, waktu, tanggal, jumlah, sebutan",
    [
        ("", SELASA, date(2026, 12, 1), 1, "hari ini"),
        ("", datetime(2026, 12, 1, 18, 30), date(2026, 12, 2), 1, "besok"),
        ("besok", SELASA, date(2026, 12, 2), 1, "besok"),
        ("Kamis", SELASA, date(2026, 12, 3), 1, "Kamis"),
        ("selasa", SELASA, date(2026, 12, 1), 1, "hari ini"),
        ("senin", SELASA, date(2026, 12, 7), 1, "Senin"),
        ("minggu", SELASA, date(2026, 12, 1), 7, "7 hari"),
    ],
)
def test_baca_argumen_luang(argumen, waktu, tanggal, jumlah, sebutan):
    hasil = fmt.baca_argumen_luang(argumen, waktu)
    assert (hasil.tanggal, hasil.jumlah_hari, hasil.sebutan) == (tanggal, jumlah, sebutan)


def test_argumen_luang_tidak_dikenal():
    assert fmt.baca_argumen_luang("lusa", SELASA) is None
