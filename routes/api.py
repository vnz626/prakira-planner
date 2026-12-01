"""Endpoint API JSON untuk JavaScript di halaman (/api/*).

Endpoint khusus bot (/api/bot/*) ditambahkan di tahap bot Telegram.
"""

from datetime import datetime, timedelta

from flask import Blueprint, g, jsonify, request

from models import DEFAULT_USER_ID, Deadline, KapasitasKhusus, Kegiatan, SesiPersiapan, db
from services import beban, ekstraksi, estimasi, insight, penjadwal, prediksi, progres, rencana, waktu
from services import impor_krs
from services import kegiatan as layanan_kegiatan
from services import jadwal as layanan_jadwal
from routes.otentikasi_bot import boleh_web_atau_bot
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


def _baca_catat_payload(isi):
    """Validasi dan normalisasi body `catat` untuk PATCH /api/sesi/<id> dan /pratinjau."""
    if not isinstance(isi, dict):
        raise penjadwal.SesiError("Format catatan sesi tidak valid.")
    menit = isi.get("menit")
    persen = isi.get("persen")
    jam_nyata = isi.get("jam_nyata")
    if jam_nyata == "":
        jam_nyata = None
    cara_sisa = isi.get("cara_sisa") or "gabungan"
    return menit, persen, jam_nyata, cara_sisa


@api_bp.route("/sesi/<int:id>/pratinjau", methods=["POST"])
def pratinjau_sesi(id):
    """Pratinjau dampak pencatatan sesi atau tidak sempat, tanpa mengubah database."""
    sesi = SesiPersiapan.query.filter_by(id=id, user_id=DEFAULT_USER_ID).first()
    if sesi is None:
        return jsonify({"error": "Sesi tidak ditemukan. Muat ulang halaman."}), 404
    data = request.get_json(silent=True) or {}
    d = sesi.deadline
    sekarang = waktu.sekarang()
    try:
        if "catat" in data:
            menit, persen, jam_nyata, cara_sisa = _baca_catat_payload(data["catat"])
            sebelum_sesi_terlibat = [s for s in d.sesi if s.status == "rencana" and s.id != sesi.id]
            target_sesi = sesi.target_progres

            def aksi():
                return penjadwal.catat_sesi(
                    sesi, menit, persen=persen, jam_nyata=jam_nyata, cara_sisa=cara_sisa, sekarang=sekarang
                )

            # Hitung dulu untuk tahu sisa_jam dan status tertinggal, sambil menampung dampak replan
            hasil_catat = {}
            def aksi_bungkus():
                hasil_catat.update(aksi())

            dampak = penjadwal.simulasi_pratinjau(sesi, aksi_bungkus, DEFAULT_USER_ID, sekarang)
            terpakai = estimasi.menit_terpakai(d)
            sisa_gab = estimasi.sisa_jam(d.estimasi_jam, d.progres, terpakai, cara=cara_sisa)
            sisa_est = estimasi.sisa_jam(d.estimasi_jam, d.progres, terpakai, cara="estimasi")
            kena_batas = estimasi.kena_batas_estimasi(d.estimasi_jam, d.progres, terpakai, cara=cara_sisa)
            tertinggal = None
            if target_sesi is not None and not d.selesai and d.progres < target_sesi - penjadwal.TOLERANSI_TERTINGGAL:
                tertinggal = {"target": target_sesi, "progres": d.progres}
            return jsonify({
                "sisa_jam": sisa_gab,
                "sisa_estimasi": sisa_est,
                "kena_batas": kena_batas,
                "tertinggal": tertinggal,
                "terjadwal_menit": sum(s.menit for s in sebelum_sesi_terlibat),
                "jumlah_berikutnya": len(sebelum_sesi_terlibat),
                **dampak,
            })
        if data.get("tidak_sempat") is True:
            dampak = penjadwal.simulasi_pratinjau(
                sesi, lambda: penjadwal.tidak_sempat(sesi), DEFAULT_USER_ID, sekarang
            )
            return jsonify({
                "sisa_jam": estimasi.sisa_deadline(d),
                "sisa_estimasi": estimasi.sisa_jam(d.estimasi_jam, d.progres, estimasi.menit_terpakai(d), cara="estimasi"),
                "kena_batas": False,
                "tertinggal": None,
                **dampak,
            })
        return jsonify({"error": "Body harus berisi 'catat' atau 'tidak_sempat'."}), 400
    except penjadwal.SesiError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        db.session.rollback()


