"""Menyusun data tampilan halaman Rencana dan Beranda, serta ekspor .ics.

Halaman hanya membaca rencana yang sudah tersimpan; penyusunan ada di services/penjadwal.py.
"""

from datetime import datetime, time, timedelta, timezone

from models import DEFAULT_USER_ID, Deadline, Profil, SesiPersiapan, db
from services import beban, estimasi, penjadwal, waktu
from services import jadwal as layanan_jadwal

TINGGI_JAM = 48  # px per jam di grid
JAM_AWAL, JAM_AKHIR = 7, 21
JUMLAH_WARNA = 5  # kelas CSS .dl-0 .. .dl-4

BULAN_PENDEK = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September",
         "Oktober", "November", "Desember"]

KATA_KERJA = {"presentasi": "Siapkan", "ujian": "Belajar", "kuis": "Belajar",
              "tugas": "Kerjakan", "praktikum": "Kerjakan"}
_AWALAN_KECIL = {"presentasi", "laporan", "kuis", "tugas", "makalah", "ujian", "praktikum", "proyek"}

angka = estimasi.angka


def tgl_pendek(t, hari=True):
    """'Rab, 2 Des'"""
    teks = f"{t.day} {BULAN_PENDEK[t.month - 1]}"
    return f"{layanan_jadwal.NAMA_HARI[t.weekday()][:3]}, {teks}" if hari else teks


def tgl_panjang(t):
    return f"{layanan_jadwal.NAMA_HARI[t.weekday()]}, {t.day} {BULAN[t.month - 1]}"


def jam_titik(t):
    return t.strftime("%H.%M")


def warna(deadline_id):
    return deadline_id % JUMLAH_WARNA


def label_sesi(d):
    """'Siapkan presentasi AI', 'Belajar UAS Basis Data'."""
    kata = d.judul.split()
    if kata and kata[0].lower() in _AWALAN_KECIL:
        kata[0] = kata[0].lower()
    return f"{KATA_KERJA.get(d.jenis, 'Kerjakan')} {' '.join(kata)}"


def kata_agenda(d):
    if d.jenis == "ujian":
        return next((k for k in ("UTS", "UAS") if k in d.judul.upper().split()), "Ujian")
    return estimasi.JENIS[d.jenis]


def keterangan_h(d, hari_ini):
    sisa = (d.tanggal - hari_ini).days
    if sisa < 0:
        return f"lewat {-sisa} hari"
    return "hari ini" if sisa == 0 else f"H-{sisa}"


def kartu_deadline(d, hari_ini, libur):
    status = penjadwal.status_deadline(d, hari_ini, libur)
    awalan = "Di kelas" if d.tempat == "kelas" else "Kumpul"
    jam = f" {jam_titik(d.jam)}" if d.jam else ""
    return {
        "id": d.id, "judul": d.judul, "jenis": d.jenis, "jenis_nama": estimasi.JENIS[d.jenis],
        "h": keterangan_h(d, hari_ini), "tenggat": f"{awalan} · {tgl_pendek(d.tanggal)}{jam}",
        "progres": d.progres, "warna": warna(d.id), "status": status,
        # Isian awal dialog edit
        "form": {
            "judul": d.judul, "jenis": d.jenis, "bobot": d.bobot, "tempat": d.tempat,
            "jadwal_id": d.jadwal_id or "", "tanggal": d.tanggal.isoformat(),
            "jam": (d.jam or time(23, 59)).strftime("%H:%M"),
            "estimasi_jam": d.estimasi_jam, "progres": d.progres, "selesai": d.selesai,
        },
    }


def deadline_aktif_urut(user_id=DEFAULT_USER_ID):
    return (Deadline.query.filter_by(user_id=user_id, selesai=False)
            .order_by(Deadline.tanggal, Deadline.jam, Deadline.bobot.desc()).all())


def libur_pengguna(user_id=DEFAULT_USER_ID):
    profil = db.session.get(Profil, user_id)
    return profil.daftar_libur() if profil else set()


def peringatan(kartu, prakiraan_hari_ini, hari_ini):
    """Daftar peringatan: deadline yang tidak muat, lalu hari Badai dalam 3 hari ke depan."""
    hasil = []
    for k in kartu:
        if k["status"]["kode"] != "kurang":
            continue
        if k["status"]["kurang_jam"]:
            teks = (f"Persiapan {k['judul']} masih kurang {angka(k['status']['kurang_jam'])} jam sebelum tenggat. "
                    "Mulai hari ini, atau tambah jam belajar.")
            hasil.append({"jenis": "kurang", "teks": teks})
        else:
            hasil.append({"jenis": "lewat", "teks": f"{k['judul']} sudah lewat tenggat. "
                                                   "Tandai selesai atau ubah tanggalnya."})
    for h in beban.peringatan_dini(prakiraan_hari_ini):
        selisih = (datetime.strptime(h["tanggal"], "%Y-%m-%d").date() - hari_ini).days
        nama = "Hari ini" if selisih == 0 else "Besok" if selisih == 1 else h["hari"]
        hasil.append({"jenis": "badai", "teks": f"{nama} kelihatan berat ({h['alasan']}). "
                                               "Cicil dari sekarang dan jaga jam tidur."})
    return hasil


