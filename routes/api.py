"""Endpoint API JSON untuk JavaScript di halaman (/api/*).

Endpoint khusus bot (/api/bot/*) ditambahkan di tahap bot Telegram.
"""

from flask import Blueprint, jsonify, request

from services import chatbot, clustering, insight, prediksi
from services import jadwal as layanan_jadwal
from services.llm import LLMError

api_bp = Blueprint("api", __name__, url_prefix="/api")


def _angka_param(nama, bawah, atas):
    """Parameter query angka opsional. Mengembalikan (nilai|None, pesan_error|None)."""
    teks = request.args.get(nama)
    if teks in (None, ""):
        return None, None
    try:
        nilai = float(teks.replace(",", "."))
    except ValueError:
        return None, f"Parameter {nama} harus berupa angka."
    if not bawah <= nilai <= atas:
        return None, f"Parameter {nama} harus di antara {bawah} dan {atas}."
    return nilai, None


@api_bp.route("/data")
def data():
    """Kartu hari ini, tren 7/30 hari, rata-rata stres per hari dalam seminggu, dan rekomendasi."""
    rentang = request.args.get("range", "7")
    if rentang not in ("7", "30"):
        return jsonify({"error": "Parameter range harus 7 atau 30."}), 400
    return jsonify(insight.data_dashboard(int(rentang)))


@api_bp.route("/analisis")
def analisis():
    """Hasil clustering K-Means dan regresi harian (koefisien, R², MAE, insight)."""
    return jsonify({
        "cluster": clustering.analisis_cluster(),
        "regresi": prediksi.analisis_regresi(),
    })


@api_bp.route("/prediksi")
def prediksi_stres():
    """Simulator what-if: /api/prediksi?tidur=8&air=8&olahraga=30 (nilai kosong = kebiasaan 7 hari)."""
    nilai = {}
    for nama, (bawah, atas) in {"tidur": (0, 24), "air": (0, 30), "olahraga": (0, 600)}.items():
        nilai[nama], error = _angka_param(nama, bawah, atas)
        if error:
            return jsonify({"error": error}), 400

    hasil_latih = prediksi.latih_model_harian()
    if hasil_latih is None:
        return jsonify({"cukup": False,
                        "pesan": f"Data belum cukup: prediksi butuh minimal {prediksi.MIN_HARI_REGRESI} hari catatan."})
    biasa = prediksi.rata_rata_kebiasaan()
    masukan = {k: v if v is not None else biasa[k] for k, v in nilai.items()}
    return jsonify({
        "cukup": True,
        "masukan": masukan,
        "prediksi_stres": prediksi.prediksi_stres(**masukan, hasil_latih=hasil_latih),
        "prediksi_kebiasaan_sekarang": prediksi.prediksi_stres(**biasa, hasil_latih=hasil_latih),
    })


@api_bp.route("/insight")
def insight_api():
    """Statistik pemicu stres (bulan ini atau ?bulan=YYYY-MM) dan kurva Sweet Spot."""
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


@api_bp.route("/prakiraan")
def prakiraan():
    """Prakiraan Cuaca Mental 7 hari; parameter `tidur` opsional untuk what-if."""
    tidur, error = _angka_param("tidur", 0, 24)
    if error:
        return jsonify({"error": error}), 400
    return jsonify(prediksi.prakiraan_7_hari(tidur=tidur))


@api_bp.route("/chat", methods=["POST"])
def chat():
    """Pesan chatbot web.

    Request : {"pesan": "semalem cuma tidur 4 jam"}
    Response: {"balasan": "...", "jenis": "catat", "tersimpan": {...}|null, "mode": "llm"|"regex"}
    """
    data = request.get_json(silent=True) or {}
    pesan = str(data.get("pesan") or "").strip()
    if not pesan:
        return jsonify({"error": "Pesannya masih kosong."}), 400
    if len(pesan) > chatbot.BATAS_PESAN:
        return jsonify({"error": f"Pesan terlalu panjang (maksimal {chatbot.BATAS_PESAN} karakter)."}), 400
    return jsonify(chatbot.proses_pesan(pesan, sumber="web"))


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
