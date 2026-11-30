"""Halaman Rencana: jadwal kuliah, deadline, dan sesi persiapan dalam satu halaman.

Setiap perubahan jadwal atau deadline diikuti penyusunan ulang rencana.
"""

from datetime import datetime, timedelta

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for

from models import DEFAULT_USER_ID, Deadline, JadwalKuliah, db
from routes.main import ValidasiError, ambil_angka, ambil_tanggal
from services import beban, estimasi, penjadwal, rencana, waktu
from services import jadwal as layanan_jadwal
from services.jadwal import NAMA_HARI

rencana_bp = Blueprint("rencana", __name__)


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _senin(teks):
    """Hari Senin dari minggu yang diminta (?minggu=YYYY-MM-DD); default minggu ini."""
    try:
        tanggal = datetime.strptime(teks or "", "%Y-%m-%d").date()
    except ValueError:
        tanggal = waktu.hari_ini()
    if not 2000 <= tanggal.year <= 2100:
        tanggal = waktu.hari_ini()
    return tanggal - timedelta(days=tanggal.weekday())


def _kembali():
    """Redirect ke Rencana, tetap di minggu yang sedang dilihat."""
    minggu = request.form.get("minggu") or None
    return redirect(url_for("rencana.halaman", minggu=minggu))


def _jadwal_atau_404(id):
    return JadwalKuliah.query.filter_by(id=id, user_id=DEFAULT_USER_ID).first_or_404()


def _deadline_atau_404(id):
    return Deadline.query.filter_by(id=id, user_id=DEFAULT_USER_ID).first_or_404()


def _ambil_semester(form):
    semester = (form.get("semester") or "").strip() or None
    if semester and len(semester) > 20:
        raise ValidasiError("Semester maksimal 20 karakter.")
    return semester


def validasi_jadwal_manual(form):
    try:
        sesi = layanan_jadwal.validasi_sesi(
            {k: form.get(k) for k in ("matkul", "hari", "jam_mulai", "jam_selesai", "ruang")})
    except ValueError as e:
        pesan = str(e)
        raise ValidasiError(pesan[:1].upper() + pesan[1:] + ".")
    return sesi, _ambil_semester(form)


def validasi_deadline(form, lama=None):
    """Isian dialog deadline. `lama` = deadline yang sedang diedit."""
    judul = (form.get("judul") or "").strip()
    if not judul:
        raise ValidasiError("Judul wajib diisi.")
    if len(judul) > 150:
        raise ValidasiError("Judul maksimal 150 karakter.")
    jenis = form.get("jenis")
    if jenis not in estimasi.JENIS:
        raise ValidasiError("Pilih jenis deadline.")
    bobot = ambil_angka(form, "bobot", "Bobot", 1, 3, bulat=True, wajib=True)
    tempat = form.get("tempat")
    data = {"judul": judul, "jenis": jenis, "bobot": bobot, "tempat": tempat}

    if tempat == "kelas":
        id_teks = form.get("jadwal_id") or ""
        item = (JadwalKuliah.query.filter_by(id=int(id_teks), user_id=DEFAULT_USER_ID).first()
                if id_teks.isdigit() else None)
        if item is None:
            raise ValidasiError("Pilih mata kuliah.")
        tanggal = ambil_tanggal(form, "pertemuan", "Pertemuan")
        if tanggal.weekday() != item.hari:
            raise ValidasiError(f"{item.matkul} ada di hari {NAMA_HARI[item.hari]}, "
                                "pilih tanggal pertemuan yang sesuai.")
        data.update(jadwal_id=item.id, jam=item.jam_mulai, tanggal=tanggal)
    elif tempat == "kumpul":
        tanggal = ambil_tanggal(form, "tanggal", "Tanggal")
        try:
            jam = datetime.strptime((form.get("jam") or "23:59").strip(), "%H:%M").time()
        except ValueError:
            raise ValidasiError("Jam tenggat harus berformat JJ:MM.")
        data.update(jadwal_id=None, jam=jam, tanggal=tanggal)
    else:
        raise ValidasiError("Pilih kapan: terjadi di kelas atau dikumpulkan.")

    if tanggal < waktu.hari_ini() and (lama is None or lama.tanggal != tanggal):
        raise ValidasiError("Tanggal deadline sudah lewat.")

    saran = estimasi.saran_estimasi(jenis, bobot)["saran"]
    data["estimasi_jam"] = estimasi.bulat_setengah(ambil_angka(
        form, "estimasi_jam", "Perkiraan waktu", estimasi.ESTIMASI_MIN, estimasi.ESTIMASI_MAKS, default=saran))
    if lama is not None:
        data["progres"] = ambil_angka(form, "progres", "Progres", 0, 100, bulat=True, default=lama.progres)
    return data


