"""Layanan server untuk bot Telegram: menautkan akun dan pengaturan notifikasi.

Kode tautan 6 digit dibuat di Profil, berlaku 10 menit, dan hanya bisa dipakai sekali.
Satu chat yang salah memasukkan kode 5 kali dalam 10 menit ditolak selama 10 menit.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any

from models import PercobaanTautan, Profil, db
from services import waktu

MASA_BERLAKU_KODE = timedelta(minutes=10)
BATAS_PERCOBAAN = 5
JENDELA_PERCOBAAN = timedelta(minutes=10)
PANJANG_KODE = 6
MENIT_PENGINGAT = (5, 60)  # rentang yang diizinkan


class TautanGagal(Exception):
    """Penautan ditolak; `kode` dipakai bot untuk memilih kalimat."""

    def __init__(self, kode: str, pesan: str) -> None:
        super().__init__(pesan)
        self.kode = kode
        self.pesan = pesan


@dataclass(frozen=True, slots=True)
class HasilTautan:
    chat_lama: int | None
    jam_pagi: str
    jam_malam: str


def buat_kode_tautan(profil: Profil, sekarang: datetime | None = None) -> str:
    """Membuat kode 6 digit baru (menggantikan kode lama) yang berlaku 10 menit."""
    sekarang = sekarang or waktu.sekarang()
    profil.kode_tautan = f"{secrets.randbelow(10**PANJANG_KODE):0{PANJANG_KODE}d}"
    profil.kode_tautan_kedaluwarsa = sekarang + MASA_BERLAKU_KODE
    db.session.commit()
    return profil.kode_tautan


def _percobaan(chat_id: int, sekarang: datetime) -> PercobaanTautan:
    baris = db.session.get(PercobaanTautan, chat_id)
    if baris is None:
        baris = PercobaanTautan(chat_id=chat_id, jumlah=0, sejak=sekarang)
        db.session.add(baris)
    elif sekarang - baris.sejak >= JENDELA_PERCOBAAN:
        baris.jumlah, baris.sejak = 0, sekarang
    return baris


def tautkan(chat_id: int, kode: str, sekarang: datetime | None = None) -> HasilTautan:
    """Menautkan chat ke akun pemilik kode. Raise TautanGagal kalau kode salah/kedaluwarsa
    atau chat ini sudah terlalu sering salah."""
    sekarang = sekarang or waktu.sekarang()
    percobaan = _percobaan(chat_id, sekarang)
    if percobaan.jumlah >= BATAS_PERCOBAAN:
        db.session.commit()
        raise TautanGagal(
            "terlalu_banyak_percobaan", "Terlalu banyak percobaan. Coba lagi 10 menit lagi."
        )

    kode = (kode or "").strip()
    profil = Profil.query.filter_by(kode_tautan=kode).first() if kode.isdigit() else None
    if (
        profil is None
        or profil.kode_tautan_kedaluwarsa is None
        or profil.kode_tautan_kedaluwarsa < sekarang
    ):
        percobaan.jumlah += 1
        db.session.commit()
        raise TautanGagal("kode_salah", "Kode tidak cocok atau sudah kedaluwarsa.")

    chat_lama = profil.telegram_chat_id if profil.telegram_chat_id not in (None, chat_id) else None
    # Satu chat hanya untuk satu akun: lepaskan dari akun lain kalau ada
    for lain in Profil.query.filter(Profil.telegram_chat_id == chat_id, Profil.id != profil.id):
        lain.telegram_chat_id = None
    profil.telegram_chat_id = chat_id
    profil.kode_tautan = profil.kode_tautan_kedaluwarsa = None
    db.session.delete(percobaan)
    db.session.commit()
    return HasilTautan(
        chat_lama=chat_lama, jam_pagi=_jam(profil.jam_prakiraan), jam_malam=_jam(profil.jam_checkin)
    )


def putuskan(profil: Profil) -> None:
    """Memutus tautan Telegram akun ini."""
    profil.telegram_chat_id = None
    db.session.commit()


# ---------------------------------------------------------------------------
# Pengaturan notifikasi
# ---------------------------------------------------------------------------


def _jam(t: time) -> str:
    return t.strftime("%H:%M")


def pengaturan(profil: Profil) -> dict[str, Any]:
    """Pengaturan notifikasi bot. jam_pagi/jam_malam disimpan di kolom jam_prakiraan/jam_checkin."""
    return {
        "notif_pagi": profil.notif_pagi,
        "jam_pagi": _jam(profil.jam_prakiraan),
        "notif_malam": profil.notif_malam,
        "jam_malam": _jam(profil.jam_checkin),
        "notif_mingguan": profil.notif_mingguan,
        "notif_pengingat": profil.notif_pengingat,
        "menit_pengingat": profil.menit_pengingat,
        "jam_tenang_mulai": _jam(profil.jam_tenang_mulai),
        "jam_tenang_selesai": _jam(profil.jam_tenang_selesai),
    }


KOLOM_JAM = {
    "jam_pagi": "jam_prakiraan",
    "jam_malam": "jam_checkin",
    "jam_tenang_mulai": "jam_tenang_mulai",
    "jam_tenang_selesai": "jam_tenang_selesai",
}
KOLOM_SAKLAR = ("notif_pagi", "notif_malam", "notif_mingguan", "notif_pengingat")


def baca_jam(teks: Any, nama: str) -> time:
    try:
        return datetime.strptime(str(teks).strip(), "%H:%M").time()
    except ValueError:
        raise ValueError(f"{nama} harus berformat JJ:MM.") from None


def ubah_pengaturan(profil: Profil, data: dict[str, Any]) -> dict[str, Any]:
    """Menerapkan pengaturan yang dikirim saja. Raise ValueError kalau tidak valid."""
    perubahan: dict[str, Any] = {}
    for kunci, kolom in KOLOM_JAM.items():
        if kunci in data:
            perubahan[kolom] = baca_jam(data[kunci], kunci)
    for kunci in KOLOM_SAKLAR:
        if kunci in data:
            if not isinstance(data[kunci], bool):
                raise ValueError(f"{kunci} harus benar atau salah.")
            perubahan[kunci] = data[kunci]
    if "menit_pengingat" in data:
        menit = data["menit_pengingat"]
        if type(menit) is not int or not MENIT_PENGINGAT[0] <= menit <= MENIT_PENGINGAT[1]:
            raise ValueError("menit_pengingat harus 5 sampai 60.")
        perubahan["menit_pengingat"] = menit
    if not perubahan:
        raise ValueError("Tidak ada pengaturan yang diubah.")
    for kolom, nilai in perubahan.items():
        setattr(profil, kolom, nilai)
    db.session.commit()
    return pengaturan(profil)
