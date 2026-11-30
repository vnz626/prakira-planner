"""Perkiraan waktu persiapan sebuah deadline, dalam tiga lapis.

1. Patokan dari tabel jenis x bobot.
2. Pengguna menyesuaikan lewat tombol - / + di dialog.
3. Koreksi personal: kalau sudah ada minimal 2 deadline selesai dengan jenis yang sama,
   patokan dikalikan faktor (waktu yang benar-benar dipakai / perkiraan).

Modul ini juga menghitung sisa kerja sebuah deadline dari progresnya.
"""

from models import DEFAULT_USER_ID, Deadline

JENIS = {
    "tugas": "Tugas",
    "kuis": "Kuis",
    "presentasi": "Presentasi",
    "ujian": "UTS/UAS",
    "praktikum": "Praktikum",
}
BOBOT = {1: "Ringan", 2: "Sedang", 3: "Berat"}

# Jam patokan per jenis untuk bobot (ringan, sedang, berat)
PATOKAN = {
    "kuis": (2, 3, 4),
    "tugas": (3, 6, 10),
    "presentasi": (2, 4, 6),
    "ujian": (4, 6, 8),
    "praktikum": (2, 4, 6),
}

MIN_DATA_FAKTOR = 2
FAKTOR_MIN, FAKTOR_MAKS = 0.7, 1.6
ESTIMASI_MIN, ESTIMASI_MAKS = 0.5, 100.0
BATAS_TOTAL = 3.0
BATAS_TOTAL_ESTIMASI = BATAS_TOTAL


def angka(x):
    x = round(float(x), 1)
    return str(int(x)) if x == int(x) else str(x).replace(".", ",")


def bulat_setengah(x):
    """Dibulatkan ke kelipatan 0,5 terdekat."""
    return int(x * 2 + 0.5) / 2


def patokan_jam(jenis, bobot):
    return float(PATOKAN[jenis][bobot - 1])


def faktor_dari_riwayat(riwayat):
    """`riwayat`: list (menit_realisasi_total, estimasi_jam) dari deadline selesai satu jenis.

    Mengembalikan (faktor|None, jumlah_data). Deadline tanpa sesi tercatat tidak dihitung.
    """
    berisi = [(menit, est) for menit, est in riwayat if menit > 0 and est > 0]
    if len(berisi) < MIN_DATA_FAKTOR:
        return None, len(berisi)
    faktor = sum(m for m, _ in berisi) / (sum(e for _, e in berisi) * 60)
    return min(max(faktor, FAKTOR_MIN), FAKTOR_MAKS), len(berisi)


def menit_nyata(d):
    """Total waktu pengerjaan deadline yang sudah selesai (menit).

    Jawaban pengguna saat menandai selesai (jam_nyata) lebih dipercaya daripada jumlah sesi yang
    dicentang, karena banyak pekerjaan dilakukan di luar sesi tanpa dicatat.
    """
    if d.jam_nyata is not None:
        return d.jam_nyata * 60
    return sum(s.menit_realisasi or 0 for s in d.sesi if s.status == "selesai")


def riwayat_jenis(jenis, user_id=DEFAULT_USER_ID):
    selesai = Deadline.query.filter_by(user_id=user_id, jenis=jenis, selesai=True)
    return [(menit_nyata(d), d.estimasi_jam) for d in selesai]


def saran_estimasi(jenis, bobot, user_id=DEFAULT_USER_ID):
    """Saran jam persiapan beserta satu kalimat asal angkanya."""
    patokan = patokan_jam(jenis, bobot)
    faktor, jumlah = faktor_dari_riwayat(riwayat_jenis(jenis, user_id))
    nama = JENIS[jenis] if jenis == "ujian" else JENIS[jenis].lower()
    kalimat = f"Patokan {nama} {BOBOT[bobot].lower()}: {angka(patokan)} jam."
    saran = patokan
    if faktor is not None:
        saran = max(ESTIMASI_MIN, bulat_setengah(patokan * faktor))
        if abs(faktor - 1) < 0.05:
            kalimat += f" Dari {jumlah} {nama} terakhirmu, perkiraan ini sudah pas."
        else:
            kalimat += (f" Dari {jumlah} {nama} terakhir, kamu biasanya butuh {angka(faktor)}× perkiraan,"
                        f" jadi disarankan {angka(saran)} jam.")
    return {"saran": saran, "patokan": patokan, "faktor": faktor, "jumlah_data": jumlah, "kalimat": kalimat}


def progres_otomatis(estimasi_jam, menit_terpakai):
    """Progres (0-100) kalau dihitung dari waktu tercatat dibanding estimasi."""
    return min(100, int(menit_terpakai / (estimasi_jam * 60) * 100 + 0.5))


def sisa_jam(estimasi_jam, progres, menit_terpakai, cara="gabungan"):
    """Sisa kerja (jam) gabungan dari estimasi awal dan kecepatan nyata.

    E = estimasi_jam, T = menit_terpakai / 60, p = progres / 100
    sisa_estimasi  = E x (1 - p)
    sisa_kecepatan = T / p - T            (kalau p > 0, selain itu = sisa_estimasi)
    w              = min(1, T / E)
    gabungan       = w x sisa_kecepatan + (1 - w) x sisa_estimasi
    Hasil dibatasi supaya T + sisa <= BATAS_TOTAL x E, dan minimal 0.
    cara = "estimasi" memakai sisa_estimasi saja. Progres 100 -> 0.
    """
    if progres >= 100:
        return 0.0
    E = float(estimasi_jam)
    T = menit_terpakai / 60
    p = progres / 100
    sisa_estimasi = E * (1 - p)
    if cara == "estimasi":
        return round(max(0.0, sisa_estimasi), 2)
    if T > 0 and progres == progres_otomatis(E, menit_terpakai):
        return round(max(0.0, E - T), 2)
    sisa_kecepatan = (T / p - T) if p > 0 else sisa_estimasi
    w = min(1.0, T / E) if E > 0 else 1.0
    gabungan = w * sisa_kecepatan + (1 - w) * sisa_estimasi
    sisa_maks = max(0.0, BATAS_TOTAL * E - T)
    return round(max(0.0, min(gabungan, sisa_maks)), 2)


def kena_batas_estimasi(estimasi_jam, progres, menit_terpakai, cara="gabungan"):
    """True jika perkiraan sisa gabungan melampaui batas 3x estimasi awal."""
    if cara == "estimasi" or progres >= 100 or progres <= 0 or menit_terpakai <= 0:
        return False
    E = float(estimasi_jam)
    if progres == progres_otomatis(E, menit_terpakai):
        return False
    T = menit_terpakai / 60
    p = progres / 100
    sisa_estimasi = E * (1 - p)
    sisa_kecepatan = T / p - T
    w = min(1.0, T / E) if E > 0 else 1.0
    gabungan = w * sisa_kecepatan + (1 - w) * sisa_estimasi
    return T + gabungan > BATAS_TOTAL * E


def menit_terpakai(deadline):
    return sum(s.menit_realisasi or 0 for s in deadline.sesi if s.status == "selesai")


def sisa_deadline(deadline):
    return sisa_jam(
        deadline.estimasi_jam,
        deadline.progres,
        menit_terpakai(deadline),
        cara=deadline.cara_sisa or "gabungan",
    )