def _terapkan_edit(item, data):
    terpakai = estimasi.menit_terpakai(item)
    # Estimasi diubah sementara progres masih otomatis: hitung ulang persennya,
    # supaya estimasi baru benar-benar dipakai
    otomatis = terpakai > 0 and item.progres == estimasi.progres_otomatis(item.estimasi_jam, terpakai)
    if otomatis and data["progres"] == item.progres and data["estimasi_jam"] != item.estimasi_jam:
        data["progres"] = estimasi.progres_otomatis(data["estimasi_jam"], terpakai)
    for kolom, nilai in data.items():
        setattr(item, kolom, nilai)


# ---------------------------------------------------------------------------
# Halaman
# ---------------------------------------------------------------------------

def render_rencana(minggu=None, status=200, dialog=None):
    """`dialog`: {"nama": "impor"|"deadline"|"jadwal", ...} untuk membuka lagi dialog yang gagal."""
    penjadwal.susun_harian_jika_perlu()
    hari_ini = waktu.hari_ini()
    senin = _senin(minggu or request.values.get("minggu"))
    aktif = layanan_jadwal.semester_aktif()
    jadwal = layanan_jadwal.jadwal_semester(aktif)
    libur = rencana.libur_pengguna()

    kartu = [rencana.kartu_deadline(d, hari_ini, libur) for d in rencana.deadline_aktif_urut()]
    selesai = (Deadline.query.filter_by(user_id=DEFAULT_USER_ID, selesai=True)
               .order_by(Deadline.tanggal.desc()).limit(30).all())
    minggu_data = rencana.data_minggu(senin, jadwal)

    indeks = (hari_ini - senin).days
    dipilih = indeks if 0 <= indeks < 7 else 0
    akhir = senin + timedelta(days=6)
    return render_template(
        "rencana.html",
        minggu=minggu_data,
        senin=senin,
        label_minggu=f"{rencana.tgl_pendek(senin, False)} – {rencana.tgl_pendek(akhir, False)} {akhir.year}",
        minggu_lalu=(senin - timedelta(days=7)).isoformat(),
        minggu_depan=(senin + timedelta(days=7)).isoformat(),
        minggu_ini=0 <= indeks < 7,
        dipilih=dipilih,
        kartu=kartu,
        selesai=[rencana.kartu_deadline(d, hari_ini, libur) for d in selesai],
        peringatan=rencana.peringatan(kartu, beban.prakiraan_beban(hari_ini, 3), hari_ini),
        jadwal=jadwal,
        semester_aktif=aktif,
        semua_semester=layanan_jadwal.daftar_semester(),
        jenis=estimasi.JENIS,
        nama_hari=NAMA_HARI,
        hari_ini=hari_ini,
        dialog=dialog,
    ), status


@rencana_bp.route("/jadwal")
@rencana_bp.route("/deadline")
def lama():
    """Alamat lama, dialihkan ke halaman Rencana."""
    return redirect(url_for("rencana.halaman"))


@rencana_bp.route("/rencana")
def halaman():
    return render_rencana()


@rencana_bp.route("/rencana/susun", methods=["POST"])
def susun():
    hasil = penjadwal.susun_rencana()
    if hasil["kurang"]:
        flash(f"Rencana disusun ulang. {len(hasil['kurang'])} deadline belum muat seluruhnya.", "error")
    else:
        flash("Rencana disusun ulang.", "sukses")
    return _kembali()


