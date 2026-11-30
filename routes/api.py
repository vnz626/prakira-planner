"""Endpoint API JSON untuk JavaScript di halaman (/api/*).

Endpoint khusus bot (/api/bot/*) ditambahkan di tahap bot Telegram.
"""

from datetime import datetime

from flask import Blueprint, jsonify, request

from models import DEFAULT_USER_ID, Deadline, SesiPersiapan, db
from services import beban, ekstraksi, estimasi, insight, penjadwal, prediksi, progres, rencana, waktu
from services import impor_krs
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
    """Mengubah satu sesi persiapan.

    Body (pilih yang perlu):
      {"catat": {"menit": 60, "persen": 70, "jam_nyata": null}}  catat hasil sesi
      {"tidak_sempat": true}                                      tandai terlewat dan jadwalkan ulang
      {"batalkan_catatan": true}                                  batalkan catatan terakhir
      {"tanggal": "2026-12-05", "jam_mulai": "09:00"}             pindah (sekaligus mengunci)
      {"dikunci": true|false}                                     kunci / buka kunci
    """
    sesi = SesiPersiapan.query.filter_by(id=id, user_id=DEFAULT_USER_ID).first()
    if sesi is None:
        return jsonify({"error": "Sesi tidak ditemukan. Muat ulang halaman."}), 404
    data = request.get_json(silent=True) or {}
    d = sesi.deadline
    sebelum = penjadwal.potret_selisih([d])
    sesi_dihapus = 0
    dipindah = 0
    pesan = ""

    try:
        if "catat" in data:
            isi = data["catat"]
            if not isinstance(isi, dict):
                raise penjadwal.SesiError("Format catatan sesi tidak valid.")
            menit = isi.get("menit")
            persen = isi.get("persen")
            jam_nyata = isi.get("jam_nyata")
            if jam_nyata == "":
                jam_nyata = None
            sebelum_sesi = [(s.id, s.menit) for s in d.sesi if s.status == "rencana" and s.id != sesi.id]
            hasil = penjadwal.catat_sesi(sesi, menit, persen=persen, jam_nyata=jam_nyata)
            sesi_dihapus = hasil["sesi_dihapus"]
            db.session.commit()
            if hasil["deadline_selesai"]:
                pesan = (f"{d.judul} selesai. {sesi_dihapus} sesi berikutnya dihapus."
                         if sesi_dihapus else f"{d.judul} selesai.")
            else:
                dipindah = penjadwal.susun_ulang_jika_perlu(sebelum)
                sesudah_sesi = [
                    (s.id, s.menit)
                    for s in SesiPersiapan.query.filter_by(deadline_id=d.id, status="rencana").all()
                ]
                pesan = f"Dicatat: {penjadwal.format_durasi(menit)}, {d.judul} sekarang {hasil['progres']}%."
                if sesudah_sesi != sebelum_sesi:
                    total_lama = sum(m for _, m in sebelum_sesi)
                    total_baru = sum(m for _, m in sesudah_sesi)
                    if total_baru < total_lama:
                        pesan += " Sesi berikutnya dirapikan."
                    elif total_baru > total_lama:
                        pesan += " Sesi berikutnya ditambah."
                elif dipindah:
                    pesan += f" {penjadwal.pesan_dipindah(dipindah)}"
        elif data.get("tidak_sempat") is True:
            lama_kunci = {(s.tanggal, s.jam_mulai, s.jam_selesai)
                          for s in d.sesi if s.status == "rencana" and s.id != sesi.id}
            penjadwal.tidak_sempat(sesi)
            db.session.commit()
            dipindah = penjadwal.susun_rencana()["dipindah"]
            pengganti = [
                s for s in SesiPersiapan.query.filter_by(deadline_id=d.id, status="rencana")
                .order_by(SesiPersiapan.tanggal, SesiPersiapan.jam_mulai).all()
                if (s.tanggal, s.jam_mulai, s.jam_selesai) not in lama_kunci
            ]
            if len(pengganti) == 1:
                s_baru = pengganti[0]
                pesan = (f"Sesi dicatat tidak sempat. Waktunya dipindah ke "
                         f"{layanan_jadwal.NAMA_HARI[s_baru.tanggal.weekday()]} {rencana.jam_titik(s_baru.jam_mulai)}.")
            else:
                pesan = "Sesi dicatat tidak sempat. Waktunya dijadwalkan ulang."
        elif data.get("batalkan_catatan") is True:
            hasil = penjadwal.batalkan_catatan(sesi)
            db.session.commit()
            dipindah = penjadwal.susun_ulang_jika_perlu(sebelum)
            pesan = f"Catatan dibatalkan. Progres {d.judul} kembali ke {hasil['progres']}%."
            if dipindah:
                pesan += f" {penjadwal.pesan_dipindah(dipindah)}"
        elif "tanggal" in data or "jam_mulai" in data:
            try:
                tanggal = datetime.strptime(str(data.get("tanggal")), "%Y-%m-%d").date()
                mulai = datetime.strptime(str(data.get("jam_mulai")), "%H:%M").time()
            except ValueError:
                raise penjadwal.SesiError("Tanggal atau jam tidak valid.")
            penjadwal.pindahkan(sesi, tanggal, mulai)
            db.session.commit()
            dipindah = penjadwal.susun_rencana()["dipindah"]
            pesan = "Sesi dipindah dan dikunci."
            if dipindah:
                pesan += f" {penjadwal.pesan_dipindah(dipindah)}"
        elif "dikunci" in data:
            if sesi.status != "rencana":
                raise penjadwal.SesiError("Hanya sesi yang belum selesai yang bisa dikunci.")
            sesi.dikunci = bool(data["dikunci"])
            db.session.commit()
            pesan = "Sesi dikunci." if sesi.dikunci else "Kunci dibuka."
        else:
            return jsonify({"error": "Tidak ada yang diubah."}), 400
    except penjadwal.SesiError as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 400

    return jsonify({
        "ok": True,
        "progres": d.progres,
        "sisa_jam": estimasi.sisa_deadline(d),
        "deadline_selesai": d.selesai,
        "sesi_dihapus": sesi_dihapus,
        "dipindah": dipindah,
        "pesan": pesan,
        "pemberitahuan": penjadwal.pesan_dipindah(dipindah),
    })


