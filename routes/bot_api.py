"""Endpoint khusus bot Telegram (/api/bot/*).

Semua endpoint memakai autentikasi bot (routes/otentikasi_bot.py) dan bentuk respons
``{"ok": true, "data": ...}`` atau ``{"ok": false, "kode": ..., "pesan": ...}``.
Logika ada di services/; route hanya membaca permintaan dan memanggil satu fungsi layanan.
"""

from __future__ import annotations

from datetime import date, datetime

from flask import Blueprint, g, request

from models import Deadline, DrafBot, Profil, SesiPersiapan, db
from routes.main import ValidasiError
from routes.otentikasi_bot import galat, ok, wajib_bot, wajib_rahasia
from routes.rencana import validasi_deadline
from services import bot as layanan_bot
from services import draf as layanan_draf
from services import ekstraksi, estimasi, notifikasi, penjadwal, rencana, waktu
from services import kegiatan as layanan_kegiatan

bot_api_bp = Blueprint("bot_api", __name__, url_prefix="/api/bot")

BATAS_DEADLINE = (1, 20)
JUMLAH_HARI_LUANG = (1, 7)
KUNCI_MAKS = 80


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


# ---------------------------------------------------------------------------
# Mencatat sesi
# ---------------------------------------------------------------------------


@bot_api_bp.get("/sesi-belum-dicatat")
@wajib_bot
def sesi_belum_dicatat():
    """Sesi kemarin dan hari ini yang belum dicatat, plus yang sudah dicatat hari ini."""
    hari_ini = waktu.hari_ini()
    return ok(
        {
            "sesi": [notifikasi.sesi_ke_json(s) for s in penjadwal.sesi_belum_dicatat(g.user_id)],
            "dicatat": [
                {"judul": s.deadline.judul, "menit": s.menit_realisasi or s.menit,
                 "progres": s.progres_sesudah}
                for s in penjadwal.sesi_dicatat_pada(hari_ini, g.user_id)
            ],
        }
    )  # fmt: skip


@bot_api_bp.post("/catat-semua")
@wajib_bot
def catat_semua():
    """{tanggal} -> semua sesi belum dicatat di tanggal itu dicatat sesuai rencana."""
    data = request.get_json(silent=True) or {}
    try:
        tanggal = datetime.strptime(str(data.get("tanggal")), "%Y-%m-%d").date()
        return ok(penjadwal.catat_semua_sesuai_rencana(tanggal, g.user_id))
    except ValueError:
        return galat("validasi", "Tanggal harus berformat YYYY-MM-DD.")
    except penjadwal.SesiError as e:
        return galat(e.kode, str(e))


@bot_api_bp.post("/sesi/<int:id>/pindah-hari")
@wajib_bot
def pindah_hari(id: int):
    """Sesi dikembalikan ke penjadwal dan ditaruh di hari lain."""
    sesi = SesiPersiapan.query.filter_by(id=id, user_id=g.user_id).first()
    if sesi is None:
        return galat("sudah_berubah", "Sesi tidak ditemukan.", 404)
    try:
        pengganti = penjadwal.pindah_hari_otomatis(sesi, g.user_id)
    except penjadwal.SesiError as e:
        return galat(e.kode, str(e))
    return ok({"pengganti": notifikasi.sesi_ke_json(pengganti) if pengganti else None})


# ---------------------------------------------------------------------------
# Notifikasi (dipanggil JobQueue bot tiap 60 detik; hanya butuh rahasia)
# ---------------------------------------------------------------------------


@bot_api_bp.get("/notifikasi")
@wajib_rahasia
def notifikasi_jatuh_tempo():
    return ok({"notifikasi": notifikasi.notifikasi_jatuh_tempo()})


@bot_api_bp.post("/notifikasi/terkirim")
@wajib_rahasia
def notifikasi_terkirim():
    """{chat_id, kunci} -> tandai terkirim supaya tidak dikirim lagi."""
    data = request.get_json(silent=True) or {}
    profil = Profil.query.filter_by(telegram_chat_id=data.get("chat_id")).first()
    kunci = str(data.get("kunci") or "")
    if profil is None or not kunci or len(kunci) > KUNCI_MAKS:
        return galat("validasi", "chat_id atau kunci tidak dikenal.")
    notifikasi.tandai_terkirim(profil.id, kunci)
    return ok()


# ---------------------------------------------------------------------------
# Draf teks bebas: buat -> pilih jenis (dibaca) -> simpan / batal
# ---------------------------------------------------------------------------


def _ambil_draf(id: int) -> DrafBot:
    return layanan_draf.ambil(g.user_id, id, waktu.sekarang())


def _galat_validasi(fungsi) -> str | None:
    """Pesan galat validasi (untuk pratinjau), atau None kalau isian siap disimpan."""
    try:
        fungsi()
    except (layanan_kegiatan.KegiatanError, ValidasiError) as e:
        return str(e)
    return None


