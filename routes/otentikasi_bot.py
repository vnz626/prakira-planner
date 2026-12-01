"""Autentikasi permintaan dari bot Telegram ke API Flask.

Bot mengirim dua header:
- ``X-Prakira-Bot-Token``: rahasia bersama (``BOT_API_SECRET`` di .env), dibandingkan dengan
  ``hmac.compare_digest``.
- ``X-Telegram-Chat-Id``: chat yang meminta; harus sama dengan ``profil.telegram_chat_id``.

Semua respons galat memakai bentuk ``{"ok": false, "kode": ..., "pesan": ...}``.
"""

from __future__ import annotations

import hmac
from collections.abc import Callable
from functools import wraps
from typing import Any

from flask import current_app, g, jsonify, request

from models import Profil

HEADER_TOKEN = "X-Prakira-Bot-Token"
HEADER_CHAT = "X-Telegram-Chat-Id"


def ok(data: Any = None, status: int = 200):
    """Respons sukses standar."""
    return jsonify({"ok": True, "data": data if data is not None else {}}), status


def galat(kode: str, pesan: str, status: int = 400):
    """Respons galat standar; ``kode`` dipakai bot untuk memilih kalimat."""
    return jsonify({"ok": False, "kode": kode, "pesan": pesan}), status


def rahasia_cocok() -> bool:
    """True kalau header token sama dengan BOT_API_SECRET (dan rahasianya sudah diisi)."""
    rahasia = current_app.config.get("BOT_API_SECRET") or ""
    dikirim = request.headers.get(HEADER_TOKEN, "")
    return bool(rahasia) and hmac.compare_digest(dikirim.encode(), rahasia.encode())


def chat_id_header() -> int | None:
    """Chat id dari header, atau None kalau tidak ada atau bukan angka."""
    teks = request.headers.get(HEADER_CHAT, "").strip()
    return int(teks) if teks.lstrip("-").isdigit() else None


def wajib_rahasia(fungsi: Callable) -> Callable:
    """Hanya butuh rahasia bersama (dipakai untuk menautkan akun)."""

    @wraps(fungsi)
    def pembungkus(*args: Any, **kwargs: Any):
        if not rahasia_cocok():
            return galat("tidak_sah", "Permintaan bot tidak sah.", 401)
        return fungsi(*args, **kwargs)

    return pembungkus


def wajib_bot(fungsi: Callable) -> Callable:
    """Rahasia bersama + chat yang sudah tertaut. Menyimpan ``g.user_id`` untuk fungsi tujuan."""

    @wraps(fungsi)
    def pembungkus(*args: Any, **kwargs: Any):
        if not rahasia_cocok():
            return galat("tidak_sah", "Permintaan bot tidak sah.", 401)
        chat_id = chat_id_header()
        profil = (
            Profil.query.filter_by(telegram_chat_id=chat_id).first()
            if chat_id is not None
            else None
        )
        if profil is None:
            return galat("belum_tertaut", "Akun belum tertaut.", 403)
        g.user_id = profil.id
        g.profil = profil
        return fungsi(*args, **kwargs)

    return pembungkus
