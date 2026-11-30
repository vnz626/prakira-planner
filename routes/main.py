"""Route halaman Prakira: Beranda dan Insight (termasuk riwayat check-in).

Jadwal, deadline, dan sesi persiapan ada di routes/rencana.py.
"""

from datetime import datetime, timedelta

from flask import Blueprint, flash, redirect, render_template, request, url_for

from models import DEFAULT_USER_ID, CatatanHarian, Profil, db
from services import beban, penjadwal, prediksi, rencana, waktu
from services import insight as layanan_insight  # nama 'insight' dipakai fungsi halaman /insight
from services import jadwal as layanan_jadwal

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
        "stres": ambil_angka(form, "stres", "Stres", 1, 10, bulat=True),
    }


# ---------------------------------------------------------------------------
# Halaman
# ---------------------------------------------------------------------------

@main_bp.route("/")
def dashboard():
    # Beranda: peringatan, prakiraan 7 hari, kegiatan hari ini, check-in, ringkasan, tren.
    hasil = penjadwal.susun_harian_jika_perlu()
    if hasil and hasil["dipindah"]:
        flash(penjadwal.pesan_dipindah(hasil["dipindah"]), "toast")
    return render_template("dashboard.html", **data_beranda())


def data_beranda():
    prakiraan = beban.prakiraan_beban()
    prediksi.tambahkan_stres(prakiraan["hari"])
    profil = db.session.get(Profil, DEFAULT_USER_ID)
    hari_ini = waktu.hari_ini()
    libur = rencana.libur_pengguna()
    kartu = [rencana.kartu_deadline(d, hari_ini, libur) for d in rencana.deadline_aktif_urut()]
    senin = hari_ini - timedelta(days=hari_ini.weekday())
    jadwal = layanan_jadwal.jadwal_semester(layanan_jadwal.semester_aktif(), DEFAULT_USER_ID)
    catatan = CatatanHarian.query.filter_by(user_id=DEFAULT_USER_ID, tanggal=hari_ini).first()
    return {
        "nama": profil.nama if profil else "Mahasiswa",
        "catatan": catatan,
        "sudah_checkin": bool(catatan and (catatan.tidur is not None or catatan.stres is not None or catatan.cerita)),
        "saran": layanan_insight.rekomendasi_hari_ini(catatan)[0],
        "prakiraan": prakiraan,
        "peringatan": rencana.peringatan(kartu, prakiraan, hari_ini),
        "kegiatan": rencana.data_minggu(senin, jadwal)["hari"][hari_ini.weekday()]["kegiatan"],
    }


@main_bp.route("/insight")
def insight():
    tab = "riwayat" if request.args.get("tab") == "riwayat" else "pola"
    if tab == "riwayat":
        return render_template("insight.html", tab=tab, riwayat=layanan_insight.riwayat_checkin())
    return render_template(
        "insight.html",
        tab=tab,
        tren=layanan_insight.data_dashboard(7)["tren"],
        kebiasaan=layanan_insight.kebiasaan_persiapan(),
        model=prediksi.ambil_model(),
        minimal_model=prediksi.MIN_HARI_REGRESI,
        pemicu=layanan_insight.statistik_pemicu(),
        sweet=layanan_insight.sweet_spot(),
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
    """Alamat lama: riwayat sekarang ada di Insight."""
    return redirect(url_for("main.insight", tab="riwayat"))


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
        return redirect(url_for("main.insight", tab="riwayat"))

    form = {"tanggal": waktu.hari_ini().isoformat()}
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
        return redirect(url_for("main.insight", tab="riwayat"))

    form = {
        "tanggal": catatan.tanggal.isoformat(),
        "tidur": "" if catatan.tidur is None else catatan.tidur,
        "stres": "" if catatan.stres is None else catatan.stres,
    }
    return render_template("riwayat_form.html", form=form, catatan=catatan)


@main_bp.route("/riwayat/<int:id>/hapus", methods=["POST"])
def riwayat_hapus(id):
    catatan = _catatan_atau_404(id)
    db.session.delete(catatan)
    db.session.commit()
    flash(f"Catatan {catatan.tanggal:%d-%m-%Y} dihapus.", "sukses")
    return redirect(url_for("main.insight", tab="riwayat"))