def _saran_hari(cuaca, jam_persiapan, ada_agenda, besok_pagi, jumlah_sesi):
    if cuaca["cuaca_kunci"] == "badai":
        if not jam_persiapan:
            teks = "Hari berat. Sengaja tanpa sesi persiapan, malamnya istirahat."
        else:
            teks = "Hari berat. Kalau terasa terlalu padat, geser sesi persiapan ke hari yang lebih ringan."
    elif ada_agenda:
        teks = "Ada agenda di kelas. Cek lagi bahanmu sebelum berangkat."
    elif jumlah_sesi:
        teks = f"Ada {jumlah_sesi} sesi persiapan. Selesaikan lalu centang supaya progresnya naik."
    elif cuaca["cuaca_kunci"] == "tenang":
        teks = "Hari longgar, pakai untuk istirahat."
    else:
        teks = "Tidak ada sesi persiapan hari ini."
    if besok_pagi:
        teks += f" Besok kuliah pagi jam {besok_pagi}, tidur lebih awal ya."
    return teks


def _sesi_tampil(s):
    d = s.deadline
    return {
        "tipe": "sesi", "id": s.id, "deadline_id": d.id, "warna": warna(d.id), "label": label_sesi(d),
        "judul_deadline": d.judul, "mulai": s.jam_mulai, "selesai_jam": s.jam_selesai,
        "durasi": angka(s.menit / 60), "selesai": s.status == "selesai", "dikunci": s.dikunci,
        "tanggal": s.tanggal.isoformat(),
        "sub": f"{jam_titik(s.jam_mulai)}–{jam_titik(s.jam_selesai)} · {angka(s.menit / 60)} jam",
    }


def kegiatan_hari(tanggal, jadwal, sesi, deadline_hari):
    """Kuliah (+agenda), sesi persiapan, dan tenggat kumpul satu hari, urut menurut jam mulai."""
    agenda = {d.jadwal_id: d for d in deadline_hari if d.tempat == "kelas"}
    hasil = []
    for j in jadwal:
        if j.hari != tanggal.weekday():
            continue
        d = agenda.pop(j.id, None)
        hasil.append({
            "tipe": "kuliah", "id": j.id, "label": j.matkul, "mulai": j.jam_mulai, "selesai_jam": j.jam_selesai,
            "sub": f"{jam_titik(j.jam_mulai)}–{jam_titik(j.jam_selesai)}" + (f" · {j.ruang}" if j.ruang else ""),
            "agenda": {"kata": kata_agenda(d), "judul": d.judul, "warna": warna(d.id), "id": d.id} if d else None,
            "form": {"matkul": j.matkul, "hari": j.hari, "jam_mulai": j.jam_mulai.strftime("%H:%M"),
                     "jam_selesai": j.jam_selesai.strftime("%H:%M"), "ruang": j.ruang or "",
                     "semester": j.semester or ""},
        })
    hasil += [_sesi_tampil(s) for s in sesi]
    # Agenda yang jadwalnya sudah tidak ada tetap ditampilkan sebagai penanda di jam tenggat
    for d in [x for x in deadline_hari if x.tempat == "kumpul"] + list(agenda.values()):
        jam = d.jam or time(23, 59)
        kata = "Tenggat" if d.tempat == "kumpul" else kata_agenda(d)
        hasil.append({"tipe": "tenggat", "deadline_id": d.id, "warna": warna(d.id), "mulai": jam,
                      "selesai_jam": jam, "label": f"{kata} {jam_titik(jam)}",
                      "sub": d.judul, "selesai": d.selesai})
    return sorted(hasil, key=lambda x: (x["mulai"], x["tipe"] != "kuliah"))


def _posisi(blok, jam_awal, jam_akhir):
    """Posisi (px) blok di grid."""
    atas_menit = penjadwal.menit(blok["mulai"]) - jam_awal * 60
    blok["top"] = round(min(atas_menit, (jam_akhir - jam_awal) * 60) / 60 * TINGGI_JAM)
    if blok["tipe"] != "tenggat":
        durasi = penjadwal.menit(blok["selesai_jam"]) - penjadwal.menit(blok["mulai"])
        blok["tinggi"] = max(22, round(durasi / 60 * TINGGI_JAM) - 4)
    return blok