@api_bp.route("/sesi/<int:id>", methods=["PATCH"])
@boleh_web_atau_bot
def ubah_sesi(id):
    """Mengubah satu sesi persiapan.

    Body (pilih yang perlu):
      {"catat": {"menit": 60, "persen": 70, "jam_nyata": null, "cara_sisa": "gabungan"}}
      {"tidak_sempat": true}
      {"batalkan_catatan": true}
      {"tanggal": "2026-12-05", "jam_mulai": "09:00"}
      {"dikunci": true|false}
    """
    sesi = SesiPersiapan.query.filter_by(id=id, user_id=DEFAULT_USER_ID).first()
    if sesi is None:
        return jsonify({"error": "Sesi tidak ditemukan. Muat ulang halaman."}), 404
    data = request.get_json(silent=True) or {}
    d = sesi.deadline
    sebelum = penjadwal.potret_selisih([d])
    sesi_dihapus = 0
    dipindah = 0
    id_berubah = []
    pesan = ""

    try:
        if "catat" in data:
            menit, persen, jam_nyata, cara_sisa = _baca_catat_payload(data["catat"])
            sebelum_potret = penjadwal._potret_rencana_aktif(DEFAULT_USER_ID, waktu.hari_ini(), kecuali_sesi_id=sesi.id)
            hasil = penjadwal.catat_sesi(sesi, menit, persen=persen, jam_nyata=jam_nyata, cara_sisa=cara_sisa)
            sesi_dihapus = hasil["sesi_dihapus"]
            db.session.commit()
            if hasil["deadline_selesai"]:
                pesan = (f"{d.judul} selesai. {sesi_dihapus} sesi berikutnya dihapus."
                         if sesi_dihapus else f"{d.judul} selesai.")
            else:
                replan = penjadwal.susun_ulang_lengkap_jika_perlu(sebelum)
                pesan = f"Dicatat: {penjadwal.format_durasi(menit)}, {d.judul} sekarang {hasil['progres']}%."
                if replan:
                    dipindah = replan["dipindah"]
                    id_berubah = replan["id_berubah"]
                    sesudah_potret = penjadwal._potret_rencana_aktif(DEFAULT_USER_ID, waktu.hari_ini())
                    dampak = penjadwal.hitung_dampak(
                        sebelum_potret, sesudah_potret, {}, {}, Deadline.query.filter_by(user_id=DEFAULT_USER_ID, selesai=False).all(),
                        d_utama_id=d.id,
                    )
                    ringkas = penjadwal.ringkasan_perubahan(dampak["perubahan"], d_utama_id=d.id)
                    if ringkas:
                        pesan = ringkas
                    elif dipindah:
                        pesan += f" {penjadwal.pesan_dipindah(dipindah)}"
        elif data.get("tidak_sempat") is True:
            lama_kunci = {(s.tanggal, s.jam_mulai, s.jam_selesai)
                          for s in d.sesi if s.status == "rencana" and s.id != sesi.id}
            penjadwal.tidak_sempat(sesi)
            db.session.commit()
            replan = penjadwal.susun_rencana()
            dipindah = replan["dipindah"]
            id_berubah = replan["id_berubah"]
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
            replan = penjadwal.susun_ulang_lengkap_jika_perlu(sebelum)
            if replan:
                dipindah = replan["dipindah"]
                id_berubah = replan["id_berubah"]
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
            replan = penjadwal.susun_rencana()
            dipindah = replan["dipindah"]
            id_berubah = replan["id_berubah"]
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
        return jsonify({"error": str(e), "kode": e.kode}), 400

    return jsonify({
        "ok": True,
        "progres": d.progres,
        "sisa_jam": estimasi.sisa_deadline(d),
        "deadline_selesai": d.selesai,
        "sesi_dihapus": sesi_dihapus,
        "dipindah": dipindah,
        "id_berubah": id_berubah,
        "pesan": pesan,
        "pemberitahuan": penjadwal.pesan_dipindah(dipindah),
    })


