"""Halaman Rencana: jadwal kuliah, deadline, dan sesi persiapan dalam satu halaman.

Setiap perubahan jadwal atau deadline diikuti penyusunan ulang rencana.
"""

from datetime import datetime, timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from models import DEFAULT_USER_ID, Deadline, JadwalKuliah, Kegiatan, db
from routes.main import ValidasiError, ambil_angka, ambil_tanggal
from services import beban, estimasi, penjadwal, rencana, waktu
from services import draf as layanan_draf
from services import jadwal as layanan_jadwal
from services import kegiatan as layanan_kegiatan
from services.jadwal import NAMA_HARI

rencana_bp = Blueprint("rencana", __name__)


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def kabari_geser(hasil):
    """Toast "Rencana diperbarui, N sesi digeser." kalau penyusunan memindahkan sesi."""
    if hasil and hasil["dipindah"]:
        flash(penjadwal.pesan_dipindah(hasil["dipindah"]), "toast")
    return hasil


def susun_dan_kabari():
    return kabari_geser(penjadwal.susun_rencana())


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


BATAS_NAMA_JADWAL = 20


def _nama_jadwal(teks, wajib=True):
    nama = " ".join((teks or "").split())
    if not nama:
        if wajib:
            raise ValidasiError("Beri nama jadwalnya, misalnya Genap 2026/2027.")
        return None
    if len(nama) > BATAS_NAMA_JADWAL:
        raise ValidasiError(f"Nama jadwal maksimal {BATAS_NAMA_JADWAL} karakter.")
    return nama


def _tujuan_jadwal(form):
    """(nama_jadwal, ganti_isi) dari isian "Simpan ke".

    tujuan = "baru" (nama dari field semester) atau "ada:<nama>" (jadwal yang sudah ada).
    """
    tujuan = form.get("tujuan") or "baru"
    if tujuan.startswith("ada:"):
        nama = tujuan[4:] or None
        if nama not in layanan_jadwal.daftar_semester():
            raise ValidasiError("Jadwal tujuan tidak ditemukan.")
        return nama, form.get("ganti") == "1"
    nama = _nama_jadwal(form.get("semester"))
    if nama in layanan_jadwal.daftar_semester():
        raise ValidasiError(f"Jadwal \"{nama}\" sudah ada. Pilih di daftar \"Simpan ke\" atau pakai nama lain.")
    return nama, False


def _simpan_ke_jadwal(sesi, nama, ganti):
    """Menyimpan lalu memakai jadwal itu. Mengembalikan (ditambah, duplikat)."""
    simpan = layanan_jadwal.ganti_isi_jadwal if ganti else None
    ditambah, duplikat = simpan(nama, sesi) if simpan else layanan_jadwal.simpan_jadwal(sesi, nama)
    layanan_jadwal.aktifkan_jadwal(nama)
    susun_dan_kabari()
    return ditambah, duplikat


def validasi_jadwal_manual(form):
    try:
        return layanan_jadwal.validasi_sesi(
            {k: form.get(k) for k in ("matkul", "hari", "jam_mulai", "jam_selesai", "ruang")})
    except ValueError as e:
        pesan = str(e)
        raise ValidasiError(pesan[:1].upper() + pesan[1:] + ".")


