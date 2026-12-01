"""Draf teks bebas dari bot: menunggu konfirmasi pengguna sebelum disimpan.

Alur: teks masuk -> draf dibuat (belum ada jenis) -> pengguna memilih jenis -> server membaca
teks dengan ekstraksi yang sama seperti web -> pratinjau -> pengguna menekan Simpan.
Tidak ada yang tersimpan sebagai kegiatan/deadline tanpa langkah terakhir itu. Draf berlaku
15 menit; bot hanya membawa id draf di tombol, teksnya tetap di server.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from models import DrafBot, db
from services import ekstraksi, estimasi, rencana
from services import kegiatan as layanan_kegiatan

BERLAKU = timedelta(minutes=15)
BATAS_TEKS = ekstraksi.BATAS_TEKS_KETIK
JENIS = ("kegiatan", "deadline", "cerita")
STATUS_MENUNGGU, STATUS_TERSIMPAN, STATUS_BATAL = "menunggu", "tersimpan", "batal"

# Nama isian yang perlu dicek pengguna, untuk ditampilkan di pratinjau
NAMA_ISIAN = {
    "judul": "judul",
    "kategori": "kategori",
    "tanggal": "tanggal",
    "hari": "hari",
    "jam_mulai": "jam mulai",
    "jam_selesai": "jam selesai",
    "jam": "jam tenggat",
}
ALASAN_DI_WEB = "Pilih pertemuannya di web."


class DrafError(ValueError):
    """Galat draf dengan kode untuk bot: sudah_berubah, draf_kedaluwarsa, sudah_disimpan,
    tidak_terbaca, validasi."""

    def __init__(self, pesan: str, kode: str = "validasi") -> None:
        super().__init__(pesan)
        self.kode = kode


def buat(user_id: int, teks: str, sekarang: datetime) -> DrafBot:
    """Draf baru tanpa jenis. Draf lama yang sudah kedaluwarsa dibersihkan sekalian."""
    teks = " ".join(str(teks or "").split())
    if not teks:
        raise DrafError("Tulis kegiatan atau deadline-nya dulu.")
    if len(teks) > BATAS_TEKS:
        raise DrafError(f"Teks terlalu panjang (maksimal {BATAS_TEKS} karakter).")
    DrafBot.query.filter(DrafBot.user_id == user_id, DrafBot.kedaluwarsa < sekarang).delete()
    draf = DrafBot(user_id=user_id, teks=teks, dibuat=sekarang, kedaluwarsa=sekarang + BERLAKU)
    db.session.add(draf)
    db.session.commit()
    return draf


def ambil(user_id: int, id: int, sekarang: datetime) -> DrafBot:
    """Draf yang masih menunggu. Raise DrafError kalau hilang, kedaluwarsa, atau sudah diproses."""
    draf = DrafBot.query.filter_by(id=id, user_id=user_id).first()
    if draf is None:
        raise DrafError("Draf tidak ditemukan.", "draf_kedaluwarsa")
    if draf.status != STATUS_MENUNGGU:
        raise DrafError("Draf ini sudah diproses.", "sudah_disimpan")
    if draf.kedaluwarsa < sekarang:
        raise DrafError("Draf ini sudah kedaluwarsa.", "draf_kedaluwarsa")
    return draf


def baca(draf: DrafBot, jenis: str, hari_ini: date) -> None:
    """Tetapkan jenis dan baca teksnya (kegiatan/deadline lewat LLM; cerita tidak perlu dibaca)."""
    if jenis not in JENIS:
        raise DrafError("Jenis draf tidak dikenal.")
    if jenis == "kegiatan":
        data = ekstraksi.ekstrak_kegiatan(draf.teks, hari_ini)
    elif jenis == "deadline":
        data = ekstraksi.ekstrak_deadline(draf.teks, hari_ini, draf.user_id)
    else:
        data = {}
    if data is None:
        raise DrafError("Belum bisa membaca teksnya.", "tidak_terbaca")
    draf.jenis, draf.data = jenis, data
    db.session.commit()


def tandai(draf: DrafBot, status: str) -> None:
    draf.status = status
    db.session.commit()


# ---------------------------------------------------------------------------
# Isian untuk disimpan dan pratinjau untuk bot
# ---------------------------------------------------------------------------


def isian_kegiatan(draf: DrafBot, hari_ini: date) -> dict:
    """Isian form kegiatan dari draf; mingguan berlaku sampai akhir semester (seperti web)."""
    isian = {k: v for k, v in draf.data.items() if k != "perlu_dicek"}
    if isian.get("berulang") == "mingguan":
        isian["berlaku_sampai"] = layanan_kegiatan.akhir_semester(hari_ini).isoformat()
    return isian


def isian_deadline(draf: DrafBot) -> dict:
    """Isian form deadline dari draf (bentuk sama dengan form di halaman Rencana)."""
    d = draf.data
    return {
        "judul": d.get("judul") or "",
        "jenis": d.get("jenis"),
        "bobot": str(d.get("bobot")),
        "kategori": d.get("kategori"),
        "tempat": d.get("tempat"),
        "tanggal": d.get("tanggal") or "",
        "jam": d.get("jam") or "",
        "estimasi_jam": str(d.get("estimasi_jam")),
    }


def _perlu_dicek(data: dict) -> list[str]:
    return [NAMA_ISIAN[k] for k in data.get("perlu_dicek", []) if k in NAMA_ISIAN]


def _jam(teks: str | None) -> str:
    return teks.replace(":", ".") if teks else "?"


def pratinjau_kegiatan(draf: DrafBot, bentrok: list[str], galat: str | None) -> dict:
    d = draf.data
    jam = f"{_jam(d.get('jam_mulai'))}–{_jam(d.get('jam_selesai'))}"
    if d.get("berulang") == "mingguan" and d.get("hari") is not None:
        kapan = f"Tiap {layanan_kegiatan.NAMA_HARI[d['hari']]}"
    elif d.get("tanggal"):
        kapan = rencana.tgl_pendek(date.fromisoformat(d["tanggal"]))
    else:
        kapan = "Tanggal belum terbaca"
    kategori = layanan_kegiatan.KATEGORI.get(d.get("kategori") or "", {}).get("nama")
    return {
        "id": draf.id,
        "jenis": "kegiatan",
        "judul": d.get("judul") or "Tanpa judul",
        "keterangan": kategori or "Kategori belum terbaca",
        "waktu": f"{kapan} · {jam}",
        "tempat": d.get("tempat"),
        "tingkat": d.get("tingkat") or "normal",
        "perlu_dicek": _perlu_dicek(d),
        "bentrok": bentrok,
        "bisa_disimpan": galat is None,
        "alasan": galat,
    }


def pratinjau_deadline(draf: DrafBot, galat: str | None) -> dict:
    d = draf.data
    kapan = rencana.tgl_pendek(date.fromisoformat(d["tanggal"])) if d.get("tanggal") else None
    jenis = estimasi.JENIS.get(d.get("jenis") or "", "Tugas")
    kategori = layanan_kegiatan.KATEGORI.get(d.get("kategori") or "", {}).get("nama", "Akademik")
    di_web = d.get("tempat") in ("kelas", "kegiatan")
    return {
        "id": draf.id,
        "jenis": "deadline",
        "judul": d.get("judul") or "Tanpa judul",
        "keterangan": f"{jenis} · {kategori}",
        "waktu": (kapan if di_web else f"{kapan} · {_jam(d.get('jam'))}")
        if kapan
        else "Tanggal belum terbaca",
        "estimasi": estimasi.angka(d.get("estimasi_jam") or 0),
        "perlu_dicek": _perlu_dicek(d),
        "bisa_disimpan": galat is None and not di_web,
        "alasan": ALASAN_DI_WEB if di_web else galat,
    }


def isian_web(user_id: int, id: int, sekarang: datetime) -> dict | None:
    """Isian dialog di halaman Rencana untuk tombol "Ubah di web"; None kalau draf tidak berlaku."""
    try:
        draf = ambil(user_id, id, sekarang)
    except DrafError:
        return None
    if draf.jenis == "kegiatan":
        return {"nama": "kegiatan", "isi": isian_kegiatan(draf, sekarang.date())}
    if draf.jenis == "deadline":
        return {"nama": "deadline", "isi": isian_deadline(draf)}
    return None
