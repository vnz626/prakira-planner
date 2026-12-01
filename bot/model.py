"""Dataclass untuk data dari API Flask. Setiap kelas punya `dari_json` untuk membaca respons."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any


@dataclass(frozen=True, slots=True)
class Segmen:
    nama: str
    jam: float


@dataclass(frozen=True, slots=True)
class BarisIsi:
    """Satu baris isi hari: kuliah, kegiatan, sesi persiapan, atau tenggat."""

    jam: str
    teks: str
    jenis: str
    selesai: bool


@dataclass(frozen=True, slots=True)
class RingkasanHari:
    tanggal: date
    judul: str
    level: str
    level_nama: str
    persen: int
    jam_terisi: float
    jam_aktif: float
    segmen: tuple[Segmen, ...]
    isi: tuple[BarisIsi, ...]
    catatan: tuple[str, ...]
    kosong: bool

    @classmethod
    def dari_json(cls, d: dict[str, Any]) -> RingkasanHari:
        return cls(
            tanggal=date.fromisoformat(d["tanggal"]),
            judul=d["judul"],
            level=d["level"],
            level_nama=d["level_nama"],
            persen=int(d["persen"]),
            jam_terisi=float(d["jam_terisi"]),
            jam_aktif=float(d["jam_aktif"]),
            segmen=tuple(Segmen(s["nama"], float(s["jam"])) for s in d["segmen"]),
            isi=tuple(
                BarisIsi(x["jam"], x["teks"], x["jenis"], bool(x["selesai"])) for x in d["isi"]
            ),
            catatan=tuple(d["catatan"]),
            kosong=bool(d["kosong"]),
        )


@dataclass(frozen=True, slots=True)
class HariMinggu:
    tanggal: date
    nama: str
    level: str
    level_nama: str
    persen: int


@dataclass(frozen=True, slots=True)
class Terberat:
    hari: str
    level_nama: str
    persen: int
    alasan: str


@dataclass(frozen=True, slots=True)
class RingkasanMinggu:
    judul: str
    hari: tuple[HariMinggu, ...]
    terberat: Terberat | None

    @classmethod
    def dari_json(cls, d: dict[str, Any]) -> RingkasanMinggu:
        t = d.get("terberat")
        return cls(
            judul=d["judul"],
            hari=tuple(
                HariMinggu(
                    date.fromisoformat(h["tanggal"]),
                    h["nama"],
                    h["level"],
                    h["level_nama"],
                    int(h["persen"]),
                )
                for h in d["hari"]
            ),
            terberat=Terberat(t["hari"], t["level_nama"], int(t["persen"]), t["alasan"])
            if t
            else None,
        )


@dataclass(frozen=True, slots=True)
class DeadlineRingkas:
    id: int
    judul: str
    tenggat: str
    h: str
    progres: int
    status_kode: str
    status: str


@dataclass(frozen=True, slots=True)
class DaftarDeadline:
    deadline: tuple[DeadlineRingkas, ...]
    lainnya: int

    @classmethod
    def dari_json(cls, d: dict[str, Any]) -> DaftarDeadline:
        return cls(
            deadline=tuple(
                DeadlineRingkas(
                    x["id"],
                    x["judul"],
                    x["tenggat"],
                    x["h"],
                    int(x["progres"]),
                    x["status_kode"],
                    x["status"],
                )
                for x in d["deadline"]
            ),
            lainnya=int(d["lainnya"]),
        )


@dataclass(frozen=True, slots=True)
class SlotLuang:
    mulai: str
    selesai: str
    menit: int


@dataclass(frozen=True, slots=True)
class HariLuang:
    tanggal: date
    slot: tuple[SlotLuang, ...]


@dataclass(frozen=True, slots=True)
class WaktuLuang:
    jendela: str
    hari: tuple[HariLuang, ...]

    @classmethod
    def dari_json(cls, d: dict[str, Any]) -> WaktuLuang:
        return cls(
            jendela=d["jendela"],
            hari=tuple(
                HariLuang(
                    date.fromisoformat(h["tanggal"]),
                    tuple(SlotLuang(s["mulai"], s["selesai"], int(s["menit"])) for s in h["slot"]),
                )
                for h in d["hari"]
            ),
        )


@dataclass(frozen=True, slots=True)
class Pengaturan:
    notif_pagi: bool
    jam_pagi: str
    notif_malam: bool
    jam_malam: str
    notif_mingguan: bool
    notif_pengingat: bool
    menit_pengingat: int
    jam_tenang_mulai: str
    jam_tenang_selesai: str

    @classmethod
    def dari_json(cls, d: dict[str, Any]) -> Pengaturan:
        return cls(**{nama: d[nama] for nama in cls.__slots__})


@dataclass(frozen=True, slots=True)
class HasilTautan:
    chat_lama: int | None
    jam_pagi: str
    jam_malam: str

    @classmethod
    def dari_json(cls, d: dict[str, Any]) -> HasilTautan:
        return cls(chat_lama=d.get("chat_lama"), jam_pagi=d["jam_pagi"], jam_malam=d["jam_malam"])
