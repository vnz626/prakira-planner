"""Endpoint API JSON untuk JavaScript di halaman (/api/*).

Endpoint khusus bot (/api/bot/*) ditambahkan di tahap bot Telegram.
"""

from datetime import datetime

from flask import Blueprint, jsonify, request

from models import DEFAULT_USER_ID, SesiPersiapan, db
from services import beban, chatbot, estimasi, insight, penjadwal, rencana, waktu
from services import jadwal as layanan_jadwal
from services.llm import LLMError

api_bp = Blueprint("api", __name__, url_prefix="/api")


@api_bp.route("/data")
def data():
    """Kartu hari ini, tren 7/30 hari, rata-rata stres per hari dalam seminggu, dan rekomendasi."""
    rentang = request.args.get("range", "7")
    if rentang not in ("7", "30"):
        return jsonify({"error": "Parameter range harus 7 atau 30."}), 400
    return jsonify(insight.data_dashboard(int(rentang)))


@api_bp.route("/insight")
def insight_api():
    """Statistik pemicu stres (bulan ini atau ?bulan=YYYY-MM) dan Sweet Spot tidur."""
    tahun = bulan = None
    teks = request.args.get("bulan")
    if teks:
        try:
            tahun, bulan = (int(x) for x in teks.split("-"))
            if not 1 <= bulan <= 12:
                raise ValueError
        except ValueError:
            return jsonify({"error": "Parameter bulan harus berformat YYYY-MM."}), 400
    return jsonify({
        "pemicu": insight.statistik_pemicu(tahun, bulan),
        "sweet_spot": insight.sweet_spot(),
    })


@api_bp.route("/pertemuan")
def pertemuan():
    """Tanggal pertemuan sebuah mata kuliah: /api/pertemuan?jadwal_id=3"""
    hari_ini = waktu.hari_ini()
    senin_ini = hari_ini.toordinal() - hari_ini.weekday()
    hasil = []
    for tgl in layanan_jadwal.daftar_pertemuan(request.args.get("jadwal_id", type=int)):
        minggu = (tgl.toordinal() - senin_ini) // 7
        jarak = "minggu ini" if minggu == 0 else "minggu depan" if minggu == 1 else f"{minggu} minggu lagi"
        hasil.append({"tanggal": tgl.isoformat(), "teks": f"{rencana.tgl_pendek(tgl)} · {jarak}"})
    return jsonify({"pertemuan": hasil})


@api_bp.route("/estimasi")
def saran_estimasi():
    """Saran jam persiapan: /api/estimasi?jenis=tugas&bobot=2"""
    jenis, bobot = request.args.get("jenis"), request.args.get("bobot", type=int)
    if jenis not in estimasi.JENIS or bobot not in estimasi.BOBOT:
        return jsonify({"error": "Jenis atau bobot tidak dikenal."}), 400
    return jsonify(estimasi.saran_estimasi(jenis, bobot))


@api_bp.route("/sesi/<int:id>", methods=["PATCH"])
def ubah_sesi(id):
    """Mengubah satu sesi persiapan lalu menyusun ulang rencana.

    Body (pilih yang perlu):
      {"tanggal": "2026-12-05", "jam_mulai": "09:00"}  pindah (sekaligus mengunci)
      {"dikunci": true|false}
      {"selesai": true|false, "menit": 90}              tandai / batalkan selesai
    """
    sesi = SesiPersiapan.query.filter_by(id=id, user_id=DEFAULT_USER_ID).first()
    if sesi is None:
        return jsonify({"error": "Sesi tidak ditemukan. Muat ulang halaman."}), 404
    data = request.get_json(silent=True) or {}
    try:
        if "tanggal" in data or "jam_mulai" in data:
            try:
                tanggal = datetime.strptime(str(data.get("tanggal")), "%Y-%m-%d").date()
                mulai = datetime.strptime(str(data.get("jam_mulai")), "%H:%M").time()
            except ValueError:
                raise penjadwal.SesiError("Tanggal atau jam tidak valid.")
            penjadwal.pindahkan(sesi, tanggal, mulai)
        elif "selesai" in data:
            if data["selesai"]:
                menit = data.get("menit")
                if menit is not None and not isinstance(menit, int):
                    raise penjadwal.SesiError("Waktu realisasi harus berupa angka menit.")
                penjadwal.tandai_selesai(sesi, menit)
            else:
                penjadwal.batalkan_selesai(sesi)
        elif "dikunci" in data:
            if sesi.status != "rencana":
                raise penjadwal.SesiError("Hanya sesi yang belum selesai yang bisa dikunci.")
            sesi.dikunci = bool(data["dikunci"])
        else:
            return jsonify({"error": "Tidak ada yang diubah."}), 400
    except penjadwal.SesiError as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 400
    db.session.commit()
    progres = sesi.deadline.progres
    penjadwal.susun_rencana()
    return jsonify({"ok": True, "progres": progres})


