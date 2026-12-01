"""Menyusun data tampilan halaman Rencana dan Beranda.

Halaman hanya membaca rencana yang sudah tersimpan; penyusunan ada di services/penjadwal.py.
"""

from datetime import datetime, time, timedelta

from models import DEFAULT_USER_ID, Deadline, KapasitasKhusus, Profil, SesiPersiapan, db
from services import beban, estimasi, penjadwal, prediksi, waktu
from services import kegiatan as layanan_kegiatan
from services import jadwal as layanan_jadwal

TINGGI_JAM = 56  # px per jam di grid (sama dengan --tinggi-jam di CSS)
JAM_AWAL, JAM_AKHIR = 7, 21  # rentang minimal grid
TINGGI_NORMAL, TINGGI_PENDEK = 64, 40  # batas kelas_tinggi blok (px)
IKON_SESI = {"tugas": "ti-pencil", "praktikum": "ti-pencil", "kuis": "ti-book", "ujian": "ti-book",
             "presentasi": "ti-presentation"}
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
    """'Siapkan presentasi AI', 'Belajar UAS Basis Data'. Memakai singkatan kalau diisi."""
    kata = (d.singkatan or d.judul).split()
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


def tindakan_berikutnya(d, status, sekarang=None):
    """Baris "berikutnya" di kartu deadline: {"teks", "atur"} (atur = tautan ke pengaturan jam belajar)."""
    sekarang = sekarang or waktu.sekarang()
    if status["kode"] == "kurang" and status["kurang_jam"]:
        return {"teks": f"Kurang {angka(status['kurang_jam'])} jam", "atur": True}
    if status["kode"] == "kurang":
        return {"teks": "Tandai selesai atau ubah tanggalnya", "atur": False}
    nanti = sorted((s for s in d.sesi if s.status == "rencana"
                    and datetime.combine(s.tanggal, s.jam_selesai) > sekarang),
                   key=lambda s: (s.tanggal, s.jam_mulai))
    if not nanti:
        return {"teks": "Persiapan beres", "atur": False}
    s = nanti[0]
    selisih = (s.tanggal - sekarang.date()).days
    kapan = (layanan_jadwal.NAMA_HARI[s.tanggal.weekday()][:3] if selisih < 7
             else f"{s.tanggal.day} {BULAN_PENDEK[s.tanggal.month - 1]}")
    return {"teks": f"Berikutnya: {kapan} {jam_titik(s.jam_mulai)} · {angka(s.menit / 60)} jam", "atur": False}


def tingkat_h(selisih_hari):
    """Kelas warna keterangan H: lewat/H-0/H-1 'bahaya', H-2/H-3 'peringatan'."""
    if selisih_hari <= 1:
        return "bahaya"
    return "peringatan" if selisih_hari <= 3 else ""


def kelompok_deadline(kartu, hari_ini):
    """Kartu deadline (sudah urut) dikelompokkan: lewat, minggu ini, minggu depan, nanti.

    Mengembalikan [{"kunci", "judul", "isi"}] hanya untuk kelompok yang berisi.
    """
    minggu_ini = hari_ini + timedelta(days=6 - hari_ini.weekday())
    minggu_depan = minggu_ini + timedelta(days=7)
    nama = [("lewat", "Lewat tenggat"), ("minggu_ini", "Minggu ini"), ("minggu_depan", "Minggu depan"),
            ("nanti", "Nanti")]
    isi = {k: [] for k, _ in nama}
    for k in kartu:
        tgl = k["tanggal"]
        kunci = ("lewat" if tgl < hari_ini else "minggu_ini" if tgl <= minggu_ini
                 else "minggu_depan" if tgl <= minggu_depan else "nanti")
        isi[kunci].append(k)
    return [{"kunci": k, "judul": j, "isi": isi[k]} for k, j in nama if isi[k]]


