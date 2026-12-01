"""Endpoint khusus bot Telegram (/api/bot/*).

Semua endpoint memakai autentikasi bot (routes/otentikasi_bot.py) dan bentuk respons
``{"ok": true, "data": ...}`` atau ``{"ok": false, "kode": ..., "pesan": ...}``.
Logika ada di services/; route hanya membaca permintaan dan memanggil satu fungsi layanan.
"""

from __future__ import annotations

from datetime import date, datetime

from flask import Blueprint, g, request

from routes.otentikasi_bot import galat, ok, wajib_bot, wajib_rahasia
from services import bot as layanan_bot
from services import penjadwal, rencana, waktu

bot_api_bp = Blueprint("bot_api", __name__, url_prefix="/api/bot")

BATAS_DEADLINE = (1, 20)
JUMLAH_HARI_LUANG = (1, 7)


def _tanggal(nama: str) -> date:
    """Tanggal dari query string (YYYY-MM-DD); default hari ini. Raise ValueError."""
    teks = request.args.get(nama)
    return datetime.strptime(teks, "%Y-%m-%d").date() if teks else waktu.hari_ini()


def _angka(nama: str, bawah: int, atas: int, default: int) -> int:
    nilai = request.args.get(nama, default=default, type=int)
    if nilai is None or not bawah <= nilai <= atas:
        raise ValueError(f"{nama} harus {bawah} sampai {atas}.")
    return nilai


@bot_api_bp.post("/tautkan")
@wajib_rahasia
def tautkan():
    """{chat_id, kode} -> menautkan chat ke akun pemilik kode."""
    data = request.get_json(silent=True) or {}
    chat_id = data.get("chat_id")
    if type(chat_id) is not int:
        return galat("validasi", "chat_id harus berupa angka.")
    try:
        hasil = layanan_bot.tautkan(chat_id, str(data.get("kode") or ""))
    except layanan_bot.TautanGagal as e:
        status = 429 if e.kode == "terlalu_banyak_percobaan" else 400
        return galat(e.kode, e.pesan, status)
    return ok(
        {"chat_lama": hasil.chat_lama, "jam_pagi": hasil.jam_pagi, "jam_malam": hasil.jam_malam}
    )


@bot_api_bp.post("/putuskan")
@wajib_bot
def putuskan():
    layanan_bot.putuskan(g.profil)
    return ok()


@bot_api_bp.get("/hari")
@wajib_bot
def hari():
    """Ringkasan satu hari siap tampil (?tanggal=YYYY-MM-DD, default hari ini)."""
    try:
        tanggal = _tanggal("tanggal")
    except ValueError:
        return galat("validasi", "Tanggal harus berformat YYYY-MM-DD.")
    return ok(rencana.ringkasan_hari_bot(tanggal, g.user_id))


@bot_api_bp.get("/minggu")
@wajib_bot
def minggu():
    """Tujuh hari Senin-Minggu dari minggu yang memuat ?mulai= (default minggu ini)."""
    try:
        mulai = _tanggal("mulai")
    except ValueError:
        return galat("validasi", "Tanggal harus berformat YYYY-MM-DD.")
    return ok(rencana.ringkasan_minggu_bot(mulai, g.user_id))


@bot_api_bp.get("/deadline")
@wajib_bot
def deadline():
    """Deadline aktif terdekat (?batas=5)."""
    try:
        batas = _angka("batas", *BATAS_DEADLINE, default=5)
    except ValueError as e:
        return galat("validasi", str(e))
    return ok(rencana.deadline_bot(batas, g.user_id))


@bot_api_bp.get("/luang")
@wajib_bot
def luang():
    """Waktu kosong (?tanggal=YYYY-MM-DD&hari=1..7)."""
    try:
        tanggal = _tanggal("tanggal")
        jumlah = _angka("hari", *JUMLAH_HARI_LUANG, default=1)
    except ValueError as e:
        return galat(
            "validasi", str(e) if "hari" in str(e) else "Tanggal harus berformat YYYY-MM-DD."
        )
    return ok(penjadwal.slot_luang(tanggal, jumlah, g.user_id))


@bot_api_bp.get("/pengaturan")
@wajib_bot
def baca_pengaturan():
    return ok(layanan_bot.pengaturan(g.profil))


@bot_api_bp.patch("/pengaturan")
@wajib_bot
def ubah_pengaturan():
    try:
        return ok(layanan_bot.ubah_pengaturan(g.profil, request.get_json(silent=True) or {}))
    except ValueError as e:
        return galat("validasi", str(e))
