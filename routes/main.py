"""Route halaman utama: dashboard, chat, riwayat, jadwal, deadline, insight, wrapped.

Riwayat (catatan harian) dan Deadline sudah lengkap CRUD-nya.
Halaman lain masih HTML polos dan diisi fiturnya di tahap berikutnya.
"""

from datetime import date, datetime, timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from models import DEFAULT_USER_ID, CatatanHarian, ChatHistory, Deadline, JadwalKuliah, Profil, Wrapped, db
from services import clustering, prediksi
from services import insight as layanan_insight  # nama 'insight' dipakai fungsi halaman /insight
from services import jadwal as layanan_jadwal
from services.jadwal import NAMA_HARI

main_bp = Blueprint("main", __name__)


class ValidasiError(ValueError):
    """Error validasi input form; pesannya ditampilkan ke user."""


# ---------------------------------------------------------------------------
# Helper validasi
# ---------------------------------------------------------------------------

def ambil_tanggal(form, nama, label):
    teks = (form.get(nama) or "").strip()
    if not teks:
        raise ValidasiError(f"{label} wajib diisi.")
    try:
        return datetime.strptime(teks, "%Y-%m-%d").date()
    except ValueError:
        raise ValidasiError(f"{label} tidak valid.")


def ambil_angka(form, nama, label, bawah, atas, bulat=False, wajib=False, default=None):
    """Membaca angka dari form dan memastikan berada di rentang [bawah, atas]."""
    teks = (form.get(nama) or "").strip().replace(",", ".")
    if teks == "":
        if wajib:
            raise ValidasiError(f"{label} wajib diisi.")
        return default
    try:
        nilai = float(teks)
    except ValueError:
        raise ValidasiError(f"{label} harus berupa angka.")
    if bulat:
        if not nilai.is_integer():
            raise ValidasiError(f"{label} harus bilangan bulat.")
        nilai = int(nilai)
    if not bawah <= nilai <= atas:
        raise ValidasiError(f"{label} harus di antara {bawah} dan {atas}.")
    return nilai


def validasi_catatan(form):
    """Validasi form catatan harian sesuai aturan dokumen."""
    return {
        "tanggal": ambil_tanggal(form, "tanggal", "Tanggal"),
        "tidur": ambil_angka(form, "tidur", "Tidur", 0, 24),
        "air": ambil_angka(form, "air", "Air", 0, 30, bulat=True, default=0),
        "olahraga": ambil_angka(form, "olahraga", "Olahraga", 0, 600, bulat=True, default=0),
        "stres": ambil_angka(form, "stres", "Stres", 1, 10, bulat=True),
    }


def validasi_deadline(form):
    judul = (form.get("judul") or "").strip()
    if not judul:
        raise ValidasiError("Judul wajib diisi.")
    if len(judul) > 150:
        raise ValidasiError("Judul maksimal 150 karakter.")
    return {
        "judul": judul,
        "tanggal": ambil_tanggal(form, "tanggal", "Tanggal"),
        "bobot": ambil_angka(form, "bobot", "Bobot", 1, 3, bulat=True, wajib=True),
    }


# ---------------------------------------------------------------------------
# Halaman
# ---------------------------------------------------------------------------

@main_bp.route("/")
def dashboard():
    # Beranda: prakiraan 7 hari, check-in, ringkasan hari ini, satu grafik tren.
    # Pola hari dan simulator regresi ada di halaman Insight.
    prakiraan = prediksi.prakiraan_7_hari()
    profil = db.session.get(Profil, DEFAULT_USER_ID)
    return render_template(
        "dashboard.html",
        nama=profil.nama if profil else "Mahasiswa",
        data=layanan_insight.data_dashboard(7),
        prakiraan=prakiraan,
        peringatan=prediksi.peringatan_dini(prakiraan=prakiraan) if prakiraan.get("cukup") else [],
    )


@main_bp.route("/chat")
def chat():
    # 50 pesan terakhir (web dan Telegram), ditampilkan dari yang terlama
    riwayat = (
        ChatHistory.query.filter_by(user_id=DEFAULT_USER_ID)
        .order_by(ChatHistory.waktu.desc(), ChatHistory.id.desc())
        .limit(50)
        .all()
    )
    hari_ini = date.today()

    def label_tanggal(t):
        if t == hari_ini:
            return "Hari ini"
        if t == hari_ini - timedelta(days=1):
            return "Kemarin"
        return f"{NAMA_HARI[t.weekday()]}, {t.day} {layanan_insight.NAMA_BULAN[t.month - 1][:3]}"

    pesan = [
        {"pesan": c.pesan, "balasan": c.balasan, "jam": c.waktu.strftime("%H.%M"),
         "telegram": c.sumber == "telegram", "tanggal": label_tanggal(c.waktu.date())}
        for c in reversed(riwayat)
    ]
    return render_template("chat.html", riwayat=pesan)