def kartu_deadline(d, hari_ini, libur):
    status = penjadwal.status_deadline(d, hari_ini, libur)
    awalan = ("Di kelas · " if d.tempat == "kelas"
              else f"Di {d.kegiatan.judul} · " if d.tempat == "kegiatan" and d.kegiatan else "")
    jam = f" {jam_titik(d.jam)}" if d.jam else ""
    return {
        "id": d.id, "judul": d.judul, "jenis": d.jenis, "jenis_nama": estimasi.JENIS[d.jenis],
        "kategori": d.kategori, "ikon_kategori": layanan_kegiatan.KATEGORI[d.kategori]["ikon"],
        "h": keterangan_h(d, hari_ini), "tenggat": f"{awalan}{tgl_pendek(d.tanggal)}{jam}",
        "tanggal": d.tanggal, "tingkat_h": tingkat_h((d.tanggal - hari_ini).days),
        "progres": d.progres, "warna": warna(d.id), "prioritas": bool(d.prioritas), "status": status,
        "berikutnya": tindakan_berikutnya(d, status),
        # Isian awal dialog edit
        "form": {
            "judul": d.judul, "singkatan": d.singkatan or "", "jenis": d.jenis, "bobot": d.bobot, "tempat": d.tempat,
            "kategori": d.kategori, "kegiatan_id": d.kegiatan_id or "",
            "jadwal_id": d.jadwal_id or "", "tanggal": d.tanggal.isoformat(),
            "jam": (d.jam or time(23, 59)).strftime("%H:%M"),
            "estimasi_jam": d.estimasi_jam, "progres": d.progres, "selesai": d.selesai,
            "prioritas": bool(d.prioritas),
            # Isian awal pertanyaan "total kira-kira berapa jam?" saat ditandai selesai
            "jam_tercatat": estimasi.bulat_setengah(estimasi.menit_terpakai(d) / 60),
        },
    }


def deadline_aktif_urut(user_id=DEFAULT_USER_ID):
    """Deadline belum selesai, paling dekat dulu menurut (tanggal, jam)."""
    daftar = Deadline.query.filter_by(user_id=user_id, selesai=False).all()
    return sorted(daftar, key=lambda d: (d.tanggal, d.jam or time(23, 59), -d.bobot, d.id))


def libur_pengguna(user_id=DEFAULT_USER_ID):
    profil = db.session.get(Profil, user_id)
    return profil.daftar_libur() if profil else set()


def peringatan(kartu, prakiraan_hari_ini, hari_ini):
    """Daftar peringatan: deadline lewat tenggat dan hari Penuh dalam 3 hari ke depan."""
    hasil = []
    for k in kartu:
        if k["status"]["kode"] != "kurang" or k["status"]["kurang_jam"]:
            continue
        hasil.append({"jenis": "lewat", "teks": f"{k['judul']} sudah lewat tenggat. "
                                               "Tandai selesai atau ubah tanggalnya."})
    for h in beban.peringatan_dini(prakiraan_hari_ini):
        selisih = (datetime.strptime(h["tanggal"], "%Y-%m-%d").date() - hari_ini).days
        nama = "Hari ini" if selisih == 0 else "Besok" if selisih == 1 else h["hari"]
        hasil.append({"jenis": "penuh", "teks": f"{nama} kelihatan penuh, {h['persen']}% "
                                               f"({h['alasan']}). Cicil dari sekarang dan jaga jam tidur."})
    return hasil