@api_bp.route("/rencana/kapasitas", methods=["POST"])
@boleh_web_atau_bot
def tambah_kapasitas():
    """Menambah jam belajar atau membuka hari libur pada tanggal tertentu."""
    data = request.get_json(silent=True) or {}
    teks_tgl = str(data.get("tanggal") or "").strip()
    try:
        tgl = datetime.strptime(teks_tgl, "%Y-%m-%d").date()
    except ValueError:
        return jsonify({"error": "Tanggal tidak valid (gunakan YYYY-MM-DD)."}), 400
    if tgl < waktu.hari_ini():
        return jsonify({"error": "Tidak bisa mengubah kapasitas hari yang sudah lewat."}), 400

    tambah_menit = data.get("tambah_menit")
    buka_libur = data.get("buka_libur")
    if tambah_menit is None and buka_libur is None:
        return jsonify({"error": "Pilih tambahan jam atau buka hari libur."}), 400
    if tambah_menit is not None:
        if isinstance(tambah_menit, bool) or not isinstance(tambah_menit, int) or not 30 <= tambah_menit <= 240:
            return jsonify({"error": "Tambahan waktu harus antara 30 dan 240 menit."}), 400
    if buka_libur is not None and not isinstance(buka_libur, bool):
        return jsonify({"error": "buka_libur harus bernilai benar atau salah."}), 400

    baris = KapasitasKhusus.query.filter_by(user_id=DEFAULT_USER_ID, tanggal=tgl).first()
    if baris is None:
        baris = KapasitasKhusus(user_id=DEFAULT_USER_ID, tanggal=tgl, tambah_menit=0, buka_libur=False)
        db.session.add(baris)
    if tambah_menit is not None:
        baris.tambah_menit = min(240, (baris.tambah_menit or 0) + tambah_menit)
    if buka_libur:
        baris.buka_libur = True
    db.session.commit()

    replan = penjadwal.susun_rencana()
    hari_nama = layanan_jadwal.NAMA_HARI[tgl.weekday()]
    if buka_libur and not tambah_menit:
        pesan = f"Hari {hari_nama} dibuka untuk persiapan. Rencana disusun ulang."
    else:
        pesan = f"Jam belajar {hari_nama} ditambah {penjadwal.format_durasi(tambah_menit)}. Rencana disusun ulang."
    return jsonify({
        "ok": True,
        "dipindah": replan["dipindah"],
        "id_berubah": replan["id_berubah"],
        "pesan": pesan,
    })


@api_bp.route("/deadline/<int:id>/prioritas", methods=["POST"])
@boleh_web_atau_bot
def atur_prioritas(id):
    """Menandai atau membatalkan prioritas pada deadline yang belum selesai."""
    d = Deadline.query.filter_by(id=id, user_id=DEFAULT_USER_ID).first()
    if d is None:
        return jsonify({"error": "Deadline tidak ditemukan."}), 404
    if d.selesai:
        return jsonify({"error": "Deadline yang sudah selesai tidak bisa diprioritaskan."}), 400
    data = request.get_json(silent=True) or {}
    if "prioritas" not in data or not isinstance(data["prioritas"], bool):
        return jsonify({"error": "Isian prioritas harus berupa benar atau salah."}), 400

    d.prioritas = data["prioritas"]
    db.session.commit()
    replan = penjadwal.susun_rencana()
    pesan = f"{d.judul} diprioritaskan. Rencana disusun ulang." if d.prioritas else f"Prioritas {d.judul} dibatalkan."
    return jsonify({
        "ok": True,
        "prioritas": d.prioritas,
        "dipindah": replan["dipindah"],
        "id_berubah": replan["id_berubah"],
        "pesan": pesan,
    })


@api_bp.route("/prakiraan")
def prakiraan():
    """Prakiraan beban 7 hari mulai hari ini (berbasis aturan) dan peringatan dini."""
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
@boleh_web_atau_bot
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
    sumber = "telegram" if g.get("dari_bot") else "web"
    hasil = ekstraksi.proses_checkin(cerita=cerita, tidur=tidur, stres=stres, sesi_selesai=sesi, sumber=sumber)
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


# ---------------------------------------------------------------------------
# Kegiatan non-akademik
# ---------------------------------------------------------------------------

def _kegiatan_atau_none(id):
    return Kegiatan.query.filter_by(id=id, user_id=DEFAULT_USER_ID).first()


def _susun_dan_jelaskan(pesan):
    """Susun ulang rencana setelah kegiatan berubah; teks toast menjelaskan hasilnya."""
    hasil = penjadwal.susun_rencana()
    geser = hasil["dipindah"]
    tambahan = f" {geser} sesi persiapan digeser supaya tidak bentrok." if geser else ""
    return {"dipindah": geser, "id_berubah": hasil["id_berubah"], "pesan": pesan + tambahan}


