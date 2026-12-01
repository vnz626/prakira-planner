"""Route halaman Profil: nama, jam aktif, jam belajar, kegiatan rutin, jam pesan bot, dan Telegram."""

from datetime import datetime

from flask import Blueprint, flash, redirect, render_template, request, url_for

from models import DEFAULT_USER_ID, Kegiatan, Profil, db
from services import bot as layanan_bot
from services import kegiatan as layanan_kegiatan
from services import penjadwal, waktu
from services.beban import LEVEL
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
    try:
        jam_aktif = float((form.get("jam_aktif") or "12").replace(",", "."))
    except ValueError:
        raise ValueError("Jam aktif harus berupa angka.")
    if not 6 <= jam_aktif <= 16 or (jam_aktif * 2) % 1:
        raise ValueError("Jam aktif per hari harus 6 sampai 16 jam, kelipatan setengah jam.")
    libur = sorted({int(x) for x in form.getlist("hari_libur") if x.isdigit() and int(x) <= 6})
    if len(libur) == 7:
        raise ValueError("Sisakan minimal satu hari untuk belajar.")
    return {"maks_jam_belajar": maks, "jam_darurat": darurat, "jam_aktif": jam_aktif, "jam_belajar_mulai": mulai,
            "jam_belajar_selesai": selesai, "hari_libur": ",".join(map(str, libur))}


PILIHAN_MENIT_PENGINGAT = (5, 10, 15, 30)


def baca_notifikasi(form):
    """Pengaturan notifikasi bot dari form Profil (hanya kalau bagiannya ikut dikirim)."""
    if form.get("notif_form") != "1":
        return {}
    hasil = {k: form.get(k) == "1" for k in layanan_bot.KOLOM_SAKLAR}
    menit = form.get("menit_pengingat", type=int)
    if menit not in PILIHAN_MENIT_PENGINGAT:
        raise ValueError("Pilih waktu pengingat sesi.")
    hasil["menit_pengingat"] = menit
    hasil["jam_tenang_mulai"] = ambil_jam(form, "jam_tenang_mulai", "Awal jam tenang")
    hasil["jam_tenang_selesai"] = ambil_jam(form, "jam_tenang_selesai", "Akhir jam tenang")
    return hasil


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
            jam_checkin = ambil_jam(request.form, "jam_checkin", "Jam rangkuman malam")
            jam_prakiraan = ambil_jam(request.form, "jam_prakiraan", "Jam ringkasan pagi")
            belajar = baca_pengaturan_belajar(request.form)
            notifikasi = baca_notifikasi(request.form)
        except ValueError as e:
            flash(str(e), "error")
            return render_template("profil.html", profil=data, form=request.form, nama_hari=NAMA_HARI,
                                   libur={int(x) for x in request.form.getlist("hari_libur") if x.isdigit()},
                                   **konteks_kegiatan()), 400

        data.nama = nama
        data.jam_checkin = jam_checkin
        data.jam_prakiraan = jam_prakiraan
        for kolom, nilai in notifikasi.items():
            setattr(data, kolom, nilai)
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
        "jam_tenang_mulai": data.jam_tenang_mulai.strftime("%H:%M"),
        "jam_tenang_selesai": data.jam_tenang_selesai.strftime("%H:%M"),
        "menit_pengingat": data.menit_pengingat,
        "maks_jam_belajar": data.maks_jam_belajar,
        "jam_darurat": data.jam_darurat,
        "jam_aktif": data.jam_aktif,
        "jam_belajar_mulai": data.jam_belajar_mulai.strftime("%H:%M"),
        "jam_belajar_selesai": data.jam_belajar_selesai.strftime("%H:%M"),
    }
    return render_template("profil.html", profil=data, form=form, nama_hari=NAMA_HARI, libur=data.daftar_libur(),
                           **konteks_kegiatan())


def konteks_kegiatan():
    """Kegiatan rutin (mingguan) yang masih berlaku, untuk daftar di Profil."""
    hari_ini = waktu.hari_ini()
    rutin = (Kegiatan.query.filter_by(user_id=DEFAULT_USER_ID, berulang="mingguan")
             .order_by(Kegiatan.hari, Kegiatan.jam_mulai).all())
    rutin = [k for k in rutin if k.berlaku_sampai is None or k.berlaku_sampai >= hari_ini]
    profil = db.session.get(Profil, DEFAULT_USER_ID)
    kode_aktif = bool(profil and profil.kode_tautan and profil.kode_tautan_kedaluwarsa
                      and profil.kode_tautan_kedaluwarsa > waktu.sekarang())
    return {"kegiatan_rutin": [{"obj": k, "json": layanan_kegiatan.ke_json(k)} for k in rutin],
            "level_batas": [[b, kunci, nama] for b, kunci, nama in LEVEL[:-1]],
            "kode_aktif": kode_aktif, "pilihan_menit_pengingat": PILIHAN_MENIT_PENGINGAT}


@profil_bp.route("/profil/tautkan", methods=["POST"])
def tautkan_telegram():
    """Membuat kode 6 digit (berlaku 10 menit) yang dikirim pengguna ke bot."""
    layanan_bot.buat_kode_tautan(ambil_profil())
    flash("Kode dibuat. Kirim kodenya ke bot Prakira dalam 10 menit.", "sukses")
    return redirect(url_for("profil.profil"))


@profil_bp.route("/profil/putuskan", methods=["POST"])
def putuskan_telegram():
    data = ambil_profil()
    data.telegram_chat_id = None
    data.kode_tautan = None
    db.session.commit()
    flash("Telegram tidak lagi tertaut.", "sukses")
    return redirect(url_for("profil.profil"))