def banner_kurang(daftar_deadline, kartu, jadwal, hari_ini, libur, user_id=DEFAULT_USER_ID):
    """Banner pilihan aksi untuk deadline yang masih kekurangan waktu sebelum tenggat."""
    dl_map = {d.id: d for d in daftar_deadline}
    kurang_list = [k for k in kartu if k["status"]["kode"] == "kurang" and k["status"]["kurang_jam"] > 0]
    if not kurang_list:
        return []
    khusus_map = {
        x.tanggal: x
        for x in KapasitasKhusus.query.filter(
            KapasitasKhusus.user_id == user_id, KapasitasKhusus.tanggal >= hari_ini
        ).all()
    }
    sesi_aktif = SesiPersiapan.query.filter(
        SesiPersiapan.user_id == user_id,
        SesiPersiapan.status == "rencana",
        SesiPersiapan.tanggal >= hari_ini,
    ).all()
    kemunculan = layanan_kegiatan.per_tanggal(
        layanan_kegiatan.kemunculan_kegiatan(user_id, hari_ini, hari_ini + timedelta(days=14)))
    profil = db.session.get(Profil, user_id)
    jendela_menit = (
        penjadwal.menit(profil.jam_belajar_selesai) - penjadwal.menit(profil.jam_belajar_mulai)
        if profil else 14 * 60
    )

    hasil = []
    for k in kurang_list:
        d = dl_map.get(k["id"])
        if d is None:
            continue
        akhir, _ = penjadwal.batas_deadline(d)
        if akhir < hari_ini:
            continue
        rentang_hari = min(14, (akhir - hari_ini).days + 1)
        tgl_tambah = None
        ruang_terbesar = -1
        tgl_libur = None
        for i in range(rentang_hari):
            tgl = hari_ini + timedelta(days=i)
            khusus = khusus_map.get(tgl)
            libur_hari = tgl.weekday() in libur and not (khusus and khusus.buka_libur)
            if libur_hari:
                if tgl_libur is None:
                    tgl_libur = tgl
                continue
            kuliah_m = sum(
                penjadwal.menit(j.jam_selesai) - penjadwal.menit(j.jam_mulai)
                for j in jadwal if j.hari == tgl.weekday()
            )
            sesi_m = sum(s.menit for s in sesi_aktif if s.tanggal == tgl)
            kegiatan_m = sum(x["menit"] for x in kemunculan.get(tgl, []))
            sisa_ruang = jendela_menit - kuliah_m - kegiatan_m - sesi_m
            if sisa_ruang > ruang_terbesar:
                ruang_terbesar = sisa_ruang
                tgl_tambah = tgl

        tambah_menit = min(240, max(30, int((k["status"]["kurang_jam"] * 60 + 29) // 30) * 30))
        ada_saingan = any(s.deadline_id != d.id and s.tanggal <= akhir for s in sesi_aktif)
        bisa_prioritas = (not d.prioritas) and ada_saingan
        hasil.append({
            "id": d.id,
            "judul": d.judul,
            "kurang_jam": k["status"]["kurang_jam"],
            "kurang_teks": angka(k["status"]["kurang_jam"]),
            "form": k["form"],
            "tambah_jam": (
                {
                    "tanggal": tgl_tambah.isoformat(),
                    "menit": tambah_menit,
                    "label": f"Tambah {angka(tambah_menit / 60)} jam {layanan_jadwal.NAMA_HARI[tgl_tambah.weekday()]}",
                }
                if tgl_tambah else None
            ),
            "buka_libur": (
                {
                    "tanggal": tgl_libur.isoformat(),
                    "label": f"Pakai hari {layanan_jadwal.NAMA_HARI[tgl_libur.weekday()]}",
                }
                if tgl_libur else None
            ),
            "prioritaskan": (
                {
                    "id": d.id,
                    "label": f"Prioritaskan {d.singkatan or beban.nama_pendek(d.judul, 18)}",
                }
                if bisa_prioritas else None
            ),
            "turunkan_target": {"id": d.id, "label": "Turunkan target"},
        })
    return hasil


def _saran_hari(beban_h, jam_persiapan, ada_agenda, besok_pagi, jumlah_sesi):
    if beban_h["level"] == "penuh":
        if not jam_persiapan:
            teks = "Hari berat. Sengaja tanpa sesi persiapan, malamnya istirahat."
        else:
            teks = "Hari berat. Kalau terasa terlalu padat, geser sesi persiapan ke hari yang lebih ringan."
    elif ada_agenda:
        teks = "Ada agenda di kelas. Cek lagi bahanmu sebelum berangkat."
    elif jumlah_sesi:
        teks = f"Ada {jumlah_sesi} sesi persiapan. Selesaikan lalu centang supaya progresnya naik."
    elif beban_h["level"] == "longgar":
        teks = "Hari longgar, pakai untuk istirahat."
    else:
        teks = "Tidak ada sesi persiapan hari ini."
    if besok_pagi:
        teks += f" Besok kuliah pagi jam {besok_pagi}, tidur lebih awal ya."
    return teks


def kalimat_malam(beban_h, hari_ini=None):
    """'Malam ini ada Rapat BEM sampai 21.00.' untuk kegiatan yang selesai pukul 19.00 atau lebih."""
    malam = [x for x in beban_h.get("kegiatan", []) if x["jam_selesai"] >= "19.00" and x["tingkat"] != "memulihkan"]
    if not malam:
        return ""
    x = max(malam, key=lambda x: x["jam_selesai"])
    kapan = "Malam ini" if hari_ini and beban_h["tanggal"] == hari_ini.isoformat() else "Malamnya"
    return f"{kapan} ada {x['judul']} sampai {x['jam_selesai']}."


def lengkapi_saran(daftar_hari, jadwal, user_id=DEFAULT_USER_ID, hari_ini=None):
    """Menambahkan "saran" ke setiap hari hasil prakiraan_beban() (dipakai kartu utama Beranda)."""
    if not daftar_hari:
        return daftar_hari
    awal = datetime.strptime(daftar_hari[0]["tanggal"], "%Y-%m-%d").date()
    jumlah_sesi = {}
    for s in SesiPersiapan.query.filter(SesiPersiapan.user_id == user_id, SesiPersiapan.status == "rencana",
                                        SesiPersiapan.tanggal >= awal,
                                        SesiPersiapan.tanggal < awal + timedelta(days=len(daftar_hari))):
        jumlah_sesi[s.tanggal] = jumlah_sesi.get(s.tanggal, 0) + 1
    for h in daftar_hari:
        tgl = datetime.strptime(h["tanggal"], "%Y-%m-%d").date()
        besok = sorted(j.jam_mulai for j in jadwal if j.hari == (tgl + timedelta(days=1)).weekday())
        besok_pagi = jam_titik(besok[0]) if besok and besok[0] < layanan_jadwal.BATAS_KULIAH_PAGI else None
        h["saran"] = " ".join(filter(None, [kalimat_malam(h, hari_ini), _saran_hari(
            h, h["komponen"]["jam_persiapan"], bool(h["agenda"]), besok_pagi, jumlah_sesi.get(tgl, 0))]))
        h["label_tanggal"] = tgl_pendek(tgl)
        h["jam_terisi_teks"], h["jam_aktif_teks"] = angka(h["jam_terisi"]), angka(h["jam_aktif"])
    return daftar_hari


def _sesi_tampil(s, pakai_darurat=False, pakai_libur=False):
    d = s.deadline
    selesai = s.status == "selesai"
    waktu_teks = f"{jam_titik(s.jam_mulai)}–{jam_titik(s.jam_selesai)}"
    if selesai:
        menit_nyata = s.menit_realisasi or s.menit
        progres_akhir = s.progres_sesudah if s.progres_sesudah is not None else d.progres
        hasil_teks = "Beres · 100%" if s.menyelesaikan else f"{penjadwal.format_durasi(menit_nyata)} · {progres_akhir}%"
        sub = hasil_teks
        jam_teks = hasil_teks
    else:
        sub = f"{waktu_teks} · {angka(s.menit / 60)} jam"
        jam_teks = waktu_teks

    hari_ini = waktu.hari_ini()
    berikut = [x for x in d.sesi if x.status == "rencana" and x.id != s.id and x.tanggal >= hari_ini]
    terakhir = penjadwal.catatan_terakhir(d) if selesai else None
    label = label_sesi(d)
    data_sesi = {
        "id": s.id,
        "deadline_id": d.id,
        "warna": warna(d.id),
        "label": label,
        "judul": d.judul,
        "sub": sub,
        "waktu_teks": f"{tgl_pendek(s.tanggal)} {waktu_teks}",
        "tanggal": s.tanggal.isoformat(),
        "jam": s.jam_mulai.strftime("%H:%M"),
        "menit": s.menit,
        "selesai": selesai,
        "dikunci": s.dikunci,
        "estimasi_jam": d.estimasi_jam,
        "progres": d.progres,
        "target_progres": s.target_progres,
        "cara_sisa": d.cara_sisa or "gabungan",
        "menit_terpakai": estimasi.menit_terpakai(d),
        "menit_berikutnya": sum(x.menit for x in berikut),
        "jumlah_berikutnya": len(berikut),
        "menit_realisasi": s.menit_realisasi,
        "progres_sebelum": s.progres_sebelum,
        "progres_sesudah": s.progres_sesudah,
        "menyelesaikan": bool(s.menyelesaikan),
        "bisa_batal": terakhir is not None and terakhir.id == s.id,
    }
    return {
        "tipe": "sesi", "id": s.id, "deadline_id": d.id, "warna": warna(d.id), "label": label,
        "judul_deadline": d.judul, "mulai": s.jam_mulai, "selesai_jam": s.jam_selesai,
        "durasi": angka(s.menit / 60), "selesai": selesai, "dikunci": s.dikunci,
        "pakai_darurat": pakai_darurat, "pakai_libur": pakai_libur,
        "label_pendek": d.singkatan or beban.nama_pendek(d.judul, 18),
        "ikon": IKON_SESI.get(d.jenis, "ti-pencil"),
        "tanggal": s.tanggal.isoformat(),
        "sub": sub,
        "jam_teks": jam_teks,
        "data_sesi": data_sesi,
    }


def kegiatan_hari(tanggal, jadwal, sesi, deadline_hari, sesi_info=None, kemunculan=()):
    """Kuliah (+agenda), kegiatan non-akademik (+agenda), sesi persiapan, dan tenggat kumpul
    satu hari, urut menurut jam mulai. `kemunculan`: kemunculan kegiatan hari itu."""
    agenda = {d.jadwal_id: d for d in deadline_hari if d.tempat == "kelas"}
    agenda_kegiatan = {d.kegiatan_id: d for d in deadline_hari if d.tempat == "kegiatan"}
    sekarang = waktu.sekarang()
    hasil = []
    for x in kemunculan:
        d = agenda_kegiatan.pop(x["kegiatan_id"], None)
        jam_teks = f"{jam_titik(x['jam_mulai'])}–{jam_titik(x['jam_selesai'])}"
        lewat = datetime.combine(tanggal, x["jam_selesai"]) <= sekarang
        info = layanan_kegiatan.KATEGORI[x["kategori"]]
        hasil.append({
            "tipe": "kegiatan", "id": x["kegiatan_id"], "label": x["judul"], "kategori": x["kategori"],
            "tgl_iso": tanggal.isoformat(),
            "kategori_nama": info["nama"], "ikon": info["ikon"], "tingkat": x["tingkat"],
            "mingguan": x["berulang"] == "mingguan", "lewat": lewat,
            "mulai": x["jam_mulai"], "selesai_jam": x["jam_selesai"], "jam_teks": jam_teks,
            "tempat": x["tempat"] or "",
            "sub": jam_teks + (f" · {x['tempat']}" if x["tempat"] else ""),
            "agenda": {"kata": kata_agenda(d), "judul": d.judul, "warna": warna(d.id), "id": d.id} if d else None,
        })
    for j in jadwal:
        if j.hari != tanggal.weekday():
            continue
        d = agenda.pop(j.id, None)
        nama = layanan_jadwal.rapikan_matkul(j.matkul)
        ruang = layanan_jadwal.rapikan_ruang(j.ruang)
        pendek = layanan_jadwal.ruang_pendek(ruang) if ruang else ""
        jam_teks = f"{jam_titik(j.jam_mulai)}–{jam_titik(j.jam_selesai)}"
        lewat = datetime.combine(tanggal, j.jam_selesai) <= sekarang
        agenda_blok = {"kata": kata_agenda(d), "judul": d.judul, "warna": warna(d.id), "id": d.id} if d else None
        hasil.append({
            "tipe": "kuliah", "lewat": lewat, "id": j.id, "label": nama,
            "mulai": j.jam_mulai, "selesai_jam": j.jam_selesai, "ikon": "ti-school",
            "jam_teks": jam_teks, "ruang": ruang or "", "ruang_pendek": pendek,
            "sub": jam_teks + (f" · {pendek}" if pendek else ""),
            "agenda": agenda_blok,
            "aria": (f"Kuliah {nama}, {layanan_jadwal.NAMA_HARI[j.hari]} {jam_teks}"
                     + (f", ruang {ruang}" if ruang else "") + (", sudah lewat" if lewat else "")
                     + (f", ada {agenda_blok['kata'].lower()}" if agenda_blok else "") + ". Buka detail."),
            "detail": {"nama": nama, "waktu": f"{tgl_panjang(tanggal)}, {jam_teks}", "ruang": ruang or "",
                       "agenda": f"{agenda_blok['kata']}: {agenda_blok['judul']}" if agenda_blok else ""},
            "form": {"matkul": nama, "hari": j.hari, "jam_mulai": j.jam_mulai.strftime("%H:%M"),
                     "jam_selesai": j.jam_selesai.strftime("%H:%M"), "ruang": ruang or "",
                     "semester": j.semester or ""},
        })
    sesi_info = sesi_info or {}
    hasil += [_sesi_tampil(s, *sesi_info.get(s.id, (False, False))) for s in sesi]
    # Agenda yang jadwalnya sudah tidak ada tetap ditampilkan sebagai penanda di jam tenggat
    sisa_agenda = list(agenda.values()) + list(agenda_kegiatan.values())
    for d in [x for x in deadline_hari if x.tempat == "kumpul"] + sisa_agenda:
        jam = d.jam or time(23, 59)
        kata = "Tenggat" if d.tempat == "kumpul" else kata_agenda(d)
        hasil.append({"tipe": "tenggat", "deadline_id": d.id, "warna": warna(d.id), "mulai": jam,
                      "selesai_jam": jam, "label": f"{kata} {jam_titik(jam)}",
                      "sub": d.judul, "selesai": d.selesai})
    return sorted(hasil, key=lambda x: (x["mulai"], x["tipe"] not in ("kuliah", "kegiatan")))


KAT_BLOK = {"kuliah": "akademik", "sesi": "persiapan", "tenggat": None}  # kegiatan: kategorinya sendiri


def kelas_tinggi(tinggi):
    """Isi blok menurut tingginya (px): normal (nama 2 baris + jam/ruang), pendek, atau mini."""
    if tinggi >= TINGGI_NORMAL:
        return ""
    return "pendek" if tinggi >= TINGGI_PENDEK else "mini"


def _posisi(blok, jam_awal, jam_akhir):
    """Posisi (px) blok di grid dan kelas isinya."""
    atas_menit = penjadwal.menit(blok["mulai"]) - jam_awal * 60
    blok["top"] = round(min(atas_menit, (jam_akhir - jam_awal) * 60) / 60 * TINGGI_JAM)
    if blok["tipe"] != "tenggat":
        durasi = penjadwal.menit(blok["selesai_jam"]) - penjadwal.menit(blok["mulai"])
        blok["tinggi"] = max(22, round(durasi / 60 * TINGGI_JAM) - 4)
        blok["kelas_tinggi"] = kelas_tinggi(blok["tinggi"])
        # Label agenda memakan satu baris: nama matkul dibatasi 1 baris kalau ruangnya tidak cukup
        blok["judul_satu"] = bool(blok.get("agenda")) and blok["tinggi"] < 84
    return blok


def atur_lajur(daftar_blok):
    """Blok yang waktunya bertabrakan (misalnya kegiatan yang bentrok dengan kuliah) dibagi
    menjadi lajur berdampingan. Menambahkan "lajur" (0..) dan "jumlah_lajur" ke setiap blok."""
    blok = sorted((b for b in daftar_blok if b["tipe"] != "tenggat"),
                  key=lambda b: (penjadwal.menit(b["mulai"]), -penjadwal.menit(b["selesai_jam"])))
    gugus, akhir_gugus = [], -1
    for b in blok + [None]:
        mulai = penjadwal.menit(b["mulai"]) if b else None
        if b is None or (gugus and mulai >= akhir_gugus):
            lajur_akhir = []
            for x in gugus:
                for i, akhir in enumerate(lajur_akhir):
                    if penjadwal.menit(x["mulai"]) >= akhir:
                        x["lajur"], lajur_akhir[i] = i, penjadwal.menit(x["selesai_jam"])
                        break
                else:
                    x["lajur"] = len(lajur_akhir)
                    lajur_akhir.append(penjadwal.menit(x["selesai_jam"]))
            for x in gugus:
                x["jumlah_lajur"] = len(lajur_akhir)
            gugus, akhir_gugus = [], -1
        if b is not None:
            gugus.append(b)
            akhir_gugus = max(akhir_gugus, penjadwal.menit(b["selesai_jam"]))
    return daftar_blok


def rentang_jam(kegiatan, jendela=None):
    """(jam_awal, jam_akhir) grid: mencakup semua kegiatan dan jendela belajar, minimal 07.00-21.00."""
    awal = [JAM_AWAL] + [x["mulai"].hour for x in kegiatan]
    akhir = [JAM_AKHIR] + [-(-penjadwal.menit(x["selesai_jam"]) // 60) for x in kegiatan]
    if jendela:
        awal.append(jendela[0].hour)
        akhir.append(-(-penjadwal.menit(jendela[1]) // 60))
    return min(awal), min(24, max(akhir))


def data_minggu(senin, jadwal, user_id=DEFAULT_USER_ID):
    """Tujuh hari mulai `senin`: beban, kegiatan berposisi, ringkasan, dan saran."""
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
    kumpul = beban.kumpul_per_hari(senin, 8, user_id)
    kemunculan = beban.kegiatan_per_hari(senin, 8, user_id)
    jam_aktif = beban.jam_aktif_pengguna(user_id)

    profil = db.session.get(Profil, user_id)
    libur = profil.daftar_libur() if profil else set()
    maks_belajar = profil.maks_jam_belajar if profil else 4.0
    khusus_map = {
        x.tanggal: x
        for x in KapasitasKhusus.query.filter(
            KapasitasKhusus.user_id == user_id, KapasitasKhusus.tanggal >= senin, KapasitasKhusus.tanggal <= akhir
        ).all()
    }
    kejar_ids = {
        d.id for d in Deadline.query.filter_by(user_id=user_id, selesai=False).all()
        if penjadwal.adalah_kejar(d, hari_ini, libur)
    }

    hari = []
    for i in range(7):
        tgl = senin + timedelta(days=i)
        beban_h = beban.beban_hari(tgl, user_id, jadwal, daftar_aktif, persiapan, agenda, kumpul, kemunculan,
                                   jam_aktif)
        sesi_hari = [s for s in sesi if s.tanggal == tgl]
        kap_normal = max(30, round(penjadwal.kapasitas_dasar(maks_belajar, beban_h["komponen"]) * 60))
        if tgl in khusus_map:
            kap_normal += khusus_map[tgl].tambah_menit
        total_sesi = sum(s.menit for s in sesi_hari if s.status == "rencana")
        hari_darurat = total_sesi > kap_normal
        hari_libur = tgl.weekday() in libur
        sesi_info = {
            s.id: (hari_darurat and s.deadline_id in kejar_ids, hari_libur and s.status == "rencana")
            for s in sesi_hari
        }
        kegiatan = kegiatan_hari(tgl, jadwal, sesi_hari, [d for d in deadline if d.tanggal == tgl], sesi_info,
                                 kemunculan.get(tgl, []))
        besok = sorted(j.jam_mulai for j in jadwal if j.hari == (tgl + timedelta(days=1)).weekday())
        besok_pagi = jam_titik(besok[0]) if besok and besok[0] < layanan_jadwal.BATAS_KULIAH_PAGI else None
        hari.append({
            **beban_h, "tgl": tgl, "nama_pendek": beban_h["hari"][:3], "tanggal_pendek": tgl_pendek(tgl, hari=False),
            "nama_panjang": tgl_panjang(tgl), "hari_ini": tgl == hari_ini, "kegiatan": kegiatan,
            "jam_kuliah_teks": angka(beban_h["komponen"]["jam_kuliah"]),
            "jam_persiapan_teks": angka(beban_h["komponen"]["jam_persiapan"]),
            "jam_terisi_teks": angka(beban_h["jam_terisi"]), "jam_aktif_teks": angka(beban_h["jam_aktif"]),
            "saran": _saran_hari(beban_h, beban_h["komponen"]["jam_persiapan"], bool(agenda.get(tgl)), besok_pagi,
                                 sum(1 for s in sesi_hari if s.status == "rencana")),
        })

    # Prediksi model personal hanya untuk hari ini dan ke depan
    prediksi.tambahkan_stres(hari, user_id)
    for h in hari:
        if h["tgl"] < hari_ini:
            h["stres"] = None

    # Rentang jam grid melebar kalau ada kegiatan di luar 07.00-21.00
    semua = [x for h in hari for x in h["kegiatan"]]
    profil = db.session.get(Profil, user_id)
    jendela = (profil.jam_belajar_mulai, profil.jam_belajar_selesai) if profil else None
    jam_awal, jam_akhir = rentang_jam(semua, jendela)
    for h in hari:
        # Hari tanpa kuliah dan sesi tampil sebagai kolom ringkas
        h["ringkas"] = not any(x["tipe"] in ("kuliah", "kegiatan", "sesi") for x in h["kegiatan"])
        for blok in h["kegiatan"]:
            blok["kat"] = KAT_BLOK.get(blok["tipe"]) or blok.get("kategori")
    # Kategori yang ada minggu ini (untuk filter dan legenda), urut tetap
    ada = {blok["kat"] for h in hari for blok in h["kegiatan"] if blok.get("kat")}
    kategori_ada = [{"kode": k, "nama": beban.NAMA_SEGMEN[k]} for k in beban.URUTAN_SEGMEN if k in ada]
    for h in hari:
        for blok in h["kegiatan"]:
            _posisi(blok, jam_awal, jam_akhir)
        atur_lajur(h["kegiatan"])

    sekarang = waktu.sekarang()
    garis_sekarang = None
    if jam_awal <= sekarang.hour < jam_akhir:
        garis_sekarang = round((penjadwal.menit(sekarang.time()) / 60 - jam_awal) * TINGGI_JAM)

    return {
        "hari": hari,
        "label_jam": [{"teks": f"{j:02d}.00", "top": (j - jam_awal) * TINGGI_JAM}
                      for j in range(jam_awal, jam_akhir + 1)],
        "garis_setengah": [round((j - jam_awal + 0.5) * TINGGI_JAM) for j in range(jam_awal, jam_akhir)],
        "tinggi_jam": TINGGI_JAM,
        "tinggi": (jam_akhir - jam_awal) * TINGGI_JAM,
        "garis_sekarang": garis_sekarang,
        "kategori_ada": kategori_ada,
    }



# ---------------------------------------------------------------------------
# Ringkasan siap tampil untuk bot Telegram
# ---------------------------------------------------------------------------

NAMA_SEGMEN_BOT = {"akademik": "Kuliah"}  # selain ini memakai beban.NAMA_SEGMEN


def _baris_isi_bot(b):
    """Satu blok kegiatan hari -> {"jam", "teks", "jenis", "selesai"} untuk daftar di bot."""
    if b["tipe"] == "kuliah":
        teks = b["label"] + (f" · {b['ruang_pendek']}" if b["ruang_pendek"] else "")
    elif b["tipe"] == "kegiatan":
        teks = b["label"] + (f" · {b['tempat']}" if b["tempat"] else "")
    elif b["tipe"] == "sesi":
        teks = f"Persiapan: {b['judul_deadline']} · {b['durasi']} jam"
    else:
        teks = f"{b['label'].rsplit(' ', 1)[0]}: {b['sub']}"
    return {"jam": jam_titik(b["mulai"]), "teks": teks, "jenis": b["tipe"],
            "selesai": bool(b.get("selesai")) and b["tipe"] == "sesi"}


def ringkasan_hari_bot(tanggal, user_id=DEFAULT_USER_ID):
    """Ringkasan satu hari untuk /hariini dan /besok: level, persen, jam, segmen, isi, catatan."""
    jadwal = layanan_jadwal.jadwal_semester(layanan_jadwal.semester_aktif(user_id), user_id)
    senin = tanggal - timedelta(days=tanggal.weekday())
    h = data_minggu(senin, jadwal, user_id)["hari"][tanggal.weekday()]
    isi = [_baris_isi_bot(b) for b in h["kegiatan"]]
    return {
        "tanggal": tanggal.isoformat(),
        "judul": f"{layanan_jadwal.NAMA_HARI[tanggal.weekday()]}, {tgl_pendek(tanggal, hari=False)}",
        "level": h["level"], "level_nama": h["level_nama"], "persen": h["persen"],
        "jam_terisi": h["jam_terisi"], "jam_aktif": h["jam_aktif"],
        "segmen": [{"nama": NAMA_SEGMEN_BOT.get(sg["kategori"], sg["nama"]), "jam": sg["jam"]}
                   for sg in h["segmen"] if sg["kategori"] != "setara"],
        "isi": isi,
        "catatan": [x["teks"] for x in h["setara"]],
        "kosong": not isi,
    }


def ringkasan_minggu_bot(mulai, user_id=DEFAULT_USER_ID):
    """Tujuh hari mulai Senin minggu `mulai`: nama pendek, level, persen, dan hari terberat."""
    senin = mulai - timedelta(days=mulai.weekday())
    hari = beban.prakiraan_beban(senin, 7, user_id)["hari"]
    senin_ini = waktu.hari_ini() - timedelta(days=waktu.hari_ini().weekday())
    terberat = max(hari, key=lambda h: h["persen"])
    return {
        "judul": "Minggu ini" if senin == senin_ini else f"Minggu {tgl_pendek(senin, hari=False)}",
        "hari": [{"tanggal": h["tanggal"], "nama": f"{h['hari'][:3]} {int(h['tanggal'][8:10])}",
                  "level": h["level"], "level_nama": h["level_nama"], "persen": h["persen"]} for h in hari],
        "terberat": {"hari": terberat["hari"], "level_nama": terberat["level_nama"],
                     "persen": terberat["persen"], "alasan": terberat["alasan"]} if terberat["persen"] else None,
    }


def _status_bot(status):
    if status["kode"] == "tertinggal":
        return "Tertinggal dari " + status["keterangan"].split("dari ", 1)[-1]
    if status["kode"] == "kurang" and status["kurang_jam"]:
        return status["keterangan"][:1].upper() + status["keterangan"][1:]
    return status["kata"]


def deadline_bot(batas=5, user_id=DEFAULT_USER_ID):
    """Deadline aktif terdekat (maksimal `batas`) dengan tenggat, H-n, progres, dan status."""
    hari_ini = waktu.hari_ini()
    libur = libur_pengguna(user_id)
    daftar = deadline_aktif_urut(user_id)
    hasil = []
    for d in daftar[:batas]:
        status = penjadwal.status_deadline(d, hari_ini, libur)
        jam = f" {jam_titik(d.jam)}" if d.jam and d.tempat == "kumpul" else ""
        hasil.append({"id": d.id, "judul": d.judul, "tenggat": f"{tgl_pendek(d.tanggal)}{jam}",
                      "h": keterangan_h(d, hari_ini), "progres": d.progres,
                      "status_kode": status["kode"], "status": _status_bot(status)})
    return {"deadline": hasil, "lainnya": max(0, len(daftar) - batas)}