def _bentrok(data, kecuali_id=None):
    hari_ini = waktu.hari_ini()
    jadwal = layanan_jadwal.jadwal_semester(layanan_jadwal.semester_aktif())
    if data["berulang"] == "sekali":
        mulai = selesai = data["tanggal"]
    else:
        mulai = max(hari_ini, data["berlaku_mulai"] or hari_ini)
        selesai = mulai + timedelta(days=6)
    lain = layanan_kegiatan.kemunculan_kegiatan(DEFAULT_USER_ID, mulai, selesai)
    return layanan_kegiatan.bentrok(data, jadwal, lain, kecuali_id)


@api_bp.route("/kegiatan")
def daftar_kegiatan():
    """Kegiatan rutin (mingguan) dan kegiatan sekali yang belum lewat."""
    hari_ini = waktu.hari_ini()
    semua = Kegiatan.query.filter_by(user_id=DEFAULT_USER_ID).order_by(Kegiatan.hari, Kegiatan.jam_mulai).all()
    rutin = [k for k in semua if k.berulang == "mingguan" and (k.berlaku_sampai is None or k.berlaku_sampai >= hari_ini)]
    sekali = sorted((k for k in semua if k.berulang == "sekali" and k.tanggal >= hari_ini),
                    key=lambda k: (k.tanggal, k.jam_mulai))
    return jsonify({"rutin": [layanan_kegiatan.ke_json(k) for k in rutin],
                    "sekali": [layanan_kegiatan.ke_json(k) for k in sekali]})


@api_bp.route("/kegiatan", methods=["POST"])
def tambah_kegiatan():
    """Menambah kegiatan. Bentrok dengan kuliah/kegiatan lain hanya diperingatkan, tetap disimpan."""
    try:
        data = layanan_kegiatan.validasi_kegiatan(request.get_json(silent=True) or {}, waktu.hari_ini())
    except layanan_kegiatan.KegiatanError as e:
        return jsonify({"error": str(e)}), 400
    bentrok = _bentrok(data)
    k = layanan_kegiatan.simpan_baru(data)
    db.session.commit()
    return jsonify({"ok": True, "kegiatan": layanan_kegiatan.ke_json(k), "bentrok": bentrok,
                    **_susun_dan_jelaskan(f"{k.judul} ditambahkan.")}), 201


@api_bp.route("/kegiatan/<int:id>", methods=["PATCH"])
def ubah_kegiatan(id):
    k = _kegiatan_atau_none(id)
    if k is None:
        return jsonify({"error": "Kegiatan tidak ditemukan."}), 404
    isian = {**layanan_kegiatan.ke_json(k), **(request.get_json(silent=True) or {})}
    try:
        data = layanan_kegiatan.validasi_kegiatan(isian, waktu.hari_ini())
    except layanan_kegiatan.KegiatanError as e:
        return jsonify({"error": str(e)}), 400
    bentrok = _bentrok(data, kecuali_id=k.id)
    layanan_kegiatan.terapkan(k, data)
    db.session.commit()
    return jsonify({"ok": True, "kegiatan": layanan_kegiatan.ke_json(k), "bentrok": bentrok,
                    **_susun_dan_jelaskan(f"{k.judul} disimpan.")})


@api_bp.route("/kegiatan/<int:id>", methods=["DELETE"])
def hapus_kegiatan(id):
    k = _kegiatan_atau_none(id)
    if k is None:
        return jsonify({"error": "Kegiatan tidak ditemukan."}), 404
    judul = k.judul
    layanan_kegiatan.hapus(k)
    db.session.commit()
    return jsonify({"ok": True, **_susun_dan_jelaskan(f"{judul} dihapus.")})


@api_bp.route("/kegiatan/<int:id>/libur", methods=["POST"])
def liburkan_kegiatan(id):
    """Meliburkan satu kemunculan kegiatan mingguan: {"tanggal": "YYYY-MM-DD"}."""
    k = _kegiatan_atau_none(id)
    if k is None:
        return jsonify({"error": "Kegiatan tidak ditemukan."}), 404
    try:
        tgl = layanan_kegiatan.baca_tanggal((request.get_json(silent=True) or {}).get("tanggal"), "Tanggal")
        if tgl < waktu.hari_ini():
            raise layanan_kegiatan.KegiatanError("Tanggal itu sudah lewat.")
        layanan_kegiatan.liburkan(k, tgl)
    except layanan_kegiatan.KegiatanError as e:
        return jsonify({"error": str(e)}), 400
    db.session.commit()
    hari = layanan_jadwal.NAMA_HARI[tgl.weekday()]
    return jsonify({"ok": True, "tanggal": tgl.isoformat(),
                    **_susun_dan_jelaskan(f"{k.judul} {hari}, {rencana.tgl_pendek(tgl, False)} diliburkan.")})


