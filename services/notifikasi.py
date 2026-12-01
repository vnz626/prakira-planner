"""Notifikasi bot Telegram yang jatuh tempo: ringkasan pagi, rangkuman malam, ringkasan mingguan,
dan pengingat sebelum sesi. Waktunya dihitung di server (WIB); bot cukup mengirim.

Aturan (rancangan bagian 7.4):
- Pagi: sekarang >= jam pagi, paling lambat 2 jam sesudahnya; dilewati kalau hari kosong.
- Malam: sekarang >= max(jam malam, akhir sesi terakhir hari ini); dilewati kalau tidak ada
  yang relevan (sesi belum dicatat, check-in, besok, peringatan).
- Mingguan: Minggu, mulai 19.00.
- Pengingat: `menit_pengingat` sebelum sesi, sesi masih rencana dan belum mulai; maksimal
  satu per hari supaya hari biasa paling banyak tiga notifikasi.
- Jam tenang menahan semuanya, kecuali rangkuman malam yang jamnya sendiri ada di jam tenang.
- Satu kunci hanya terkirim sekali (tabel notifikasi_terkirim).
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy.exc import IntegrityError

from models import CatatanHarian, Deadline, NotifikasiTerkirim, Profil, SesiPersiapan, db
from services import beban, penjadwal, rencana, waktu
from services import jadwal as layanan_jadwal
from services import kegiatan as layanan_kegiatan

BATAS_TERLAMBAT_PAGI = timedelta(hours=2)
JAM_MINGGUAN = time(19, 0)
HARI_MINGGU = 6
LEVEL_BERAT = ("padat", "penuh")
MAKS_HARI_TERBERAT = 2


def dalam_jam_tenang(t: time, mulai: time, selesai: time) -> bool:
    """True kalau `t` ada di jam tenang [mulai, selesai), termasuk yang melewati tengah malam."""
    if mulai <= selesai:
        return mulai <= t < selesai
    return t >= mulai or t < selesai


def sudah_terkirim(user_id: int, kunci: str) -> bool:
    return NotifikasiTerkirim.query.filter_by(user_id=user_id, kunci=kunci).first() is not None


def tandai_terkirim(user_id: int, kunci: str) -> None:
    """Menandai kunci terkirim; kunci yang sudah ada diabaikan (aman dipanggil dua kali)."""
    if sudah_terkirim(user_id, kunci):
        return
    db.session.add(NotifikasiTerkirim(user_id=user_id, kunci=kunci, jenis=kunci.split(":", 1)[0]))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()


def sesi_ke_json(s: SesiPersiapan) -> dict[str, Any]:
    return {
        "id": s.id,
        "deadline_id": s.deadline_id,
        "judul": s.deadline.judul,
        "tanggal": s.tanggal.isoformat(),
        "jam_mulai": s.jam_mulai.strftime("%H.%M"),
        "jam_selesai": s.jam_selesai.strftime("%H.%M"),
        "menit": s.menit,
        "progres": s.deadline.progres,
    }


def peringatan_kurang(
    user_id: int, hari_ini: date, batas_paling_lambat: date | None = None
) -> list[dict]:
    """Deadline yang kurang waktu beserta aksi (tambah jam, pakai hari libur, prioritaskan).
    `batas_paling_lambat`: hanya deadline yang batas persiapannya sampai tanggal itu."""
    jadwal = layanan_jadwal.jadwal_semester(layanan_jadwal.semester_aktif(user_id), user_id)
    libur = rencana.libur_pengguna(user_id)
    daftar = rencana.deadline_aktif_urut(user_id)
    kartu = [rencana.kartu_deadline(d, hari_ini, libur) for d in daftar]
    batas = {d.id: penjadwal.batas_deadline(d)[0] for d in daftar}
    hasil = []
    for b in rencana.banner_kurang(daftar, kartu, jadwal, hari_ini, libur, user_id):
        if batas_paling_lambat and batas[b["id"]] > batas_paling_lambat:
            continue
        hasil.append(
            {
                "deadline_id": b["id"],
                "judul": b["judul"],
                "kurang_teks": b["kurang_teks"],
                "tambah": b["tambah_jam"],
                "libur": b["buka_libur"],
                "prioritas": b["prioritaskan"]["label"] if b["prioritaskan"] else None,
            }
        )
    return hasil


# ---------------------------------------------------------------------------
# Pembentuk tiap jenis notifikasi (None = tidak jatuh tempo atau tidak relevan)
# ---------------------------------------------------------------------------


def _pagi(p: Profil, sekarang: datetime) -> dict | None:
    hari_ini = sekarang.date()
    jadwal_kirim = datetime.combine(hari_ini, p.jam_prakiraan)
    kunci = f"pagi:{hari_ini.isoformat()}"
    if not jadwal_kirim <= sekarang <= jadwal_kirim + BATAS_TERLAMBAT_PAGI or sudah_terkirim(
        p.id, kunci
    ):
        return None
    hari = rencana.ringkasan_hari_bot(hari_ini, p.id)
    if hari["kosong"]:
        return None
    perhatian = [
        f"{x['judul']} masih kurang {x['kurang_teks']} jam sebelum tenggat."
        for x in peringatan_kurang(p.id, hari_ini, hari_ini + timedelta(days=1))
    ]
    return {
        "kunci": kunci,
        "jenis": "pagi",
        "data": {"nama": p.nama, "hari": hari, "perhatian": perhatian},
    }


def _besok(user_id: int, hari_ini: date) -> dict | None:
    h = beban.prakiraan_beban(hari_ini + timedelta(days=1), 1, user_id)["hari"][0]
    if not h["jam_terisi"] and not h["setara"]:
        return None
    return {"level_nama": h["level_nama"], "persen": h["persen"], "alasan": h["alasan"]}


def jam_malam(p: Profil, hari: date) -> time:
    """Rangkuman malam dikirim pada jam check-in, atau setelah sesi terakhir hari itu selesai."""
    sesi_hari = SesiPersiapan.query.filter(
        SesiPersiapan.user_id == p.id,
        SesiPersiapan.tanggal == hari,
        SesiPersiapan.status != "terlewat",
    ).all()
    return max([p.jam_checkin, *(s.jam_selesai for s in sesi_hari)])


def _malam(p: Profil, sekarang: datetime) -> dict | None:
    hari_ini = sekarang.date()
    kunci = f"malam:{hari_ini.isoformat()}"
    jam = jam_malam(p, hari_ini)
    if sekarang < datetime.combine(hari_ini, jam) or sudah_terkirim(p.id, kunci):
        return None
    belum = [
        sesi_ke_json(s)
        for s in penjadwal.sesi_belum_dicatat(p.id, sekarang)
        if s.tanggal == hari_ini
    ]
    catatan = CatatanHarian.query.filter_by(user_id=p.id, tanggal=hari_ini).first()
    perlu = {
        "tidur": catatan is None or catatan.tidur is None,
        "stres": catatan is None or catatan.stres is None,
    }
    data = {
        "tanggal": hari_ini.isoformat(),
        "sesi": belum,
        "checkin": perlu if any(perlu.values()) else None,
        "besok": _besok(p.id, hari_ini),
        "peringatan": peringatan_kurang(p.id, hari_ini),
    }
    if not (data["sesi"] or data["checkin"] or data["besok"] or data["peringatan"]):
        return None
    return {"kunci": kunci, "jenis": "malam", "data": data}


def _mingguan(p: Profil, sekarang: datetime) -> dict | None:
    hari_ini = sekarang.date()
    kunci = f"mingguan:{hari_ini.isoformat()}"
    if (
        hari_ini.weekday() != HARI_MINGGU
        or sekarang.time() < JAM_MINGGUAN
        or sudah_terkirim(p.id, kunci)
    ):
        return None
    senin, minggu = hari_ini + timedelta(days=1), hari_ini + timedelta(days=7)
    hari = beban.prakiraan_beban(senin, 7, p.id)["hari"]
    berat = sorted((h for h in hari if h["level"] in LEVEL_BERAT), key=lambda h: -h["persen"])
    sesi = SesiPersiapan.query.filter(
        SesiPersiapan.user_id == p.id,
        SesiPersiapan.status == "rencana",
        SesiPersiapan.tanggal >= senin,
        SesiPersiapan.tanggal <= minggu,
    ).all()
    data = {
        "judul": f"Minggu depan · {senin.day}–{rencana.tgl_pendek(minggu, hari=False)}",
        "terberat": [
            {"hari": h["hari"], "level_nama": h["level_nama"]} for h in berat[:MAKS_HARI_TERBERAT]
        ],
        "jumlah_deadline": Deadline.query.filter(
            Deadline.user_id == p.id,
            Deadline.selesai.is_(False),
            Deadline.tanggal >= senin,
            Deadline.tanggal <= minggu,
        ).count(),
        "jumlah_kegiatan": len(layanan_kegiatan.kemunculan_kegiatan(p.id, senin, minggu)),
        "jam_persiapan": round(sum(s.menit for s in sesi) / 60, 1),
        "kurang": [x["judul"] for x in peringatan_kurang(p.id, hari_ini)],
    }
    return {"kunci": kunci, "jenis": "mingguan", "data": data}


def _pengingat(p: Profil, sekarang: datetime) -> dict | None:
    hari_ini = sekarang.date()
    sesi = (
        SesiPersiapan.query.filter_by(user_id=p.id, tanggal=hari_ini)
        .filter(SesiPersiapan.status != "terlewat")
        .order_by(SesiPersiapan.jam_mulai)
        .all()
    )
    kunci = {s.id: f"pengingat:sesi-{s.id}" for s in sesi}
    # Maksimal satu pengingat per hari
    if (
        kunci
        and NotifikasiTerkirim.query.filter(
            NotifikasiTerkirim.user_id == p.id, NotifikasiTerkirim.kunci.in_(kunci.values())
        ).first()
    ):
        return None
    jeda = timedelta(minutes=p.menit_pengingat)
    for s in sesi:
        mulai = datetime.combine(hari_ini, s.jam_mulai)
        if s.status == "rencana" and mulai - jeda <= sekarang < mulai:
            return {"kunci": kunci[s.id], "jenis": "pengingat", "data": {"sesi": sesi_ke_json(s)}}
    return None


def untuk_profil(p: Profil, sekarang: datetime) -> list[dict]:
    """Notifikasi jatuh tempo untuk satu profil yang sudah tertaut."""
    tenang = dalam_jam_tenang(sekarang.time(), p.jam_tenang_mulai, p.jam_tenang_selesai)
    # Malam tetap dikirim kalau waktunya sendiri jatuh di jam tenang (jam check-in larut, atau
    # sesi terakhir baru selesai setelah jam tenang mulai); kalau tidak, ia tidak pernah terkirim.
    malam_di_jam_tenang = dalam_jam_tenang(
        jam_malam(p, sekarang.date()), p.jam_tenang_mulai, p.jam_tenang_selesai
    )
    calon = []
    if p.notif_pagi and not tenang:
        calon.append(_pagi(p, sekarang))
    if p.notif_malam and (not tenang or malam_di_jam_tenang):
        calon.append(_malam(p, sekarang))
    if p.notif_mingguan and not tenang:
        calon.append(_mingguan(p, sekarang))
    if p.notif_pengingat and not tenang:
        calon.append(_pengingat(p, sekarang))
    return [{**x, "chat_id": p.telegram_chat_id} for x in calon if x]


def notifikasi_jatuh_tempo(sekarang: datetime | None = None) -> list[dict]:
    """Notifikasi yang sudah tiba waktunya, belum terkirim, di luar jam tenang, dan relevan."""
    sekarang = sekarang or waktu.sekarang()
    hasil = []
    for p in Profil.query.filter(Profil.telegram_chat_id.isnot(None)):
        hasil += untuk_profil(p, sekarang)
    return hasil
