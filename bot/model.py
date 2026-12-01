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


# ---------------------------------------------------------------------------
# Tahap 2: catat sesi, check-in, notifikasi
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Sesi:
    """Satu sesi persiapan yang belum dicatat (atau pengganti setelah dipindah)."""

    id: int
    deadline_id: int
    judul: str
    tanggal: date
    jam_mulai: str
    jam_selesai: str
    menit: int
    progres: int

    @classmethod
    def dari_json(cls, d: dict[str, Any]) -> Sesi:
        return cls(
            id=d["id"],
            deadline_id=d["deadline_id"],
            judul=d["judul"],
            tanggal=date.fromisoformat(d["tanggal"]),
            jam_mulai=d["jam_mulai"],
            jam_selesai=d["jam_selesai"],
            menit=int(d["menit"]),
            progres=int(d["progres"]),
        )


@dataclass(frozen=True, slots=True)
class Dicatat:
    judul: str
    menit: int
    progres: int | None


@dataclass(frozen=True, slots=True)
class DaftarSesi:
    sesi: tuple[Sesi, ...]
    dicatat: tuple[Dicatat, ...]

    @classmethod
    def dari_json(cls, d: dict[str, Any]) -> DaftarSesi:
        return cls(
            sesi=tuple(Sesi.dari_json(x) for x in d["sesi"]),
            dicatat=tuple(Dicatat(x["judul"], int(x["menit"]), x["progres"]) for x in d["dicatat"]),
        )


@dataclass(frozen=True, slots=True)
class HasilCatatSemua:
    dicatat: tuple[Dicatat, ...]
    pesan: str

    @classmethod
    def dari_json(cls, d: dict[str, Any]) -> HasilCatatSemua:
        return cls(
            dicatat=tuple(Dicatat(x["judul"], int(x["menit"]), x["progres"]) for x in d["dicatat"]),
            pesan=d.get("pesan", ""),
        )


@dataclass(frozen=True, slots=True)
class Konfirmasi:
    """Progres yang terbaca dari cerita tapi deadline-nya belum pasti: ditanyakan dulu."""

    deadline_id: int
    judul: str
    sebutan: str
    menit: int
    persen: int | None

    @classmethod
    def dari_json(cls, d: dict[str, Any]) -> Konfirmasi:
        # Bentuk web: {"sebutan", "menit", "persen", "kandidat": [{deadline_id, judul}]}
        k = d["kandidat"][0] if d.get("kandidat") else d
        return cls(k["deadline_id"], k["judul"], d.get("sebutan") or k["judul"],
                   d.get("menit") or 0, d.get("persen"))  # fmt: skip


@dataclass(frozen=True, slots=True)
class HasilAksi:
    """Hasil endpoint web yang dipakai ulang (catat, pindah, kapasitas, prioritas, check-in)."""

    pesan: str
    konfirmasi: tuple[Konfirmasi, ...] = ()

    @classmethod
    def dari_json(cls, d: dict[str, Any]) -> HasilAksi:
        konfirmasi = tuple(
            Konfirmasi.dari_json(k)
            for k in d.get("konfirmasi") or ()
            if k.get("kandidat") or k.get("deadline_id")
        )
        return cls(pesan=d.get("pesan") or d.get("balasan") or "", konfirmasi=konfirmasi)


@dataclass(frozen=True, slots=True)
class Pratinjau:
    """Pratinjau draf kegiatan/deadline yang menunggu konfirmasi (teks siap tampil dari server)."""

    id: int
    jenis: str
    judul: str
    keterangan: str
    waktu: str
    tempat: str | None
    tingkat: str | None
    estimasi: str | None
    perlu_dicek: tuple[str, ...]
    bentrok: tuple[str, ...]
    bisa_disimpan: bool
    alasan: str | None

    @classmethod
    def dari_json(cls, d: dict[str, Any]) -> Pratinjau:
        return cls(
            id=d["id"],
            jenis=d["jenis"],
            judul=d["judul"],
            keterangan=d["keterangan"],
            waktu=d["waktu"],
            tempat=d.get("tempat"),
            tingkat=d.get("tingkat"),
            estimasi=d.get("estimasi"),
            perlu_dicek=tuple(d.get("perlu_dicek") or ()),
            bentrok=tuple(d.get("bentrok") or ()),
            bisa_disimpan=bool(d.get("bisa_disimpan")),
            alasan=d.get("alasan"),
        )