def _pratinjau(draf: DrafBot) -> dict:
    hari_ini = waktu.hari_ini()
    if draf.jenis == "kegiatan":
        isian = layanan_draf.isian_kegiatan(draf, hari_ini)
        bentrok: list[str] = []
        try:
            data = layanan_kegiatan.validasi_kegiatan(isian, hari_ini)
            bentrok = layanan_kegiatan.bentrok_isian(data, hari_ini, g.user_id)
            galat_isian = None
        except layanan_kegiatan.KegiatanError as e:
            galat_isian = str(e)
        return layanan_draf.pratinjau_kegiatan(draf, bentrok, galat_isian)
    isian = layanan_draf.isian_deadline(draf)
    return layanan_draf.pratinjau_deadline(draf, _galat_validasi(lambda: validasi_deadline(isian)))


@bot_api_bp.post("/draf")
@wajib_bot
def buat_draf():
    """{teks} -> draf baru (belum ada jenis); bot lalu menanyakan jenisnya."""
    teks = (request.get_json(silent=True) or {}).get("teks")
    try:
        draf = layanan_draf.buat(g.user_id, teks, waktu.sekarang())
    except layanan_draf.DrafError as e:
        return galat(e.kode, str(e))
    return ok({"id": draf.id}, 201)


@bot_api_bp.patch("/draf/<int:id>")
@wajib_bot
def baca_draf(id: int):
    """{jenis: kegiatan|deadline} -> teks dibaca, kembalikan pratinjau untuk dikonfirmasi."""
    jenis = (request.get_json(silent=True) or {}).get("jenis")
    try:
        draf = _ambil_draf(id)
        if jenis == "cerita":
            raise layanan_draf.DrafError("Cerita langsung disimpan lewat /simpan.")
        layanan_draf.baca(draf, jenis, waktu.hari_ini())
    except layanan_draf.DrafError as e:
        return galat(e.kode, str(e))
    return ok(_pratinjau(draf))


def _simpan_kegiatan(draf: DrafBot) -> dict:
    data = layanan_kegiatan.validasi_kegiatan(
        layanan_draf.isian_kegiatan(draf, waktu.hari_ini()), waktu.hari_ini()
    )
    layanan_kegiatan.simpan_baru(data, g.user_id)
    db.session.commit()
    geser = penjadwal.susun_rencana(g.user_id)["dipindah"]
    return {"pesan": f"Tersimpan. {geser} sesi persiapan digeser." if geser else "Tersimpan."}


def _simpan_deadline(draf: DrafBot) -> dict:
    if draf.data.get("tempat") != "kumpul":
        raise ValidasiError(layanan_draf.ALASAN_DI_WEB)
    item = Deadline(user_id=g.user_id, **validasi_deadline(layanan_draf.isian_deadline(draf)))
    db.session.add(item)
    db.session.commit()
    hasil = penjadwal.susun_rencana(g.user_id)
    kurang = next((k for k in hasil["kurang"] if k["deadline_id"] == item.id), None)
    jumlah = sum(1 for s in hasil["sesi"] if s["deadline_id"] == item.id)
    if kurang:
        jam = estimasi.angka(kurang["kurang_jam"])
        return {"pesan": f"Tersimpan, tapi masih kurang {jam} jam sebelum tenggat."}
    return {"pesan": f"Tersimpan. {jumlah} sesi persiapan disusun." if jumlah else "Tersimpan."}


def _simpan_cerita(draf: DrafBot) -> dict:
    hasil = ekstraksi.proses_checkin(cerita=draf.teks, sumber="telegram", user_id=g.user_id)
    konfirmasi = [
        {"deadline_id": k["kandidat"][0]["deadline_id"], "judul": k["kandidat"][0]["judul"],
         "sebutan": k["sebutan"], "menit": k["menit"], "persen": k["persen"]}
        for k in hasil["konfirmasi"] if k.get("kandidat")
    ]  # fmt: skip
    return {"pesan": hasil["balasan"], "konfirmasi": konfirmasi}


SIMPAN = {"kegiatan": _simpan_kegiatan, "deadline": _simpan_deadline, "cerita": _simpan_cerita}


@bot_api_bp.post("/draf/<int:id>/simpan")
@wajib_bot
def simpan_draf(id: int):
    """{jenis?} -> simpan draf sebagai kegiatan/deadline, atau kirim sebagai cerita check-in.

    Cerita tidak perlu pratinjau: memilih "Cerita hari ini" sudah merupakan konfirmasinya.
    """
    jenis = (request.get_json(silent=True) or {}).get("jenis")
    try:
        draf = _ambil_draf(id)
        if jenis == "cerita":
            draf.jenis = "cerita"
        if draf.jenis not in SIMPAN:
            raise layanan_draf.DrafError("Pilih dulu jenisnya.")
        hasil = SIMPAN[draf.jenis](draf)
    except layanan_draf.DrafError as e:
        return galat(e.kode, str(e))
    except (layanan_kegiatan.KegiatanError, ValidasiError) as e:
        db.session.rollback()
        return galat("validasi", str(e))
    layanan_draf.tandai(draf, layanan_draf.STATUS_TERSIMPAN)
    return ok(hasil)


@bot_api_bp.delete("/draf/<int:id>")
@wajib_bot
def batal_draf(id: int):
    try:
        layanan_draf.tandai(_ambil_draf(id), layanan_draf.STATUS_BATAL)
    except layanan_draf.DrafError as e:
        return galat(e.kode, str(e))
    return ok()
