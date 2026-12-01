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
    DaftarSesi,
    HasilAksi,
    HasilCatatSemua,
    HasilTautan,
    Notifikasi,
    Pengaturan,
    RingkasanHari,
    RingkasanMinggu,
    Sesi,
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

    # ------------------------------------------------------------------ catat sesi
    async def sesi_belum_dicatat(self, chat_id: int) -> DaftarSesi:
        return DaftarSesi.dari_json(
            await self._minta("GET", "/api/bot/sesi-belum-dicatat", chat_id)
        )

    async def catat_semua(self, chat_id: int, tanggal: date) -> HasilCatatSemua:
        data = await self._minta(
            "POST", "/api/bot/catat-semua", chat_id, json={"tanggal": tanggal.isoformat()}
        )
        return HasilCatatSemua.dari_json(data)

    async def catat_sesi(
        self, chat_id: int, sesi_id: int, menit: int, persen: int | None = None
    ) -> HasilAksi:
        """Endpoint web PATCH /api/sesi/<id> (persen None = progres otomatis)."""
        isi = {"catat": {"menit": menit, "persen": persen}}
        return HasilAksi.dari_json(
            await self._minta("PATCH", f"/api/sesi/{sesi_id}", chat_id, json=isi)
        )

    async def tidak_sempat(self, chat_id: int, sesi_id: int) -> HasilAksi:
        isi = {"tidak_sempat": True}
        return HasilAksi.dari_json(
            await self._minta("PATCH", f"/api/sesi/{sesi_id}", chat_id, json=isi)
        )

    async def pindah_sesi(self, chat_id: int, sesi_id: int, tanggal: date, jam: str) -> HasilAksi:
        isi = {"tanggal": tanggal.isoformat(), "jam_mulai": jam}
        return HasilAksi.dari_json(
            await self._minta("PATCH", f"/api/sesi/{sesi_id}", chat_id, json=isi)
        )

    async def pindah_hari(self, chat_id: int, sesi_id: int) -> Sesi | None:
        data = await self._minta("POST", f"/api/bot/sesi/{sesi_id}/pindah-hari", chat_id)
        return Sesi.dari_json(data["pengganti"]) if data.get("pengganti") else None

    # ------------------------------------------------------------------ check-in dan peringatan
    async def checkin(self, chat_id: int, **isi: Any) -> HasilAksi:
        """Endpoint web POST /api/checkin: tidur, stres, dan/atau cerita."""
        return HasilAksi.dari_json(await self._minta("POST", "/api/checkin", chat_id, json=isi))

    async def tambah_kapasitas(self, chat_id: int, tanggal: date, menit: int) -> HasilAksi:
        isi = {"tanggal": tanggal.isoformat(), "tambah_menit": menit}
        return HasilAksi.dari_json(
            await self._minta("POST", "/api/rencana/kapasitas", chat_id, json=isi)
        )

    async def buka_libur(self, chat_id: int, tanggal: date) -> HasilAksi:
        isi = {"tanggal": tanggal.isoformat(), "buka_libur": True}
        return HasilAksi.dari_json(
            await self._minta("POST", "/api/rencana/kapasitas", chat_id, json=isi)
        )

    async def prioritaskan(self, chat_id: int, deadline_id: int) -> HasilAksi:
        path = f"/api/deadline/{deadline_id}/prioritas"
        return HasilAksi.dari_json(
            await self._minta("POST", path, chat_id, json={"prioritas": True})
        )

    # ------------------------------------------------------------------ notifikasi
    async def notifikasi(self) -> tuple[Notifikasi, ...]:
        data = await self._minta("GET", "/api/bot/notifikasi")
        return tuple(Notifikasi.dari_json(x) for x in data["notifikasi"])

    async def notifikasi_terkirim(self, chat_id: int, kunci: str) -> None:
        await self._minta(
            "POST", "/api/bot/notifikasi/terkirim", json={"chat_id": chat_id, "kunci": kunci}
        )
