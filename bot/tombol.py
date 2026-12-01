"""Tombol inline dan callback_data. Semua callback dibuat (`buat_*`) dan dibaca (`baca`) di sini.

Format callback: ``<awalan>:<arg1>:<arg2>``, ASCII, maksimal 64 byte. Awalan tahap 1:

    lh:ini | lh:besok | lh:minggu        lihat ringkasan (tombol navigasi)
    ak:putus | ak:batal                  konfirmasi /berhenti
    st:menu | st:pagi | st:malam         pengaturan: kembali ke menu / buka pilihan jam
    st:pagi:0630 | st:malam:2100         pengaturan: simpan jam
    sn:pengingat:1                       pengaturan: nyalakan (1) atau matikan (0) jenis notifikasi

Tahap 2 (lihat rancangan bagian 8):

    ca:20261201  catat semua sesi tanggal itu     cs:42  mulai catat satu per satu dari sesi 42
    cr:42        sesi sesuai rencana              cd:42:s / cd:42:l  pilih durasi lebih singkat/lama
    cm:42:60     durasi 60 menit, tanya progres   cp:42:60:70  simpan (progres -1 = otomatis)
    ct:42        tidak sempat                     kt:7 / ks:5  check-in tidur / stres
    pm:42 pt:42:1900 ph:42  pengingat: mulai, tunda 1 jam dari 19.00, pindah hari
    kk:20261203:90  tambah kapasitas   kl:20261206  buka hari libur   pr:5  prioritaskan deadline
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from bot import format as fmt
from bot.model import Peringatan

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
    "ca": re.compile(r"(\d{8})"),
    "cs": re.compile(r"(\d{1,9})"),
    "cr": re.compile(r"(\d{1,9})"),
    "cd": re.compile(r"(\d{1,9}):([sl])"),
    "cm": re.compile(r"(\d{1,9}):(\d{1,3})"),
    "cp": re.compile(r"(\d{1,9}):(\d{1,3}):(-1|\d{1,3})"),
    "ct": re.compile(r"(\d{1,9})"),
    "kt": re.compile(r"([5-9])"),
    "ks": re.compile(r"([2579])"),
    "pm": re.compile(r"(\d{1,9})"),
    "pt": re.compile(r"(\d{1,9}):([0-2]\d[0-5]\d)"),
    "ph": re.compile(r"(\d{1,9})"),
    "kk": re.compile(r"(\d{8}):(\d{1,3})"),
    "kl": re.compile(r"(\d{8})"),
    "pr": re.compile(r"(\d{1,9})"),
    "dj": re.compile(r"([kdc]):(\d{1,9})"),
    "ds": re.compile(r"(\d{1,9})"),
    "db": re.compile(r"(\d{1,9})"),
    "pj": re.compile(r"(\d{1,9}):(\d{1,4}):(-1|\d{1,3})"),
    "pn": re.compile(r"(\d{1,9})"),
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


def _per_baris(tombol: list[InlineKeyboardButton]) -> list[list[InlineKeyboardButton]]:
    """Pecah deretan tombol menjadi baris berisi paling banyak PER_BARIS tombol."""
    return [tombol[i : i + PER_BARIS] for i in range(0, len(tombol), PER_BARIS)]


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
    baris = _per_baris(tombol)
    baris.append([InlineKeyboardButton("Kembali", callback_data=buat_atur_jam("menu"))])
    return InlineKeyboardMarkup(baris)


# ---------------------------------------------------------------------------
# Tahap 2: catat sesi, check-in, pengingat, peringatan
# ---------------------------------------------------------------------------

PILIHAN_DURASI = (30, 60, 90, 120, 150, 180, 240)
PILIHAN_TIDUR = (("5", "5"), ("6", "6"), ("7", "7"), ("8", "8"), ("9+", "9"))
PILIHAN_STRES = (("1–3", "2"), ("4–6", "5"), ("7–8", "7"), ("9–10", "9"))
JUMLAH_PILIHAN_PROGRES = 4
LANGKAH_PROGRES = 10
PROGRES_LEWATI = -1


def tanggal_data(t: date) -> str:
    return t.strftime("%Y%m%d")


def baca_tanggal(teks: str) -> date:
    return datetime.strptime(teks, "%Y%m%d").date()


def _t(label: str, *bagian: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(label, callback_data=_data(*bagian))


def rangkuman_sesi(tanggal: date, sesi_pertama: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [_t("Semua sesuai rencana", "ca", tanggal_data(tanggal))],
            [_t("Catat satu per satu", "cs", str(sesi_pertama))],
        ]
    )


def catat_sesi(sesi_id: int) -> InlineKeyboardMarkup:
    i = str(sesi_id)
    return InlineKeyboardMarkup(
        [
            [_t("Sesuai rencana", "cr", i)],
            [_t("Lebih singkat", "cd", i, "s"), _t("Lebih lama", "cd", i, "l")],
            [_t("Tidak sempat", "ct", i)],
        ]
    )


def pilihan_durasi(rencana: int, arah: str) -> tuple[int, ...]:
    """Durasi yang masuk akal: lebih singkat (s) atau lebih lama (l) dari rencana."""
    if arah == "s":
        return tuple(m for m in PILIHAN_DURASI if m < rencana)
    return tuple(m for m in PILIHAN_DURASI if m > rencana)


def pilih_durasi(sesi_id: int, menit: tuple[int, ...]) -> InlineKeyboardMarkup:
    tombol = [_t(fmt.durasi(m), "cm", str(sesi_id), str(m)) for m in menit]
    return InlineKeyboardMarkup(_per_baris(tombol))


def pilihan_progres(sekarang: int) -> tuple[int, ...]:
    """Empat pilihan kelipatan 10 di atas progres sekarang (di bawah 100)."""
    mulai = (sekarang // LANGKAH_PROGRES + 1) * LANGKAH_PROGRES
    nilai = range(mulai, 100, LANGKAH_PROGRES)
    return tuple(nilai)[:JUMLAH_PILIHAN_PROGRES]


def pilih_progres(sesi_id: int, menit: int, sekarang: int) -> InlineKeyboardMarkup:
    i, m = str(sesi_id), str(menit)
    persen = [_t(f"{p}%", "cp", i, m, str(p)) for p in pilihan_progres(sekarang)]
    akhir = [_t("Beres 100%", "cp", i, m, "100"), _t("Lewati", "cp", i, m, str(PROGRES_LEWATI))]
    return InlineKeyboardMarkup([*_per_baris(persen), akhir])


def tidur() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(_per_baris([_t(lbl, "kt", n) for lbl, n in PILIHAN_TIDUR]))


def stres() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(_per_baris([_t(lbl, "ks", n) for lbl, n in PILIHAN_STRES]))


def pengingat(sesi_id: int, jam_mulai: str) -> InlineKeyboardMarkup:
    """Tombol pengingat. `jam_mulai` ('19.00') ikut di callback tunda; bot tidak menyimpan state."""
    i = str(sesi_id)
    return InlineKeyboardMarkup(
        [
            [
                _t("Mulai", "pm", i),
                _t("Tunda 1 jam", "pt", i, jam_mulai.replace(".", "")),
                _t("Pindah hari", "ph", i),
            ]
        ]
    )


def pindah_hari(sesi_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[_t("Pindah hari", "ph", str(sesi_id))]])


def peringatan(p: Peringatan) -> InlineKeyboardMarkup | None:
    """Aksi untuk deadline yang kurang waktu: tambah jam, pakai hari libur, prioritaskan."""
    tombol = []
    if p.tambah_tanggal and p.tambah_menit and p.tambah_label:
        tombol.append(_t(p.tambah_label, "kk", tanggal_data(p.tambah_tanggal), str(p.tambah_menit)))
    if p.libur_tanggal and p.libur_label:
        tombol.append(_t(p.libur_label, "kl", tanggal_data(p.libur_tanggal)))
    if p.prioritas_label:
        tombol.append(_t("Prioritaskan", "pr", str(p.deadline_id)))
    return InlineKeyboardMarkup(_per_baris(tombol)) if tombol else None


# ---------------------------------------------------------------------------
# Tahap 3: draf teks bebas dan konfirmasi progres dari cerita
# ---------------------------------------------------------------------------

# Huruf jenis draf di callback_data
JENIS_DRAF = {"k": "kegiatan", "d": "deadline", "c": "cerita"}
PERSEN_KOSONG = -1


def jenis_draf(draf_id: int) -> InlineKeyboardMarkup:
    i = str(draf_id)
    return InlineKeyboardMarkup(
        [
            [_t("Kegiatan", "dj", "k", i), _t("Deadline", "dj", "d", i)],
            [_t("Cerita hari ini", "dj", "c", i)],
            [_t("Batal", "db", i)],
        ]
    )


def url_draf(web_url: str, draf_id: int) -> str:
    """Halaman Rencana dengan dialog kegiatan/deadline yang terisi dari draf."""
    return f"{web_url}/rencana?draf={draf_id}"


def pratinjau(draf_id: int, bisa_disimpan: bool, web_url: str) -> InlineKeyboardMarkup:
    i = str(draf_id)
    simpan = [_t("Simpan", "ds", i)] if bisa_disimpan else []
    web = _tombol_web("Ubah di web", url_draf(web_url, draf_id))
    return InlineKeyboardMarkup([[*simpan, *web, _t("Batal", "db", i)]])


def konfirmasi_progres(deadline_id: int, menit: int, persen: int | None) -> InlineKeyboardMarkup:
    p = str(PERSEN_KOSONG if persen is None else persen)
    d = str(deadline_id)
    return InlineKeyboardMarkup([[_t("Benar", "pj", d, str(menit), p), _t("Bukan", "pn", d)]])