@api_bp.route("/prakiraan")
def prakiraan():
    """Prakiraan cuaca beban 7 hari mulai hari ini (berbasis aturan) dan peringatan dini."""
    hasil = beban.prakiraan_beban()
    hasil["peringatan"] = beban.peringatan_dini(hasil)
    return jsonify(hasil)


def _angka_body(data, nama, bawah, atas):
    """Angka opsional dari body JSON. Mengembalikan (nilai|None, pesan_error|None)."""
    nilai = data.get(nama)
    if nilai in (None, ""):
        return None, None
    try:
        nilai = float(str(nilai).replace(",", "."))
    except ValueError:
        return None, f"Isian {nama} harus berupa angka."
    if not bawah <= nilai <= atas:
        return None, f"Isian {nama} harus di antara {angka_teks(bawah)} dan {angka_teks(atas)}."
    return nilai, None


def angka_teks(x):
    return str(int(x)) if float(x) == int(x) else str(x)


@api_bp.route("/checkin", methods=["POST"])
def checkin():
    """Check-in hibrida: isian cepat (tidur, stres) dan/atau cerita bebas.

    Request : {"tidur": 6, "stres": 7, "cerita": "seharian ngerjain laporan"}
    Response: {"balasan": "...", "tersimpan": {...}|null, "mode": "llm"|"regex"|"isian"|"aturan"}
    """
    data = request.get_json(silent=True) or {}
    cerita = str(data.get("cerita") or "").strip()
    if len(cerita) > chatbot.BATAS_PESAN:
        return jsonify({"error": f"Cerita terlalu panjang (maksimal {chatbot.BATAS_PESAN} karakter)."}), 400
    tidur, error = _angka_body(data, "tidur", 0, 24)
    if error:
        return jsonify({"error": error}), 400
    stres, error = _angka_body(data, "stres", 1, 10)
    if error:
        return jsonify({"error": error}), 400
    if not cerita and tidur is None and stres is None:
        return jsonify({"error": "Isi jam tidur, tingkat stres, atau ceritakan harimu dulu."}), 400
    return jsonify(chatbot.proses_checkin(cerita=cerita, tidur=tidur, stres=stres, sumber="web"))


@api_bp.route("/jadwal/parse", methods=["POST"])
def jadwal_parse():
    """Teks KRS -> pratinjau jadwal (belum disimpan).

    Request : {"teks": "<teks KRS yang ditempel>"}
    Response: {"jadwal": [...], "errors": [...], "sumber": "groq"|"ollama"}
    """
    data = request.get_json(silent=True) or {}
    teks = str(data.get("teks") or "").strip()
    if not teks:
        return jsonify({"error": "Tempel teks KRS dulu."}), 400
    if len(teks) > layanan_jadwal.BATAS_TEKS_KRS:
        return jsonify({"error": f"Teks terlalu panjang (maksimal {layanan_jadwal.BATAS_TEKS_KRS} karakter)."}), 400

    try:
        sesi, errors, sumber = layanan_jadwal.parse_krs(teks)
    except LLMError:
        return jsonify({
            "error": "Asisten AI sedang tidak tersedia. Coba lagi nanti, atau impor dari file/input manual."
        }), 503

    return jsonify({
        "jadwal": [layanan_jadwal.sesi_ke_json(s) for s in sesi],
        "errors": errors,
        "sumber": sumber,
    })