@api_bp.route("/kegiatan/<int:id>/kemunculan")
def kemunculan_satu_kegiatan(id):
    """Tanggal kemunculan sebuah kegiatan, untuk pilihan agenda (deadline di kegiatan)."""
    k = _kegiatan_atau_none(id)
    if k is None:
        return jsonify({"error": "Kegiatan tidak ditemukan."}), 404
    batal = {(b.kegiatan_id, b.tanggal) for b in k.batal}
    tanggal = layanan_kegiatan.tanggal_kemunculan(k, waktu.hari_ini(), batal=batal)
    return jsonify({"kemunculan": [{"tanggal": t.isoformat(), "teks": rencana.tgl_pendek(t)} for t in tanggal]})


@api_bp.route("/kegiatan/ekstrak", methods=["POST"])
def ekstrak_kegiatan():
    """Ketik cepat: {"teks": "rapat BEM kamis jam 7 malam di sekre"} -> isian form (belum disimpan)."""
    teks = str((request.get_json(silent=True) or {}).get("teks") or "").strip()
    if not teks:
        return jsonify({"error": "Tulis kegiatannya dulu."}), 400
    if len(teks) > 300:
        return jsonify({"error": "Teks terlalu panjang (maksimal 300 karakter)."}), 400
    isian = ekstraksi.ekstrak_kegiatan(teks, waktu.hari_ini())
    if isian is None:
        return jsonify({"error": ekstraksi.PESAN_KEGIATAN_GAGAL}), 422
    return jsonify({"isian": isian})


@api_bp.route("/kegiatan/ics", methods=["POST"])
def kegiatan_dari_ics():
    """Pratinjau impor .ics sebagai kegiatan: multipart berkas + kategori + tingkat."""
    berkas = request.files.get("berkas")
    if berkas is None or not (berkas.filename or "").lower().endswith(".ics"):
        return jsonify({"error": "Pilih file .ics dulu."}), 400
    kategori = request.form.get("kategori")
    tingkat = request.form.get("tingkat") or "normal"
    if kategori not in layanan_kegiatan.KATEGORI_KEGIATAN or tingkat not in layanan_kegiatan.TINGKAT:
        return jsonify({"error": "Pilih kategori dan tingkat beban untuk semua acara."}), 400
    baris, errors = layanan_kegiatan.parse_ics_kegiatan(berkas.read(), kategori, tingkat, waktu.hari_ini())
    if not baris:
        pesan = errors[0] if errors else "Tidak ada acara berjam di file itu."
        return jsonify({"error": pesan, "errors": errors}), 422
    return jsonify({"kegiatan": baris, "errors": errors})


@api_bp.route("/kegiatan/massal", methods=["POST"])
def simpan_kegiatan_massal():
    """Menyimpan baris pratinjau impor: {"kegiatan": [isian, ...]}. Semua divalidasi dulu."""
    daftar = (request.get_json(silent=True) or {}).get("kegiatan")
    if not isinstance(daftar, list) or not daftar or len(daftar) > 100:
        return jsonify({"error": "Daftar kegiatan kosong atau terlalu banyak (maksimal 100)."}), 400
    hari_ini, bersih = waktu.hari_ini(), []
    for i, isian in enumerate(daftar, 1):
        try:
            bersih.append(layanan_kegiatan.validasi_kegiatan(isian if isinstance(isian, dict) else {}, hari_ini))
        except layanan_kegiatan.KegiatanError as e:
            return jsonify({"error": f"Baris {i}: {e}"}), 400
    for data in bersih:
        layanan_kegiatan.simpan_baru(data)
    db.session.commit()
    return jsonify({"ok": True, "jumlah": len(bersih),
                    **_susun_dan_jelaskan(f"{len(bersih)} kegiatan diimpor.")}), 201


@api_bp.route("/kegiatan/bentrok", methods=["POST"])
def cek_bentrok_kegiatan():
    """Peringatan bentrok untuk isian dialog (belum disimpan): {"bentrok": ["Bentrok dengan ..."]}."""
    data = request.get_json(silent=True) or {}
    try:
        isian = layanan_kegiatan.validasi_kegiatan(data, waktu.hari_ini())
    except layanan_kegiatan.KegiatanError:
        return jsonify({"bentrok": []})
    kecuali = data.get("id") if type(data.get("id")) is int else None
    return jsonify({"bentrok": _bentrok(isian, kecuali_id=kecuali)})