@api_bp.route("/prakiraan")
def prakiraan():
    """Prakiraan cuaca beban 7 hari mulai hari ini (berbasis aturan) dan peringatan dini."""
    return jsonify(_prakiraan())


def _prakiraan():
    hasil = beban.prakiraan_beban()
    prediksi.tambahkan_stres(hasil["hari"])
    rencana.lengkapi_saran(hasil["hari"], layanan_jadwal.jadwal_semester(layanan_jadwal.semester_aktif()))
    hasil["peringatan"] = beban.peringatan_dini(hasil)
    return hasil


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
    """Check-in hibrida: isian cepat (tidur, stres, centang sesi) dan/atau cerita bebas.

    Request : {"tidur": 6, "stres": 7, "sesi_selesai": [12], "cerita": "udah ngerjain laporan 2 jam"}
    Response: {"balasan", "tersimpan", "ekstraksi", "konfirmasi", "prakiraan",
               "mode": "llm"|"regex"|"isian"|"aturan"}
    """
    data = request.get_json(silent=True) or {}
    cerita = str(data.get("cerita") or "").strip()
    if len(cerita) > ekstraksi.BATAS_PESAN:
        return jsonify({"error": f"Cerita terlalu panjang (maksimal {ekstraksi.BATAS_PESAN} karakter)."}), 400
    tidur, error = _angka_body(data, "tidur", 0, 24)
    if error:
        return jsonify({"error": error}), 400
    stres, error = _angka_body(data, "stres", 1, 10)
    if error:
        return jsonify({"error": error}), 400
    sesi = data.get("sesi_selesai") or []
    if not isinstance(sesi, list) or len(sesi) > 50 or not all(type(x) is int for x in sesi):
        return jsonify({"error": "sesi_selesai harus berupa daftar id sesi."}), 400
    if not cerita and tidur is None and stres is None and not sesi:
        return jsonify({"error": "Isi jam tidur, tingkat stres, atau ceritakan harimu dulu."}), 400
    hasil = ekstraksi.proses_checkin(cerita=cerita, tidur=tidur, stres=stres, sesi_selesai=sesi, sumber="web")
    hasil["prakiraan"] = _prakiraan()
    return jsonify(hasil)