@rencana_bp.route("/rencana/ekspor.ics")
def ekspor():
    return Response(rencana.ekspor_ics(), mimetype="text/calendar",
                    headers={"Content-Disposition": "attachment; filename=rencana-prakira.ics"})


# ---------------------------------------------------------------------------
# Deadline
# ---------------------------------------------------------------------------

def _pesan_setelah_simpan(item, hasil):
    kurang = next((k for k in hasil["kurang"] if k["deadline_id"] == item.id), None)
    jumlah = sum(1 for s in hasil["sesi"] if s["deadline_id"] == item.id)
    if kurang:
        flash(f"{item.judul} disimpan, tapi masih kurang {estimasi.angka(kurang['kurang_jam'])} jam "
              "sebelum tenggat.", "error")
    elif jumlah:
        flash(f"{item.judul} disimpan, {jumlah} sesi persiapan disusun.", "sukses")
    else:
        flash(f"{item.judul} disimpan.", "sukses")


@rencana_bp.route("/rencana/deadline", methods=["POST"])
def deadline_tambah():
    try:
        data = validasi_deadline(request.form)
    except ValidasiError as e:
        flash(str(e), "error")
        return render_rencana(status=400, dialog={"nama": "deadline", "id": None, "form": request.form})
    item = Deadline(user_id=DEFAULT_USER_ID, **data)
    db.session.add(item)
    db.session.commit()
    _pesan_setelah_simpan(item, penjadwal.susun_rencana())
    return _kembali()


@rencana_bp.route("/rencana/deadline/<int:id>", methods=["POST"])
def deadline_edit(id):
    item = _deadline_atau_404(id)
    try:
        data = validasi_deadline(request.form, lama=item)
    except ValidasiError as e:
        flash(str(e), "error")
        return render_rencana(status=400, dialog={"nama": "deadline", "id": id, "form": request.form})
    _terapkan_edit(item, data)
    db.session.commit()
    _pesan_setelah_simpan(item, penjadwal.susun_rencana())
    return _kembali()


@rencana_bp.route("/rencana/deadline/<int:id>/selesai", methods=["POST"])
def deadline_selesai(id):
    item = _deadline_atau_404(id)
    item.selesai = not item.selesai
    db.session.commit()
    penjadwal.susun_rencana()
    flash(f"'{item.judul}' " + ("ditandai selesai." if item.selesai else "dibuka lagi."), "sukses")
    return _kembali()


@rencana_bp.route("/rencana/deadline/<int:id>/hapus", methods=["POST"])
def deadline_hapus(id):
    item = _deadline_atau_404(id)
    judul = item.judul
    db.session.delete(item)  # sesi persiapannya ikut terhapus
    db.session.commit()
    penjadwal.susun_rencana()
    flash(f"Deadline '{judul}' dihapus.", "sukses")
    return _kembali()


# ---------------------------------------------------------------------------
# Jadwal kuliah
# ---------------------------------------------------------------------------

def _gagal_impor(tab):
    return render_rencana(status=400, dialog={"nama": "impor", "tab": tab, "form": request.form})


