"""Waktu lokal aplikasi (WIB).

WIB tidak mengenal daylight saving, jadi offset tetap UTC+7 sudah tepat dan tidak
butuh database zona waktu (paket tzdata di Windows).
"""

from datetime import datetime, timedelta, timezone

WIB = timezone(timedelta(hours=7), "WIB")


def sekarang():
    """Tanggal dan jam sekarang di Jakarta, tanpa info zona (sama bentuknya dengan isi database)."""
    return datetime.now(WIB).replace(tzinfo=None)


def hari_ini():
    return sekarang().date()
