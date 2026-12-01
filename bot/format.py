"""Helper murni: waktu WIB, angka, tanggal, batang beban, escape, potong, argumen /luang."""

from __future__ import annotations

import html
import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

ZONA = ZoneInfo("Asia/Jakarta")
BATAS_PESAN = 4096  # batas panjang pesan Telegram
KOTAK = 10
KOTAK_ISI, KOTAK_KOSONG = "■", "□"
JAM_PINDAH_KE_BESOK = 18  # /luang tanpa argumen setelah jam ini menampilkan besok
HARI_SEMINGGU = 7

NAMA_HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
NAMA_BULAN = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
# "minggu" sengaja tidak ada: /luang minggu berarti 7 hari, bukan hari Minggu
ARGUMEN_HARI = {nama.lower(): i for i, nama in enumerate(NAMA_HARI[:6])} | {"jumat": 4, "jum'at": 4}
HOST_LOKAL = ("localhost", "127.", "0.0.0.0", "10.", "192.168.", "[::1]")


def sekarang() -> datetime:
    """Waktu sekarang di WIB, tanpa info zona (sama dengan waktu.sekarang() di server)."""
    return datetime.now(ZONA).replace(tzinfo=None)


def angka(x: float) -> str:
    """8.5 -> '8,5', 7.0 -> '7'."""
    x = round(float(x), 1)
    return str(int(x)) if x == int(x) else str(x).replace(".", ",")


def durasi(menit: int) -> str:
    """30 -> '30 mnt', 90 -> '1,5 jam', 255 -> '4 jam 15 mnt'."""
    if menit < 60:
        return f"{menit} mnt"
    if menit % 30 == 0:
        return f"{angka(menit / 60)} jam"
    return f"{menit // 60} jam {menit % 60} mnt"


def tanggal_pendek(t: date) -> str:
    """'Rab, 2 Des'."""
    return f"{NAMA_HARI[t.weekday()][:3]}, {t.day} {NAMA_BULAN[t.month - 1]}"


def batang_beban(persen: int) -> str:
    """Sepuluh kotak sesuai persen beban (dibulatkan; di atas 100% tetap penuh): '■■■■■■■□□□'."""
    isi = max(0, min(KOTAK, math.floor(persen / 10 + 0.5)))
    return KOTAK_ISI * isi + KOTAK_KOSONG * (KOTAK - isi)


def escape(teks: object) -> str:
    """Escape untuk parse_mode HTML. Dipakai untuk semua teks dari pengguna atau database."""
    return html.escape(str(teks))


def tautan(label: str, url: str) -> str:
    return f'<a href="{escape(url)}">{escape(label)}</a>'


def url_publik(url: str) -> bool:
    """Telegram menolak tombol URL ke alamat lokal; alamat lokal ditulis sebagai tautan teks."""
    host = urlparse(url).hostname or ""
    return bool(host) and not host.startswith(HOST_LOKAL) and host != "localhost"


def potong(teks: str, batas: int = BATAS_PESAN, akhiran: str = "\n…") -> str:
    """Memotong pesan yang terlalu panjang di batas baris terakhir yang muat."""
    if len(teks) <= batas:
        return teks
    ruang = batas - len(akhiran)
    potongan = teks[:ruang]
    if "\n" in potongan:
        potongan = potongan[: potongan.rindex("\n")]
    return potongan + akhiran


@dataclass(frozen=True, slots=True)
class PermintaanLuang:
    """Hasil membaca argumen /luang."""

    tanggal: date
    jumlah_hari: int
    sebutan: str  # "hari ini", "besok", "Kamis", atau "7 hari"


def baca_argumen_luang(argumen: str, waktu: datetime) -> PermintaanLuang | None:
    """'' -> hari ini (setelah 18.00: besok); 'besok'; nama hari (terdekat mulai hari ini);
    'minggu' -> 7 hari. Argumen lain -> None."""
    arg = argumen.strip().lower()
    hari_ini = waktu.date()
    if not arg:
        if waktu.hour >= JAM_PINDAH_KE_BESOK:
            return PermintaanLuang(hari_ini + timedelta(days=1), 1, "besok")
        return PermintaanLuang(hari_ini, 1, "hari ini")
    if arg == "besok":
        return PermintaanLuang(hari_ini + timedelta(days=1), 1, "besok")
    if arg == "minggu":
        return PermintaanLuang(hari_ini, HARI_SEMINGGU, "7 hari")
    if arg in ARGUMEN_HARI:
        selisih = (ARGUMEN_HARI[arg] - hari_ini.weekday()) % HARI_SEMINGGU
        tanggal = hari_ini + timedelta(days=selisih)
        sebutan = (
            "hari ini"
            if selisih == 0
            else "besok"
            if selisih == 1
            else NAMA_HARI[tanggal.weekday()]
        )
        return PermintaanLuang(tanggal, 1, sebutan)
    return None