@rencana_bp.route("/rencana", methods=["POST"])
def impor():
    aksi = request.form.get("aksi")

    if aksi == "manual":
        try:
            sesi, semester = validasi_jadwal_manual(request.form)
        except ValidasiError as e:
            flash(str(e), "error")
            return _gagal_impor("manual")
        ditambah, _ = layanan_jadwal.simpan_jadwal([sesi], semester)
        penjadwal.susun_rencana()
        flash("Jadwal ditambahkan." if ditambah else "Jadwal itu sudah ada.", "sukses" if ditambah else "error")
        return _kembali()

    if aksi == "impor":
        berkas = request.files.get("berkas")
        try:
            semester = _ambil_semester(request.form)
            if not berkas or not berkas.filename:
                raise ValidasiError("Pilih file jadwal dulu (.csv, .xlsx, atau .ics).")
        except ValidasiError as e:
            flash(str(e), "error")
            return _gagal_impor("file")

        sesi, errors = layanan_jadwal.parse_file(berkas.read(), berkas.filename)
        for pesan in errors[:10]:  # maksimal 10 error supaya tidak membanjiri halaman
            flash(pesan, "error")
        if len(errors) > 10:
            flash(f"... dan {len(errors) - 10} error lainnya.", "error")
        if not sesi:
            flash("Tidak ada jadwal yang bisa diimpor dari file itu.", "error")
            return _gagal_impor("file")

        ditambah, duplikat = layanan_jadwal.simpan_jadwal(sesi, semester)
        penjadwal.susun_rencana()
        flash(f"Impor selesai: {ditambah} sesi ditambahkan, {duplikat} duplikat dilewati.", "sukses")
        return _kembali()

    if aksi == "pratinjau":
        # Simpan hasil pratinjau teks/foto KRS (sudah dicek dan diedit di tabel pratinjau)
        try:
            semester = _ambil_semester(request.form)
        except ValidasiError as e:
            flash(str(e), "error")
            return _gagal_impor("foto")

        kolom = ["matkul", "hari", "jam_mulai", "jam_selesai", "ruang"]
        nilai = {k: request.form.getlist(k) for k in kolom}
        jumlah = len(nilai["matkul"])
        if jumlah == 0 or any(len(v) != jumlah for v in nilai.values()):
            flash("Tidak ada jadwal dari pratinjau yang bisa disimpan.", "error")
            return _gagal_impor("foto")

        sesi, errors = [], []
        for i in range(jumlah):
            try:
                sesi.append(layanan_jadwal.validasi_sesi({k: nilai[k][i] for k in kolom}))
            except ValueError as e:
                errors.append(f"Baris {i + 1} ({nilai['matkul'][i] or 'tanpa nama'}): {e}")
        for pesan in errors:
            flash(pesan, "error")
        if not sesi:
            return _gagal_impor("foto")

        ditambah, duplikat = layanan_jadwal.simpan_jadwal(sesi, semester)
        penjadwal.susun_rencana()
        flash(f"Jadwal disimpan: {ditambah} sesi ditambahkan, {duplikat} duplikat dilewati.", "sukses")
        return _kembali()

    flash("Aksi tidak dikenal.", "error")
    return render_rencana(status=400)


@rencana_bp.route("/rencana/jadwal/<int:id>", methods=["POST"])
def jadwal_edit(id):
    item = _jadwal_atau_404(id)
    try:
        sesi, semester = validasi_jadwal_manual(request.form)
    except ValidasiError as e:
        flash(str(e), "error")
        return render_rencana(status=400, dialog={"nama": "jadwal", "id": id, "form": request.form})

    for kolom, nilai in sesi.items():
        setattr(item, kolom, nilai)
    item.semester = semester

    # Agenda di kelas mengikuti jam baru; kalau harinya pindah, tanggalnya perlu dicek pengguna
    perlu_cek = []
    for d in Deadline.query.filter_by(user_id=DEFAULT_USER_ID, jadwal_id=id, selesai=False):
        if d.tanggal.weekday() == item.hari:
            d.jam = item.jam_mulai
        else:
            perlu_cek.append(d.judul)
    db.session.commit()
    penjadwal.susun_rencana()
    flash("Jadwal diperbarui.", "sukses")
    if perlu_cek:
        flash("Hari kuliahnya berubah, cek lagi tanggal: " + ", ".join(perlu_cek) + ".", "error")
    return _kembali()


@rencana_bp.route("/rencana/jadwal/<int:id>/hapus", methods=["POST"])
def jadwal_hapus(id):
    item = _jadwal_atau_404(id)
    keterangan = f"{item.matkul} ({NAMA_HARI[item.hari]})"
    for d in Deadline.query.filter_by(user_id=DEFAULT_USER_ID, jadwal_id=id):
        d.jadwal_id = None  # deadline tetap ada di tanggal dan jam yang sama
    db.session.delete(item)
    db.session.commit()
    penjadwal.susun_rencana()
    flash(f"Jadwal {keterangan} dihapus.", "sukses")
    return _kembali()
