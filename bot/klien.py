"""PrakiraClient: satu httpx.AsyncClient untuk seluruh umur bot, satu metode per endpoint API.

- Timeout 10 detik. GET diulang paling banyak 2 kali dengan jeda singkat; POST/PATCH tidak.
- Kesalahan jaringan dan 5xx -> PrakiraTidakTersedia.
- Respons ``{"ok": false, "kode", "pesan"}`` -> PrakiraGalat(kode, pesan).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import Any

import httpx

from bot.model import (
    DaftarDeadline,
    HasilTautan,
    Pengaturan,
    RingkasanHari,
    RingkasanMinggu,
    WaktuLuang,
)

log = logging.getLogger(__name__)

TIMEOUT_DETIK = 10.0
ULANG_GET = 2
JEDA_ULANG_DETIK = 0.5
HEADER_TOKEN = "X-Prakira-Bot-Token"
HEADER_CHAT = "X-Telegram-Chat-Id"
STATUS_SERVER_GALAT = 500


class PrakiraTidakTersedia(Exception):
    """Server Prakira tidak bisa dihubungi atau sedang galat."""


class PrakiraGalat(Exception):
    """Server menolak permintaan dengan kode galat yang dikenal bot."""

    def __init__(self, kode: str, pesan: str = "") -> None:
        super().__init__(f"{kode}: {pesan}")
        self.kode = kode
        self.pesan = pesan


class PrakiraClient:
    """Klien API Flask untuk bot."""

    def __init__(
        self,
        api_url: str,
        rahasia: str,
        http: httpx.AsyncClient | None = None,
        jeda_ulang: float = JEDA_ULANG_DETIK,
    ) -> None:
        self._http = http or httpx.AsyncClient(base_url=api_url, timeout=TIMEOUT_DETIK)
        self._rahasia = rahasia
        self._jeda_ulang = jeda_ulang

    async def tutup(self) -> None:
        await self._http.aclose()

    # ------------------------------------------------------------------ inti
    async def _minta(
        self,
        metode: str,
        path: str,
        chat_id: int | None = None,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> Any:
        kepala = {HEADER_TOKEN: self._rahasia}
        if chat_id is not None:
            kepala[HEADER_CHAT] = str(chat_id)
        percobaan = 1 + (ULANG_GET if metode == "GET" else 0)
        for ke in range(1, percobaan + 1):
            try:
                respons = await self._http.request(
                    metode, path, params=params, json=json, headers=kepala
                )
            except httpx.HTTPError as e:
                log.warning(
                    "Permintaan %s %s gagal (percobaan %d): %s", metode, path, ke, type(e).__name__
                )
                if ke < percobaan:
                    await asyncio.sleep(self._jeda_ulang)
                    continue
                raise PrakiraTidakTersedia from e
            return self._baca(respons, metode, path)
        raise PrakiraTidakTersedia  # tidak tercapai; menjaga pemeriksa tipe

    @staticmethod
    def _baca(respons: httpx.Response, metode: str, path: str) -> Any:
        if respons.status_code >= STATUS_SERVER_GALAT:
            log.warning("Server galat %d untuk %s %s", respons.status_code, metode, path)
            raise PrakiraTidakTersedia
        try:
            isi = respons.json()
        except ValueError:
            log.warning("Respons bukan JSON untuk %s %s", metode, path)
            raise PrakiraTidakTersedia from None
        if not isi.get("ok"):
            raise PrakiraGalat(isi.get("kode", "tidak_dikenal"), isi.get("pesan", ""))
        return isi.get("data", {})

    # ------------------------------------------------------------------ akun
    async def tautkan(self, chat_id: int, kode: str) -> HasilTautan:
        data = await self._minta(
            "POST", "/api/bot/tautkan", json={"chat_id": chat_id, "kode": kode}
        )
        return HasilTautan.dari_json(data)

    async def putuskan(self, chat_id: int) -> None:
        await self._minta("POST", "/api/bot/putuskan", chat_id)

    # ------------------------------------------------------------------ lihat
    async def ringkasan_hari(self, chat_id: int, tanggal: date) -> RingkasanHari:
        data = await self._minta(
            "GET", "/api/bot/hari", chat_id, params={"tanggal": tanggal.isoformat()}
        )
        return RingkasanHari.dari_json(data)

    async def ringkasan_minggu(self, chat_id: int, mulai: date) -> RingkasanMinggu:
        data = await self._minta(
            "GET", "/api/bot/minggu", chat_id, params={"mulai": mulai.isoformat()}
        )
        return RingkasanMinggu.dari_json(data)

    async def deadline(self, chat_id: int, batas: int = 5) -> DaftarDeadline:
        data = await self._minta("GET", "/api/bot/deadline", chat_id, params={"batas": batas})
        return DaftarDeadline.dari_json(data)

    async def luang(self, chat_id: int, tanggal: date, jumlah_hari: int = 1) -> WaktuLuang:
        data = await self._minta(
            "GET",
            "/api/bot/luang",
            chat_id,
            params={"tanggal": tanggal.isoformat(), "hari": jumlah_hari},
        )
        return WaktuLuang.dari_json(data)

    # ------------------------------------------------------------------ pengaturan
    async def pengaturan(self, chat_id: int) -> Pengaturan:
        return Pengaturan.dari_json(await self._minta("GET", "/api/bot/pengaturan", chat_id))

    async def ubah_pengaturan(self, chat_id: int, **ubahan: Any) -> Pengaturan:
        return Pengaturan.dari_json(
            await self._minta("PATCH", "/api/bot/pengaturan", chat_id, json=ubahan)
        )