def data_minggu(senin, jadwal, user_id=DEFAULT_USER_ID):
    """Tujuh hari mulai `senin`: cuaca, kegiatan berposisi, ringkasan, dan saran."""
    hari_ini = waktu.hari_ini()
    akhir = senin + timedelta(days=6)
    sesi = (SesiPersiapan.query.filter(
        SesiPersiapan.user_id == user_id, SesiPersiapan.status != "terlewat",
        SesiPersiapan.tanggal >= senin, SesiPersiapan.tanggal <= akhir)
        .order_by(SesiPersiapan.jam_mulai).all())
    deadline = Deadline.query.filter(Deadline.user_id == user_id, Deadline.tanggal >= senin,
                                     Deadline.tanggal <= akhir).all()
    daftar_aktif = beban.deadline_aktif(user_id)
    persiapan = beban.jam_persiapan_per_hari(senin, 8, user_id)
    agenda = beban.agenda_per_hari(senin, 8, user_id)

    hari = []
    for i in range(7):
        tgl = senin + timedelta(days=i)
        cuaca = beban.skor_hari(tgl, user_id, jadwal, daftar_aktif, persiapan, agenda)
        sesi_hari = [s for s in sesi if s.tanggal == tgl]
        kegiatan = kegiatan_hari(tgl, jadwal, sesi_hari, [d for d in deadline if d.tanggal == tgl])
        besok = sorted(j.jam_mulai for j in jadwal if j.hari == (tgl + timedelta(days=1)).weekday())
        besok_pagi = jam_titik(besok[0]) if besok and besok[0] < layanan_jadwal.BATAS_KULIAH_PAGI else None
        hari.append({
            **cuaca, "tgl": tgl, "nama_pendek": cuaca["hari"][:3], "tanggal_pendek": tgl_pendek(tgl, hari=False),
            "nama_panjang": tgl_panjang(tgl), "hari_ini": tgl == hari_ini, "kegiatan": kegiatan,
            "jam_kuliah_teks": angka(cuaca["komponen"]["jam_kuliah"]),
            "jam_persiapan_teks": angka(cuaca["komponen"]["jam_persiapan"]),
            "saran": _saran_hari(cuaca, cuaca["komponen"]["jam_persiapan"], bool(agenda.get(tgl)), besok_pagi,
                                 sum(1 for s in sesi_hari if s.status == "rencana")),
        })

    # Rentang jam grid melebar kalau ada kegiatan di luar 07.00-21.00
    semua = [x for h in hari for x in h["kegiatan"]]
    jam_awal = min([JAM_AWAL] + [x["mulai"].hour for x in semua])
    jam_akhir = max([JAM_AKHIR] + [-(-penjadwal.menit(x["selesai_jam"]) // 60) for x in semua])
    for h in hari:
        for blok in h["kegiatan"]:
            _posisi(blok, jam_awal, jam_akhir)

    sekarang = waktu.sekarang()
    garis_sekarang = None
    if jam_awal <= sekarang.hour < jam_akhir:
        garis_sekarang = round((penjadwal.menit(sekarang.time()) / 60 - jam_awal) * TINGGI_JAM)

    return {
        "hari": hari,
        "label_jam": [{"teks": f"{j:02d}.00", "top": (j - jam_awal) * TINGGI_JAM}
                      for j in range(jam_awal, jam_akhir + 1)],
        "tinggi": (jam_akhir - jam_awal) * TINGGI_JAM,
        "garis_sekarang": garis_sekarang,
    }


# ---------------------------------------------------------------------------
# Ekspor .ics
# ---------------------------------------------------------------------------

def ekspor_ics(user_id=DEFAULT_USER_ID):
    """File .ics berisi sesi persiapan mendatang dan deadline yang belum selesai."""
    from icalendar import Calendar, Event

    def utc(tgl, jam):
        return datetime.combine(tgl, jam, waktu.WIB).astimezone(timezone.utc)

    kalender = Calendar()
    kalender.add("prodid", "-//Prakira//Rencana persiapan//ID")
    kalender.add("version", "2.0")
    dibuat = datetime.now(timezone.utc)

    def tambah(uid, judul, mulai, selesai, ket):
        acara = Event()
        for kunci, nilai in (("uid", uid), ("dtstamp", dibuat), ("summary", judul),
                             ("dtstart", mulai), ("dtend", selesai), ("description", ket)):
            acara.add(kunci, nilai)
        kalender.add_component(acara)

    hari_ini = waktu.hari_ini()
    sesi = SesiPersiapan.query.filter(SesiPersiapan.user_id == user_id, SesiPersiapan.status == "rencana",
                                      SesiPersiapan.tanggal >= hari_ini)
    for s in sesi:
        tambah(f"sesi-{s.id}@prakira", label_sesi(s.deadline), utc(s.tanggal, s.jam_mulai),
               utc(s.tanggal, s.jam_selesai), f"Sesi persiapan untuk {s.deadline.judul}")
    for d in deadline_aktif_urut(user_id):
        if d.tanggal >= hari_ini:
            mulai = utc(d.tanggal, d.jam or time(23, 59))
            kata = "Tenggat" if d.tempat == "kumpul" else kata_agenda(d)
            tambah(f"deadline-{d.id}@prakira", f"{kata}: {d.judul}", mulai, mulai + timedelta(minutes=30), "")
    return kalender.to_ical()