# ---------------------------------------------------------------------------
# Jadwal kuliah: input manual, impor CSV/Excel/.ics, edit, hapus
# ---------------------------------------------------------------------------

def _jadwal_atau_404(id):
    return JadwalKuliah.query.filter_by(id=id, user_id=DEFAULT_USER_ID).first_or_404()


def _ambil_semester(form):
    semester = (form.get("semester") or "").strip() or None
    if semester and len(semester) > 20:
        raise ValidasiError("Semester maksimal 20 karakter.")
    return semester


def validasi_jadwal_manual(form):
    try:
        sesi = layanan_jadwal.validasi_sesi({
            "matkul": form.get("matkul"),
            "hari": form.get("hari"),
            "jam_mulai": form.get("jam_mulai"),
            "jam_selesai": form.get("jam_selesai"),
            "ruang": form.get("ruang"),
        })
    except ValueError as e:
        pesan = str(e)
        raise ValidasiError(pesan[:1].upper() + pesan[1:] + ".")
    return sesi, _ambil_semester(form)


MENIT_PER_BARIS = 30  # satu baris grid jadwal = 30 menit


def _susun_grid_minggu(daftar):
    """Data tampilan grid mingguan: hari yang ditampilkan, rentang jam, dan posisi tiap blok kuliah."""
    hari_tampil = list(range(5))  # Senin-Jumat selalu tampil, Sabtu hanya jika ada kuliah
    if any(j.hari == 5 for j in daftar):
        hari_tampil.append(5)

    menit = lambda t: t.hour * 60 + t.minute  # noqa: E731
    jam_awal = min([7] + [j.jam_mulai.hour for j in daftar])
    jam_akhir = max([17] + [-(-menit(j.jam_selesai) // 60) for j in daftar])  # dibulatkan ke atas

    # Warna konsisten per mata kuliah (4 warna bergantian)
    urutan_matkul = list(dict.fromkeys(j.matkul for j in sorted(daftar, key=lambda j: (j.hari, j.jam_mulai))))
    warna = {m: i % 4 for i, m in enumerate(urutan_matkul)}

    hari = []
    for h in hari_tampil:
        sesi = sorted((j for j in daftar if j.hari == h), key=lambda j: j.jam_mulai)
        blok = [{
            "id": j.id, "matkul": j.matkul, "ruang": j.ruang, "warna": warna[j.matkul],
            "mulai": j.jam_mulai.strftime("%H.%M"), "selesai": j.jam_selesai.strftime("%H.%M"),
            "pagi": j.jam_mulai < layanan_jadwal.BATAS_KULIAH_PAGI,
            # +2: baris 1 adalah kepala hari
            "baris": (menit(j.jam_mulai) - jam_awal * 60) // MENIT_PER_BARIS + 2,
            "rentang": max(1, -(-(menit(j.jam_selesai) - menit(j.jam_mulai)) // MENIT_PER_BARIS)),
        } for j in sesi]
        beban = layanan_jadwal.hitung_beban_dari_sesi(sesi)
        hari.append({"indeks": h, "nama": NAMA_HARI[h], "blok": blok, "jam_kuliah": beban["jam_kuliah"]})

    return {
        "hari": hari,
        "jam": list(range(jam_awal, jam_akhir)),
        "jumlah_baris": (jam_akhir - jam_awal) * 60 // MENIT_PER_BARIS,
        "baris_per_jam": 60 // MENIT_PER_BARIS,
    }


def _render_jadwal(form=None, status=200):
    # Halaman bisa menampilkan semester lain lewat ?semester=...; default semester aktif
    aktif = layanan_jadwal.semester_aktif()
    semua_semester = layanan_jadwal.daftar_semester()
    dipilih = request.args.get("semester", aktif)
    if dipilih not in semua_semester:
        dipilih = aktif
    daftar = layanan_jadwal.jadwal_semester(dipilih)
    hari_ini = date.today()
    deadline_dekat = (
        Deadline.query.filter(Deadline.user_id == DEFAULT_USER_ID, Deadline.selesai.is_(False),
                              Deadline.tanggal >= hari_ini)
        .order_by(Deadline.tanggal)
        .limit(4)
        .all()
    )
    # Dialog impor dibuka lagi (di tab yang sama) jika kiriman form gagal validasi
    aksi_gagal = request.form.get("aksi") if request.method == "POST" and status >= 400 else None
    return (
        render_template(
            "jadwal.html",
            daftar=daftar,
            grid=_susun_grid_minggu(daftar),
            hari_ini=hari_ini,
            deadline_dekat=deadline_dekat,
            semester_dipilih=dipilih,
            semester_aktif=aktif,
            semua_semester=semua_semester,
            form=form or {"semester": aktif or ""},
            aksi_gagal=aksi_gagal,
            nama_hari=NAMA_HARI,
            nama_bulan=layanan_insight.NAMA_BULAN,
        ),
        status,
    )


@main_bp.route("/jadwal", methods=["GET", "POST"])
def jadwal():
    if request.method == "GET":
        return _render_jadwal()

    aksi = request.form.get("aksi")

    if aksi == "manual":
        try:
            sesi, semester = validasi_jadwal_manual(request.form)
        except ValidasiError as e:
            flash(str(e), "error")
            return _render_jadwal(form=request.form, status=400)
        ditambah, _ = layanan_jadwal.simpan_jadwal([sesi], semester)
        flash("Jadwal ditambahkan." if ditambah else "Jadwal itu sudah ada.", "sukses" if ditambah else "error")
        return redirect(url_for("main.jadwal"))

    if aksi == "impor":
        berkas = request.files.get("berkas")
        try:
            semester = _ambil_semester(request.form)
            if not berkas or not berkas.filename:
                raise ValidasiError("Pilih file jadwal dulu (.csv, .xlsx, atau .ics).")
        except ValidasiError as e:
            flash(str(e), "error")
            return _render_jadwal(status=400)

        sesi, errors = layanan_jadwal.parse_file(berkas.read(), berkas.filename)
        for pesan in errors[:10]:  # tampilkan maksimal 10 error supaya tidak membanjiri halaman
            flash(pesan, "error")
        if len(errors) > 10:
            flash(f"... dan {len(errors) - 10} error lainnya.", "error")
        if not sesi:
            flash("Tidak ada jadwal yang bisa diimpor dari file itu.", "error")
            return _render_jadwal(status=400)

        ditambah, duplikat = layanan_jadwal.simpan_jadwal(sesi, semester)
        flash(f"Impor selesai: {ditambah} sesi ditambahkan, {duplikat} duplikat dilewati.", "sukses")
        return redirect(url_for("main.jadwal"))

    if aksi == "krs":
        # Simpan hasil pratinjau teks KRS (sudah dicek/diedit user di tabel pratinjau)
        try:
            semester = _ambil_semester(request.form)
        except ValidasiError as e:
            flash(str(e), "error")
            return _render_jadwal(status=400)

        kolom = ["matkul", "hari", "jam_mulai", "jam_selesai", "ruang"]
        nilai = {k: request.form.getlist(k) for k in kolom}
        jumlah = len(nilai["matkul"])
        if jumlah == 0 or any(len(v) != jumlah for v in nilai.values()):
            flash("Tidak ada jadwal dari pratinjau yang bisa disimpan.", "error")
            return _render_jadwal(status=400)

        sesi, errors = [], []
        for i in range(jumlah):
            try:
                sesi.append(layanan_jadwal.validasi_sesi({k: nilai[k][i] for k in kolom}))
            except ValueError as e:
                errors.append(f"Baris {i + 1} ({nilai['matkul'][i] or 'tanpa nama'}): {e}")
        for pesan in errors:
            flash(pesan, "error")
        if not sesi:
            return _render_jadwal(status=400)

        ditambah, duplikat = layanan_jadwal.simpan_jadwal(sesi, semester)
        flash(f"Jadwal dari KRS disimpan: {ditambah} sesi ditambahkan, {duplikat} duplikat dilewati.", "sukses")
        return redirect(url_for("main.jadwal"))

    flash("Aksi tidak dikenal.", "error")
    return _render_jadwal(status=400)


@main_bp.route("/jadwal/<int:id>/edit", methods=["GET", "POST"])
def jadwal_edit(id):
    item = _jadwal_atau_404(id)
    if request.method == "POST":
        try:
            sesi, semester = validasi_jadwal_manual(request.form)
        except ValidasiError as e:
            flash(str(e), "error")
            return render_template("jadwal_form.html", form=request.form, item=item, nama_hari=NAMA_HARI), 400

        for kolom, nilai in sesi.items():
            setattr(item, kolom, nilai)
        item.semester = semester
        db.session.commit()
        flash("Jadwal diperbarui.", "sukses")
        return redirect(url_for("main.jadwal", semester=item.semester))

    form = {
        "matkul": item.matkul,
        "hari": str(item.hari),
        "jam_mulai": item.jam_mulai.strftime("%H:%M"),
        "jam_selesai": item.jam_selesai.strftime("%H:%M"),
        "ruang": item.ruang or "",
        "semester": item.semester or "",
    }
    return render_template("jadwal_form.html", form=form, item=item, nama_hari=NAMA_HARI)


@main_bp.route("/jadwal/<int:id>/hapus", methods=["POST"])
def jadwal_hapus(id):
    item = _jadwal_atau_404(id)
    semester = item.semester
    db.session.delete(item)
    db.session.commit()
    flash(f"Jadwal {item.matkul} ({NAMA_HARI[item.hari]}) dihapus.", "sukses")
    return redirect(url_for("main.jadwal", semester=semester))


@main_bp.route("/insight")
def insight():
    # Kartu rekap hanya menampilkan Wrapped yang sudah ada (tidak memanggil LLM di sini)
    wrapped_terbaru = (
        Wrapped.query.filter_by(user_id=DEFAULT_USER_ID).order_by(Wrapped.minggu_mulai.desc()).first()
    )
    return render_template(
        "insight.html",
        pemicu=layanan_insight.statistik_pemicu(),
        sweet=layanan_insight.sweet_spot(),
        cluster=clustering.analisis_cluster(dengan_evaluasi=False),
        regresi=prediksi.analisis_regresi(),  # simulator what-if (dipindah dari Beranda)
        wrapped=layanan_insight.wrapped_ke_dict(wrapped_terbaru) if wrapped_terbaru else None,
    )


@main_bp.route("/wrapped")
def wrapped():
    # Wrapped minggu lalu dibuat otomatis jika belum ada (bot juga membuatnya tiap Minggu malam)
    terbaru = layanan_insight.wrapped_minggu_lalu()
    arsip = (
        Wrapped.query.filter_by(user_id=DEFAULT_USER_ID)
        .order_by(Wrapped.minggu_mulai.desc())
        .all()
    )
    dipilih = request.args.get("minggu")
    if dipilih:
        terpilih = next((w for w in arsip if w.minggu_mulai.isoformat() == dipilih), None)
        if terpilih is None:
            abort(404)
        terbaru = terpilih
    data = layanan_insight.wrapped_ke_dict(terbaru) if terbaru else None
    # "Cuaca" minggu itu dari rata-rata stres, untuk ikon di kartu Wrapped
    cuaca = None
    if data and data["statistik"].get("rata_stres") is not None:
        cuaca = prediksi.kategori_cuaca(data["statistik"]["rata_stres"])
    return render_template(
        "wrapped.html",
        wrapped=data,
        cuaca=cuaca,
        arsip=arsip,
        nama_bulan=layanan_insight.NAMA_BULAN,
    )


# ---------------------------------------------------------------------------
# Riwayat catatan harian (CRUD)
# ---------------------------------------------------------------------------

def _catatan_atau_404(id):
    return CatatanHarian.query.filter_by(id=id, user_id=DEFAULT_USER_ID).first_or_404()


def _tanggal_sudah_dipakai(tanggal, kecuali_id=None):
    query = CatatanHarian.query.filter_by(user_id=DEFAULT_USER_ID, tanggal=tanggal)
    if kecuali_id is not None:
        query = query.filter(CatatanHarian.id != kecuali_id)
    return query.first() is not None


@main_bp.route("/riwayat")
def riwayat():
    daftar = (
        CatatanHarian.query.filter_by(user_id=DEFAULT_USER_ID)
        .order_by(CatatanHarian.tanggal.desc())
        .all()
    )
    return render_template("riwayat.html", daftar=daftar)


@main_bp.route("/riwayat/tambah", methods=["GET", "POST"])
def riwayat_tambah():
    if request.method == "POST":
        try:
            data = validasi_catatan(request.form)
            if _tanggal_sudah_dipakai(data["tanggal"]):
                raise ValidasiError("Catatan untuk tanggal itu sudah ada. Edit catatan yang lama saja.")
        except ValidasiError as e:
            flash(str(e), "error")
            return render_template("riwayat_form.html", form=request.form, catatan=None), 400

        db.session.add(CatatanHarian(user_id=DEFAULT_USER_ID, **data))
        db.session.commit()
        flash("Catatan tersimpan.", "sukses")
        return redirect(url_for("main.riwayat"))

    form = {"tanggal": date.today().isoformat()}
    return render_template("riwayat_form.html", form=form, catatan=None)


@main_bp.route("/riwayat/<int:id>/edit", methods=["GET", "POST"])
def riwayat_edit(id):
    catatan = _catatan_atau_404(id)
    if request.method == "POST":
        try:
            data = validasi_catatan(request.form)
            if _tanggal_sudah_dipakai(data["tanggal"], kecuali_id=catatan.id):
                raise ValidasiError("Sudah ada catatan lain di tanggal itu.")
        except ValidasiError as e:
            flash(str(e), "error")
            return render_template("riwayat_form.html", form=request.form, catatan=catatan), 400

        for kolom, nilai in data.items():
            setattr(catatan, kolom, nilai)
        db.session.commit()
        flash("Catatan diperbarui.", "sukses")
        return redirect(url_for("main.riwayat"))

    form = {
        "tanggal": catatan.tanggal.isoformat(),
        "tidur": "" if catatan.tidur is None else catatan.tidur,
        "air": catatan.air,
        "olahraga": catatan.olahraga,
        "stres": "" if catatan.stres is None else catatan.stres,
    }
    return render_template("riwayat_form.html", form=form, catatan=catatan)


@main_bp.route("/riwayat/<int:id>/hapus", methods=["POST"])
def riwayat_hapus(id):
    catatan = _catatan_atau_404(id)
    db.session.delete(catatan)
    db.session.commit()
    flash(f"Catatan {catatan.tanggal:%d-%m-%Y} dihapus.", "sukses")
    return redirect(url_for("main.riwayat"))


# ---------------------------------------------------------------------------
# Deadline (CRUD + tandai selesai)
# ---------------------------------------------------------------------------

def _deadline_atau_404(id):
    return Deadline.query.filter_by(id=id, user_id=DEFAULT_USER_ID).first_or_404()


@main_bp.route("/deadline", methods=["GET", "POST"])
def deadline():
    form = {"bobot": "2"}
    status = 200
    if request.method == "POST":  # tambah deadline baru
        try:
            data = validasi_deadline(request.form)
        except ValidasiError as e:
            flash(str(e), "error")
            form, status = request.form, 400
        else:
            db.session.add(Deadline(user_id=DEFAULT_USER_ID, **data))
            db.session.commit()
            flash("Deadline ditambahkan.", "sukses")
            return redirect(url_for("main.deadline"))

    # Yang belum selesai diurutkan dari yang terdekat, lalu yang sudah selesai
    aktif = (
        Deadline.query.filter_by(user_id=DEFAULT_USER_ID, selesai=False)
        .order_by(Deadline.tanggal)
        .all()
    )
    selesai = (
        Deadline.query.filter_by(user_id=DEFAULT_USER_ID, selesai=True)
        .order_by(Deadline.tanggal.desc())
        .all()
    )
    return (
        render_template("deadline.html", aktif=aktif, selesai=selesai, form=form, hari_ini=date.today()),
        status,
    )


@main_bp.route("/deadline/<int:id>/edit", methods=["GET", "POST"])
def deadline_edit(id):
    item = _deadline_atau_404(id)
    if request.method == "POST":
        try:
            data = validasi_deadline(request.form)
        except ValidasiError as e:
            flash(str(e), "error")
            return render_template("deadline_form.html", form=request.form, item=item), 400

        for kolom, nilai in data.items():
            setattr(item, kolom, nilai)
        db.session.commit()
        flash("Deadline diperbarui.", "sukses")
        return redirect(url_for("main.deadline"))

    form = {"judul": item.judul, "tanggal": item.tanggal.isoformat(), "bobot": str(item.bobot)}
    return render_template("deadline_form.html", form=form, item=item)


@main_bp.route("/deadline/<int:id>/selesai", methods=["POST"])
def deadline_selesai(id):
    item = _deadline_atau_404(id)
    item.selesai = not item.selesai  # bisa ditandai selesai atau dibatalkan
    db.session.commit()
    flash(f"'{item.judul}' " + ("ditandai selesai." if item.selesai else "dibuka lagi."), "sukses")
    return redirect(url_for("main.deadline"))


@main_bp.route("/deadline/<int:id>/hapus", methods=["POST"])
def deadline_hapus(id):
    item = _deadline_atau_404(id)
    db.session.delete(item)
    db.session.commit()
    flash(f"Deadline '{item.judul}' dihapus.", "sukses")
    return redirect(url_for("main.deadline"))