@dataclass(frozen=True, slots=True)
class Besok:
    level_nama: str
    persen: int
    alasan: str


@dataclass(frozen=True, slots=True)
class Peringatan:
    """Deadline kurang waktu beserta aksi yang tersedia."""

    deadline_id: int
    judul: str
    kurang_teks: str
    tambah_tanggal: date | None
    tambah_menit: int | None
    tambah_label: str | None
    libur_tanggal: date | None
    libur_label: str | None
    prioritas_label: str | None

    @classmethod
    def dari_json(cls, d: dict[str, Any]) -> Peringatan:
        tambah, libur = d.get("tambah") or {}, d.get("libur") or {}
        return cls(
            deadline_id=d["deadline_id"],
            judul=d["judul"],
            kurang_teks=d["kurang_teks"],
            tambah_tanggal=date.fromisoformat(tambah["tanggal"]) if tambah else None,
            tambah_menit=tambah.get("menit"),
            tambah_label=tambah.get("label"),
            libur_tanggal=date.fromisoformat(libur["tanggal"]) if libur else None,
            libur_label=libur.get("label"),
            prioritas_label=d.get("prioritas"),
        )


@dataclass(frozen=True, slots=True)
class PerluCheckin:
    tidur: bool
    stres: bool


@dataclass(frozen=True, slots=True)
class NotifPagi:
    nama: str
    hari: RingkasanHari
    perhatian: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class NotifMalam:
    tanggal: date
    sesi: tuple[Sesi, ...]
    checkin: PerluCheckin | None
    besok: Besok | None
    peringatan: tuple[Peringatan, ...]


@dataclass(frozen=True, slots=True)
class NotifMingguan:
    judul: str
    terberat: tuple[tuple[str, str], ...]  # (hari, level)
    jumlah_deadline: int
    jumlah_kegiatan: int
    jam_persiapan: float
    kurang: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class NotifPengingat:
    sesi: Sesi


IsiNotifikasi = NotifPagi | NotifMalam | NotifMingguan | NotifPengingat


def _isi_notifikasi(jenis: str, d: dict[str, Any]) -> IsiNotifikasi:
    if jenis == "pagi":
        return NotifPagi(d["nama"], RingkasanHari.dari_json(d["hari"]), tuple(d["perhatian"]))
    if jenis == "malam":
        c, b = d.get("checkin"), d.get("besok")
        return NotifMalam(
            tanggal=date.fromisoformat(d["tanggal"]),
            sesi=tuple(Sesi.dari_json(x) for x in d["sesi"]),
            checkin=PerluCheckin(bool(c["tidur"]), bool(c["stres"])) if c else None,
            besok=Besok(b["level_nama"], int(b["persen"]), b["alasan"]) if b else None,
            peringatan=tuple(Peringatan.dari_json(x) for x in d["peringatan"]),
        )
    if jenis == "mingguan":
        return NotifMingguan(
            judul=d["judul"],
            terberat=tuple((x["hari"], x["level_nama"]) for x in d["terberat"]),
            jumlah_deadline=int(d["jumlah_deadline"]),
            jumlah_kegiatan=int(d["jumlah_kegiatan"]),
            jam_persiapan=float(d["jam_persiapan"]),
            kurang=tuple(d["kurang"]),
        )
    if jenis == "pengingat":
        return NotifPengingat(Sesi.dari_json(d["sesi"]))
    raise ValueError(f"jenis notifikasi tidak dikenal: {jenis}")


@dataclass(frozen=True, slots=True)
class Notifikasi:
    chat_id: int
    kunci: str
    jenis: str
    isi: IsiNotifikasi

    @classmethod
    def dari_json(cls, d: dict[str, Any]) -> Notifikasi:
        return cls(d["chat_id"], d["kunci"], d["jenis"], _isi_notifikasi(d["jenis"], d["data"]))