@api_bp.route("/checkin/progres", methods=["POST"])
def konfirmasi_progres():
    """Jawaban "ya, ini untuk deadline itu": {"deadline_id": 3, "menit": 120, "persen": null}"""
    data = request.get_json(silent=True) or {}
    d = Deadline.query.filter_by(id=data.get("deadline_id") if type(data.get("deadline_id")) is int else 0,
                                 user_id=DEFAULT_USER_ID, selesai=False).first()
    item = progres.validasi_item({**data, "deadline": d.judul}) if d else None
    if item is None:
        return jsonify({"error": "Progres tidak bisa dicatat. Coba check-in lagi."}), 400
    sebelum = penjadwal.potret_selisih([d])
    progres.catat_progres(d, item["menit"], item["persen"])
    db.session.commit()
    persen = d.progres
    dipindah = penjadwal.susun_ulang_jika_perlu(sebelum)
    return jsonify({
        "dipindah": dipindah,
        "pemberitahuan": penjadwal.pesan_dipindah(dipindah),
        "balasan": f"Progres {d.judul} dicatat ({progres.kalimat_tambahan(item['menit'], item['persen'])}), "
                   f"sekarang {persen}%.",
        "prakiraan": _prakiraan(),
    })


@api_bp.route("/jadwal/", defaults={"nama": ""})
@api_bp.route("/jadwal/<path:nama>")
def isi_jadwal(nama):
    """Pertemuan dalam satu jadwal bernama ("" = tanpa nama), untuk dialog Kelola jadwal."""
    nama = nama or None
    if nama not in layanan_jadwal.daftar_semester():
        return jsonify({"error": "Jadwal tidak ditemukan."}), 404
    return jsonify({"nama": nama, "pertemuan": [
        {"id": j.id, "matkul": j.matkul, "hari": layanan_jadwal.NAMA_HARI[j.hari],
         "jam": j.jam_mulai.strftime("%H.%M")} for j in layanan_jadwal.jadwal_semester(nama)]})


@api_bp.route("/jadwal/parse", methods=["POST"])
def jadwal_parse():
    """Teks, foto, atau PDF KRS -> pratinjau jadwal (belum disimpan).

    Request : JSON {"teks": "..."} atau multipart/form-data dengan field "berkas" (JPG/PNG/PDF)
    Response: {"jadwal": [{"matkul", "hari", "jam_mulai", "jam_selesai", "ruang", "peringatan"}],
               "cara": "teks"|"gambar", "sumber": "groq"|"ollama"}
    """
    berkas = request.files.get("berkas")
    try:
        if berkas is not None:
            baris, sumber, cara = impor_krs.dari_file(berkas.read())
        else:
            data = request.get_json(silent=True) or {}
            teks = str(data.get("teks") or "").strip()
            if not teks:
                return jsonify({"error": "Tempel teks KRS dulu."}), 400
            if len(teks) > layanan_jadwal.BATAS_TEKS_KRS:
                return jsonify({"error": f"Teks terlalu panjang (maksimal {layanan_jadwal.BATAS_TEKS_KRS} karakter)."}), 400
            baris, sumber = impor_krs.dari_teks(teks)
            cara = "teks"
    except impor_krs.ImporError as e:
        return jsonify({"error": str(e)}), 400
    except LLMError:
        pesan = (impor_krs.PESAN_GAGAL if berkas is not None
                 else "Asisten AI sedang tidak tersedia. Coba lagi nanti, atau impor dari file/input manual.")
        return jsonify({"error": pesan}), 503

    if not baris:
        pesan = impor_krs.PESAN_GAGAL if berkas is not None else "Tidak ada jadwal yang terbaca dari teks itu."
        return jsonify({"error": pesan}), 422
    return jsonify({"jadwal": baris, "cara": cara, "sumber": sumber})
