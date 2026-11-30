"""Route halaman Profil: nama, pengaturan jam belajar, jam pesan bot, dan tautan Telegram."""

import secrets
from datetime import datetime

from flask import Blueprint, flash, redirect, render_template, request, url_for

from models import DEFAULT_USER_ID, Profil, db
from services import penjadwal
from services.jadwal import NAMA_HARI

profil_bp = Blueprint("profil", __name__)


def ambil_profil():
    """Mengambil profil satu-satunya; dibuat otomatis jika belum ada."""
    profil = db.session.get(Profil, DEFAULT_USER_ID)
    if profil is None:
        profil = Profil(id=DEFAULT_USER_ID)
        db.session.add(profil)
        db.session.commit()
    return profil


def ambil_jam(form, nama, label):
    teks = (form.get(nama) or "").strip()
    try:
        return datetime.strptime(teks, "%H:%M").time()
    except ValueError:
        raise ValueError(f"{label} harus berformat JJ:MM, misalnya 21:00.")


def baca_pengaturan_belajar(form):
    try:
        maks = float((form.get("maks_jam_belajar") or "").replace(",", "."))
    except ValueError:
        raise ValueError("Maksimal jam belajar harus berupa angka.")
    if not 1 <= maks <= 12:
        raise ValueError("Maksimal jam belajar harus di antara 1 dan 12 jam.")
    darurat_teks = (form.get("jam_darurat") or "").strip().replace(",", ".")
    if darurat_teks == "":
        darurat = 2.0
    else:
        try:
            darurat = float(darurat_teks)
        except ValueError:
            raise ValueError("Jam belajar darurat harus berupa angka.")
        if not 0 <= darurat <= 4:
            raise ValueError("Jam belajar darurat harus di antara 0 dan 4 jam.")
    mulai = ambil_jam(form, "jam_belajar_mulai", "Awal jam belajar")
    selesai = ambil_jam(form, "jam_belajar_selesai", "Akhir jam belajar")
    if (selesai.hour * 60 + selesai.minute) - (mulai.hour * 60 + mulai.minute) < 60:
        raise ValueError("Jendela jam belajar minimal 1 jam.")
    libur = sorted({int(x) for x in form.getlist("hari_libur") if x.isdigit() and int(x) <= 6})
    if len(libur) == 7:
        raise ValueError("Sisakan minimal satu hari untuk belajar.")
    return {"maks_jam_belajar": maks, "jam_darurat": darurat, "jam_belajar_mulai": mulai,
            "jam_belajar_selesai": selesai, "hari_libur": ",".join(map(str, libur))}


@profil_bp.route("/profil", methods=["GET", "POST"])
def profil():
    data = ambil_profil()

    if request.method == "POST":
        nama = (request.form.get("nama") or "").strip()
        try:
            if not nama:
                raise ValueError("Nama wajib diisi.")
            if len(nama) > 100:
                raise ValueError("Nama maksimal 100 karakter.")
            jam_checkin = ambil_jam(request.form, "jam_checkin", "Jam check-in")
            jam_prakiraan = ambil_jam(request.form, "jam_prakiraan", "Jam prakiraan")
            belajar = baca_pengaturan_belajar(request.form)
        except ValueError as e:
            flash(str(e), "error")
            return render_template("profil.html", profil=data, form=request.form, nama_hari=NAMA_HARI,
                                   libur={int(x) for x in request.form.getlist("hari_libur") if x.isdigit()}), 400

        data.nama = nama
        data.jam_checkin = jam_checkin
        data.jam_prakiraan = jam_prakiraan
        berubah = any(getattr(data, k) != v for k, v in belajar.items())
        for kolom, nilai in belajar.items():
            setattr(data, kolom, nilai)
        db.session.commit()
        if berubah:
            dipindah = penjadwal.susun_rencana()["dipindah"]
            if dipindah:
                flash(penjadwal.pesan_dipindah(dipindah), "toast")
        flash("Profil disimpan.", "sukses")
        return redirect(url_for("profil.profil"))

    form = {
        "nama": data.nama,
        "jam_checkin": data.jam_checkin.strftime("%H:%M"),
        "jam_prakiraan": data.jam_prakiraan.strftime("%H:%M"),
        "maks_jam_belajar": data.maks_jam_belajar,
        "jam_darurat": data.jam_darurat,
        "jam_belajar_mulai": data.jam_belajar_mulai.strftime("%H:%M"),
        "jam_belajar_selesai": data.jam_belajar_selesai.strftime("%H:%M"),
    }
    return render_template("profil.html", profil=data, form=form, nama_hari=NAMA_HARI, libur=data.daftar_libur())


@profil_bp.route("/profil/tautkan", methods=["POST"])
def tautkan_telegram():
    """Membuat kode 6 digit yang dikirim user ke bot lewat /start <kode>."""
    data = ambil_profil()
    data.kode_tautan = f"{secrets.randbelow(10**6):06d}"
    db.session.commit()
    flash("Kode tautan dibuat. Kirim /start <kode> ke bot Prakira.", "sukses")
    return redirect(url_for("profil.profil"))


@profil_bp.route("/profil/putuskan", methods=["POST"])
def putuskan_telegram():
    data = ambil_profil()
    data.telegram_chat_id = None
    data.kode_tautan = None
    db.session.commit()
    flash("Telegram tidak lagi tertaut.", "sukses")
    return redirect(url_for("profil.profil"))