def validasi_deadline(form, lama=None):
    """Isian dialog deadline. `lama` = deadline yang sedang diedit."""
    judul = (form.get("judul") or "").strip()
    if not judul:
        raise ValidasiError("Judul wajib diisi.")
    if len(judul) > 150:
        raise ValidasiError("Judul maksimal 150 karakter.")
    singkatan = " ".join((form.get("singkatan") or "").split()) or None
    if singkatan and len(singkatan) > 30:
        raise ValidasiError("Nama singkat maksimal 30 karakter.")
    jenis = form.get("jenis")
    if jenis not in estimasi.JENIS:
        raise ValidasiError("Pilih jenis deadline.")
    bobot = ambil_angka(form, "bobot", "Bobot", 1, 3, bulat=True, wajib=True)
    tempat = form.get("tempat")
    kategori = form.get("kategori") or "akademik"
    if kategori not in layanan_kegiatan.KATEGORI:
        raise ValidasiError("Pilih kategori deadline.")
    if tempat == "kelas" and kategori != "akademik":
        raise ValidasiError("Agenda di kelas hanya untuk deadline akademik.")
    data = {"judul": judul, "singkatan": singkatan, "jenis": jenis, "bobot": bobot, "tempat": tempat,
            "kategori": kategori, "kegiatan_id": None}

    if tempat == "kegiatan":
        id_teks = form.get("kegiatan_id") or ""
        item = (Kegiatan.query.filter_by(id=int(id_teks), user_id=DEFAULT_USER_ID).first()
                if id_teks.isdigit() else None)
        tanggal = ambil_tanggal(form, "kemunculan", "Tanggal kegiatan")
        try:
            batal = {(x.kegiatan_id, x.tanggal) for x in item.batal} if item else set()
            layanan_kegiatan.validasi_tempat_deadline(kategori, tempat, item, tanggal, batal)
        except layanan_kegiatan.KegiatanError as e:
            raise ValidasiError(str(e))
        data.update(jadwal_id=None, kegiatan_id=item.id, jam=item.jam_mulai, tanggal=tanggal)
    elif tempat == "kelas":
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
        raise ValidasiError("Pilih kapan: di kelas, di kegiatan, atau dikumpulkan.")

    if tanggal < waktu.hari_ini() and (lama is None or lama.tanggal != tanggal):
        raise ValidasiError("Tanggal deadline sudah lewat.")

    saran = estimasi.saran_estimasi(jenis, bobot)["saran"]
    data["estimasi_jam"] = estimasi.bulat_setengah(ambil_angka(
        form, "estimasi_jam", "Perkiraan waktu", estimasi.ESTIMASI_MIN, estimasi.ESTIMASI_MAKS, default=saran))
    if lama is not None:
        data["progres"] = ambil_angka(form, "progres", "Progres", 0, 100, bulat=True, default=lama.progres)
        data["prioritas"] = form.get("prioritas") == "1"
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
    """`dialog`: {"nama": "impor"|"deadline"|"jadwal", ...} untuk membuka lagi dialog yang gagal.

    Catatan efek samping: walaupun dipanggil dari GET, fungsi ini bisa menulis ke database lewat
    susun_harian_jika_perlu(). Itu disengaja: sekali sehari sesi yang sudah lewat tanpa dicentang
    ditandai "terlewat" dan waktunya dijadwalkan ulang, tanpa perlu cron atau proses latar.
    Pemuatan berikutnya di hari yang sama hanya membaca.
    """
    kabari_geser(penjadwal.susun_harian_jika_perlu())
    hari_ini = waktu.hari_ini()
    senin = _senin(minggu or request.values.get("minggu"))
    aktif = layanan_jadwal.semester_aktif()
    jadwal = layanan_jadwal.jadwal_semester(aktif)
    libur = rencana.libur_pengguna()

    kartu = [rencana.kartu_deadline(d, hari_ini, libur) for d in rencana.deadline_aktif_urut()]
    selesai = (Deadline.query.filter_by(user_id=DEFAULT_USER_ID, selesai=True)
               .order_by(Deadline.tanggal.desc()).limit(30).all())
    minggu_data = rencana.data_minggu(senin, jadwal)
    daftar_aktif = rencana.deadline_aktif_urut()
    banner = rencana.banner_kurang(daftar_aktif, kartu, jadwal, hari_ini, libur)

    indeks = (hari_ini - senin).days
    dipilih = indeks if 0 <= indeks < 7 else 0
    # ?pilih=YYYY-MM-DD (dari kartu hari di Beranda) membuka hari itu
    try:
        pilih = (datetime.strptime(request.args.get("pilih") or "", "%Y-%m-%d").date() - senin).days
        if 0 <= pilih < 7:
            dipilih = pilih
    except ValueError:
        pass
    akhir = senin + timedelta(days=6)
    semua_kegiatan = Kegiatan.query.filter_by(user_id=DEFAULT_USER_ID).order_by(Kegiatan.judul).all()
    pilihan_kegiatan = [k for k in semua_kegiatan
                        if (k.berulang == "mingguan" and (k.berlaku_sampai is None or k.berlaku_sampai >= hari_ini))
                        or (k.berulang == "sekali" and k.tanggal >= hari_ini)]
    return render_template(
        "rencana.html",
        kegiatan_json={k.id: layanan_kegiatan.ke_json(k) for k in semua_kegiatan},
        pilihan_kegiatan=pilihan_kegiatan,
        minggu=minggu_data,
        senin=senin,
        label_minggu=f"{rencana.tgl_pendek(senin, False)} – {rencana.tgl_pendek(akhir, False)} {akhir.year}",
        minggu_lalu=(senin - timedelta(days=7)).isoformat(),
        minggu_depan=(senin + timedelta(days=7)).isoformat(),
        minggu_ini=0 <= indeks < 7,
        dipilih=dipilih,
        kartu=kartu,
        kelompok=rencana.kelompok_deadline(kartu, hari_ini),
        selesai=[rencana.kartu_deadline(d, hari_ini, libur) for d in selesai],
        peringatan=rencana.peringatan(kartu, beban.prakiraan_beban(hari_ini, 3), hari_ini),
        banner_kurang=banner,
        jadwal=jadwal,
        semester_aktif=aktif,
        semua_semester=layanan_jadwal.daftar_semester(),
        jumlah_per_jadwal=layanan_jadwal.jumlah_per_semester(),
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
    """?draf=<id> (tombol "Ubah di web" dari bot) membuka dialog kegiatan/deadline yang terisi."""
    draf_id = request.args.get("draf", type=int)
    if draf_id is None:
        return render_rencana()
    isian = layanan_draf.isian_web(DEFAULT_USER_ID, draf_id, waktu.sekarang())
    if isian is None:
        flash("Draf dari Telegram sudah kedaluwarsa. Kirim ulang teksnya, atau isi di sini.", "error")
        return render_rencana()
    return render_rencana(dialog={"nama": "draf", "jenis": isian["nama"], "isi": isian["isi"]})


@rencana_bp.route("/rencana/susun", methods=["POST"])
def susun():
    hasil = susun_dan_kabari()
    if hasil["kurang"]:
        flash(f"Rencana disusun ulang. {len(hasil['kurang'])} deadline belum muat seluruhnya.", "error")
    else:
        flash("Rencana disusun ulang.", "sukses")
    return _kembali()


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
    _pesan_setelah_simpan(item, susun_dan_kabari())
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
    _pesan_setelah_simpan(item, susun_dan_kabari())
    return _kembali()


@rencana_bp.route("/rencana/deadline/<int:id>/selesai", methods=["POST"])
def deadline_selesai(id):
    """Tandai selesai / buka lagi. Saat ditandai selesai, `jam_nyata` (opsional) dari dialog
    "Total kira-kira berapa jam?" disimpan untuk koreksi estimasi berikutnya."""
    item = _deadline_atau_404(id)
    item.selesai = not item.selesai
    if item.selesai:
        item.prioritas = False
        try:
            jam = ambil_angka(request.form, "jam_nyata", "Total jam", 0.5, estimasi.ESTIMASI_MAKS)
        except ValidasiError:
            jam = None  # isian tidak wajar: dilewati, tidak membatalkan "selesai"
        item.jam_nyata = estimasi.bulat_setengah(jam) if jam is not None else None
    else:
        item.jam_nyata = None
    db.session.commit()
    susun_dan_kabari()
    flash(f"'{item.judul}' " + ("ditandai selesai." if item.selesai else "dibuka lagi."), "sukses")
    return _kembali()


@rencana_bp.route("/rencana/deadline/<int:id>/hapus", methods=["POST"])
def deadline_hapus(id):
    item = _deadline_atau_404(id)
    judul = item.judul
    db.session.delete(item)  # sesi persiapannya ikut terhapus
    db.session.commit()
    susun_dan_kabari()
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
            sesi = validasi_jadwal_manual(request.form)
            nama, _ = _tujuan_jadwal(request.form)
        except ValidasiError as e:
            flash(str(e), "error")
            return _gagal_impor("manual")
        ditambah, _ = _simpan_ke_jadwal([sesi], nama, False)
        flash("Jadwal ditambahkan." if ditambah else "Jadwal itu sudah ada.", "sukses" if ditambah else "error")
        return _kembali()

    if aksi == "impor":
        berkas = request.files.get("berkas")
        try:
            nama, ganti = _tujuan_jadwal(request.form)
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

        ditambah, duplikat = _simpan_ke_jadwal(sesi, nama, ganti)
        flash(f"Impor ke \"{nama or 'Tanpa nama'}\" selesai: {ditambah} sesi ditambahkan, "
              f"{duplikat} duplikat dilewati.", "sukses")
        return _kembali()

    if aksi == "pratinjau":
        # Simpan hasil pratinjau teks/foto KRS (sudah dicek dan diedit di tabel pratinjau)
        try:
            nama, ganti = _tujuan_jadwal(request.form)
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
        # Saat mengganti isi jadwal, baris yang gagal tidak boleh membuat jadwal lama hilang sebagian
        if not sesi or (ganti and errors):
            return _gagal_impor("foto")

        ditambah, duplikat = _simpan_ke_jadwal(sesi, nama, ganti)
        flash(f"Jadwal \"{nama or 'Tanpa nama'}\" disimpan: {ditambah} sesi ditambahkan, "
              f"{duplikat} duplikat dilewati.", "sukses")
        return _kembali()

    flash("Aksi tidak dikenal.", "error")
    return render_rencana(status=400)


@rencana_bp.route("/rencana/jadwal/<int:id>", methods=["POST"])
def jadwal_edit(id):
    item = _jadwal_atau_404(id)
    try:
        sesi = validasi_jadwal_manual(request.form)
    except ValidasiError as e:
        flash(str(e), "error")
        return render_rencana(status=400, dialog={"nama": "jadwal", "id": id, "form": request.form})

    for kolom, nilai in sesi.items():
        setattr(item, kolom, nilai)

    # Agenda di kelas mengikuti jam baru; kalau harinya pindah, tanggalnya perlu dicek pengguna
    perlu_cek = []
    for d in Deadline.query.filter_by(user_id=DEFAULT_USER_ID, jadwal_id=id, selesai=False):
        if d.tanggal.weekday() == item.hari:
            d.jam = item.jam_mulai
        else:
            perlu_cek.append(d.judul)
    db.session.commit()
    susun_dan_kabari()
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
    susun_dan_kabari()
    flash(f"Jadwal {keterangan} dihapus.", "sukses")
    return _kembali()


# ---------------------------------------------------------------------------
# Kelola jadwal bernama
# ---------------------------------------------------------------------------

def _jadwal_dari_form(kunci="nama"):
    """Nama jadwal yang sudah ada dari form ("" = tanpa nama), atau 404."""
    nama = request.form.get(kunci) or None
    if nama not in layanan_jadwal.daftar_semester():
        abort(404)
    return nama


@rencana_bp.route("/rencana/jadwal-aktif", methods=["POST"])
def jadwal_aktifkan():
    nama = _jadwal_dari_form()
    layanan_jadwal.aktifkan_jadwal(nama)
    susun_dan_kabari()
    flash(f"Sekarang memakai jadwal \"{nama or 'Tanpa nama'}\".", "sukses")
    return _kembali()


@rencana_bp.route("/rencana/jadwal-nama", methods=["POST"])
def jadwal_ganti_nama():
    lama = _jadwal_dari_form()
    try:
        baru = _nama_jadwal(request.form.get("baru"))
        if baru != lama and baru in layanan_jadwal.daftar_semester():
            raise ValidasiError(f"Sudah ada jadwal bernama \"{baru}\".")
    except ValidasiError as e:
        flash(str(e), "error")
        return render_rencana(status=400, dialog={"nama": "kelola"})
    layanan_jadwal.ganti_nama_jadwal(lama, baru)
    flash(f"Nama jadwal diubah menjadi \"{baru}\".", "sukses")
    return _kembali()


@rencana_bp.route("/rencana/jadwal-pisah", methods=["POST"])
def jadwal_pisah():
    """Memindahkan pertemuan yang dicentang ke jadwal baru."""
    daftar_id = [int(x) for x in request.form.getlist("id") if x.isdigit()]
    try:
        if not daftar_id:
            raise ValidasiError("Centang dulu mata kuliah yang mau dipisahkan.")
        baru = _nama_jadwal(request.form.get("baru"))
        if baru in layanan_jadwal.daftar_semester():
            raise ValidasiError(f"Sudah ada jadwal bernama \"{baru}\".")
    except ValidasiError as e:
        flash(str(e), "error")
        return render_rencana(status=400, dialog={"nama": "kelola"})
    jumlah = layanan_jadwal.pindahkan_baris(daftar_id, baru)
    layanan_jadwal.aktifkan_jadwal(baru)
    susun_dan_kabari()
    flash(f"{jumlah} pertemuan dipindah ke jadwal \"{baru}\", yang sekarang dipakai.", "sukses")
    return _kembali()


@rencana_bp.route("/rencana/jadwal-buang", methods=["POST"])
def jadwal_buang():
    nama = _jadwal_dari_form()
    jumlah = layanan_jadwal.hapus_satu_jadwal(nama)
    susun_dan_kabari()
    flash(f"Jadwal \"{nama or 'Tanpa nama'}\" ({jumlah} pertemuan) dihapus.", "sukses")
    return _kembali()

