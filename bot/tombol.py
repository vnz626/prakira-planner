"""Tombol inline dan callback_data. Semua callback dibuat (`buat_*`) dan dibaca (`baca`) di sini.

Format callback: ``<awalan>:<arg1>:<arg2>``, ASCII, maksimal 64 byte. Awalan tahap 1:

    lh:ini | lh:besok | lh:minggu        lihat ringkasan (tombol navigasi)
    ak:putus | ak:batal                  konfirmasi /berhenti
    st:menu | st:pagi | st:malam         pengaturan: kembali ke menu / buka pilihan jam
    st:pagi:0630 | st:malam:2100         pengaturan: simpan jam
    sn:pengingat:1                       pengaturan: nyalakan (1) atau matikan (0) jenis notifikasi
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from bot import format as fmt

BATAS_BYTE = 64
PER_BARIS = 3
JAM_PAGI = ("0530", "0600", "0630", "0700", "0730", "0800", "0830", "0900")
JAM_MALAM = ("1900", "1930", "2000", "2030", "2100", "2130", "2200", "2230", "2300")
JENIS_SAKLAR = ("pagi", "malam", "mingguan", "pengingat")

POLA = {
    "lh": re.compile(r"(ini|besok|minggu)"),
    "ak": re.compile(r"(putus|batal)"),
    "st": re.compile(r"(menu|pagi|malam)(?::([0-2]\d[0-5]\d))?"),
    "sn": re.compile(rf"({'|'.join(JENIS_SAKLAR)}):([01])"),
}


@dataclass(frozen=True, slots=True)
class Aksi:
    """Hasil membaca callback_data. `awalan` kosong berarti tidak dikenal."""

    awalan: str
    arg: tuple[str, ...] = ()

    @property
    def dikenal(self) -> bool:
        return bool(self.awalan)


TIDAK_DIKENAL = Aksi("")


def _data(*bagian: str) -> str:
    teks = ":".join(bagian)
    if len(teks.encode()) > BATAS_BYTE:
        raise ValueError("callback_data melebihi 64 byte")
    return teks


def baca(data: str | None) -> Aksi:
    """callback_data -> Aksi. Data rusak atau tidak dikenal -> TIDAK_DIKENAL."""
    if not data or len(data.encode()) > BATAS_BYTE or ":" not in data:
        return TIDAK_DIKENAL
    awalan, sisa = data.split(":", 1)
    pola = POLA.get(awalan)
    cocok = pola.fullmatch(sisa) if pola else None
    if not cocok:
        return TIDAK_DIKENAL
    return Aksi(awalan, tuple(g for g in cocok.groups() if g is not None))


# ---------------------------------------------------------------------------
# callback_data
# ---------------------------------------------------------------------------


def buat_lihat(hari: str) -> str:
    return _data("lh", hari)


def buat_akun(aksi: str) -> str:
    return _data("ak", aksi)


def buat_atur_jam(jenis: str, jam: str | None = None) -> str:
    return _data("st", jenis, jam) if jam else _data("st", jenis)


def buat_saklar(jenis: str, nyala: bool) -> str:
    return _data("sn", jenis, "1" if nyala else "0")


# ---------------------------------------------------------------------------
# Papan tombol
# ---------------------------------------------------------------------------


def _tombol_web(label: str, url: str) -> list[InlineKeyboardButton]:
    """Tombol URL hanya untuk alamat publik; alamat lokal ditulis sebagai tautan di pesan."""
    return [InlineKeyboardButton(label, url=url)] if fmt.url_publik(url) else []


def _papan(*baris: list[InlineKeyboardButton]) -> InlineKeyboardMarkup | None:
    isi = [b for b in baris if b]
    return InlineKeyboardMarkup(isi) if isi else None


def mulai(web_url: str) -> InlineKeyboardMarkup | None:
    return _papan(_tombol_web("Buka Profil", f"{web_url}/profil#notifikasi-bot"))


def ringkasan_hari(web_url: str, besok: bool) -> InlineKeyboardMarkup | None:
    navigasi = (
        InlineKeyboardButton("Hari ini", callback_data=buat_lihat("ini"))
        if besok
        else InlineKeyboardButton("Besok", callback_data=buat_lihat("besok"))
    )
    return _papan([navigasi, *_tombol_web("Buka Rencana", f"{web_url}/rencana")])


def buka_rencana(web_url: str) -> InlineKeyboardMarkup | None:
    return _papan(_tombol_web("Buka Rencana", f"{web_url}/rencana"))


def konfirmasi_berhenti() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Putuskan", callback_data=buat_akun("putus")),
                InlineKeyboardButton("Batal", callback_data=buat_akun("batal")),
            ]
        ]
    )


def pengaturan(web_url: str, pengingat_nyala: bool) -> InlineKeyboardMarkup | None:
    saklar = "Pengingat sesi: matikan" if pengingat_nyala else "Pengingat sesi: nyalakan"
    return _papan(
        [
            InlineKeyboardButton("Ubah jam pagi", callback_data=buat_atur_jam("pagi")),
            InlineKeyboardButton("Ubah jam malam", callback_data=buat_atur_jam("malam")),
        ],
        [InlineKeyboardButton(saklar, callback_data=buat_saklar("pengingat", not pengingat_nyala))],
        _tombol_web("Buka Profil di web", f"{web_url}/profil#notifikasi-bot"),
    )


def pilih_jam(jenis: str) -> InlineKeyboardMarkup:
    """Pilihan jam per 30 menit (pagi 05.30-09.00, malam 19.00-23.00) dan tombol Kembali."""
    pilihan = JAM_PAGI if jenis == "pagi" else JAM_MALAM
    tombol = [
        InlineKeyboardButton(f"{j[:2]}.{j[2:]}", callback_data=buat_atur_jam(jenis, j))
        for j in pilihan
    ]
    baris = [tombol[i : i + PER_BARIS] for i in range(0, len(tombol), PER_BARIS)]
    baris.append([InlineKeyboardButton("Kembali", callback_data=buat_atur_jam("menu"))])
    return InlineKeyboardMarkup(baris)
