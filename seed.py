"""Seeder data dummy Prakira.

Membuat:
- jadwal kuliah contoh (Senin-Jumat, 2 hari kuliah pagi),
- kegiatan non-akademik: Rapat BEM (Kamis), Latihan futsal (Selasa, memulihkan), Shift kafe
  (Sabtu, berat), Rapat pleno Dies Natalis (sekali, minggu depan) + satu Rapat BEM yang diliburkan,
- deadline non-akademik: Proposal Dies Natalis (kumpul) dan Presentasi konsep acara (di rapat pleno),
- 7 deadline (4 sudah lewat, 3 akan datang, termasuk agenda di kelas beberapa minggu lagi)
  beserta sesi persiapan yang disusun otomatis,
- 60 hari catatan harian (sampai kemarin) dengan cerita dan pemicu.

Stres dibuat mengikuti pola dari dokumen rancangan:
    stres = 8,4 - 0,7*tidur + 0,2*jam_kuliah + 0,4*jam_kegiatan_efektif
            + 1*kuliah_pagi + 0,8*beban_deadline + noise
ditambah penalti kuadrat untuk tidur > 8 jam,
supaya Sweet Spot tidur punya titik optimum yang diketahui (lihat OPTIMUM_*).

Jalankan:  python seed.py
PERHATIAN: semua catatan, jadwal, deadline, dan riwayat check-in milik
profil id=1 akan dihapus lalu diisi ulang. Profil tetap dipertahankan.
"""

import random
from datetime import date, datetime, time, timedelta

from app import app
from models import (
    DEFAULT_USER_ID,
    CatatanHarian,
    ChatHistory,
    Deadline,
    JadwalKuliah,
    Kegiatan,
    KegiatanBatal,
    Profil,
    SesiPersiapan,
    db,
)
from services import estimasi, penjadwal
from services.kegiatan import FAKTOR
from services.sentimen import skor_sentimen

random.seed(42)  # supaya hasil seeder selalu sama

JUMLAH_HARI = 60
SEMESTER = "Ganjil 2026/2027"

# --- Parameter pola stres -------------------------------------------------
# Penalti kuadrat di atas batas ini membuat kurva stres melengkung.
# Penalti tidur sengaja tidak terlalu besar (0,4) supaya secara umum tidur lebih lama
# tetap menurunkan stres (dipakai what-if prakiraan), tapi tidur berlebih tetap merugikan.
BATAS_TIDUR, PENALTI_TIDUR = 8.0, 0.4
# Titik optimum "asli" (turunan rumus stres = 0), dipakai untuk menguji Sweet Spot:
#   -0,7  + 2*0,4*(t - 8)    = 0  ->  t = 8 + 0,7/0,8
OPTIMUM_TIDUR = BATAS_TIDUR + 0.7 / (2 * PENALTI_TIDUR)  # ~8,88 jam

# --- Jadwal kuliah contoh (hari: 0 = Senin) --------------------------------
JADWAL = [
    # Senin: 5 jam
    ("Basis Data", 0, "08:00", "10:30", "Lab 2"),
    ("Statistika", 0, "13:00", "15:30", "R. 301"),
    # Selasa: kuliah pagi
    ("Algoritma dan Struktur Data", 1, "07:00", "09:30", "R. 204"),
    ("Jaringan Komputer", 1, "10:00", "12:30", "Lab 1"),
    # Rabu: hari terpadat, 7 jam
    ("Pemrograman Web", 2, "08:00", "10:30", "Lab 3"),
    ("Kecerdasan Buatan", 2, "10:30", "13:00", "R. 305"),
    ("Bahasa Inggris", 2, "14:00", "16:00", "R. 102"),
    # Kamis: kuliah pagi
    ("Sistem Operasi", 3, "07:00", "09:30", "R. 204"),
    ("Pancasila", 3, "13:00", "14:40", "Aula"),
    # Jumat: ringan
    ("Rekayasa Perangkat Lunak", 4, "09:00", "11:30", "R. 303"),
]

# --- Deadline: (judul, selisih hari, bobot, jenis, mata kuliah jika terjadi di kelas) ---
# Untuk agenda di kelas, tanggalnya digeser ke pertemuan pertama mata kuliah itu setelah selisih hari.
DEADLINE = [
    ("Laporan Praktikum Basis Data", -45, 2, "tugas", None),
    ("Kuis Statistika", -31, 1, "kuis", None),
    ("UTS Algoritma dan Struktur Data", -17, 3, "ujian", None),
    ("Tugas Besar Pemrograman Web", -6, 3, "tugas", None),
    ("Presentasi Kecerdasan Buatan", 3, 2, "presentasi", "Kecerdasan Buatan"),
    ("UAS Basis Data", 9, 3, "ujian", "Basis Data"),
    ("Presentasi Jaringan Komputer", 15, 2, "presentasi", "Jaringan Komputer"),
]

# --- Kegiatan rutin: (judul, kategori, tingkat, hari, mulai, selesai, tempat) ---
KEGIATAN_RUTIN = [
    ("Rapat BEM", "organisasi", "normal", 3, "19:00", "21:00", "Sekre BEM"),
    ("Latihan futsal", "ukm", "memulihkan", 1, "16:00", "17:30", "GOR kampus"),
    ("Shift kafe", "kerja", "berat", 5, "13:00", "18:00", "Kafe Senja"),
]

# --- Cerita contoh per suasana, beserta pemicu yang cocok -----------------
CERITA_BERAT = [
    ("Begadang ngerjain {deadline}, kepala pusing banget.", "deadline"),
    ("Panik belajar buat {deadline}, materinya banyak banget.", "ujian"),
    ("Revisian dari dosen numpuk, rasanya capek dan kesel.", "deadline"),
    ("Rapat organisasi sampai malam, tugas jadi keteteran.", "organisasi"),
    ("Uang bulanan menipis, jadi kepikiran terus.", "lainnya"),
    ("Lagi ada masalah di rumah, susah fokus kuliah.", "lainnya"),
    ("Habis berantem sama pacar, mood berantakan seharian.", "lainnya"),
    ("Badan meriang dan pusing, kuliah jadi nggak masuk.", "lainnya"),
]
CERITA_SEDANG = [
    ("Kuliah padat seharian, lumayan capek tapi masih oke.", "lainnya"),
    ("Ada tugas kelompok yang belum jelas pembagiannya.", "deadline"),
    ("Persiapan {deadline} mulai dicicil sedikit-sedikit.", "ujian"),
    ("Proker organisasi lagi sibuk, harus bagi waktu.", "organisasi"),
    ("Dosen ngasih tugas mendadak, agak keteteran.", "deadline"),
    ("Hari biasa aja, sedikit bosan di kelas.", "lainnya"),
]
CERITA_RINGAN = [
    "Hari ini santai, sempat nonton film bareng teman.",
    "Tugas sudah beres semua, rasanya lega banget.",
    "Pagi jogging, badan jadi seger seharian.",
    "Makan enak sama teman kos, senang banget.",
    "Tidur cukup dan kuliah lancar, hari yang menyenangkan.",
]


def ke_jam(teks):
    jam, menit = map(int, teks.split(":"))
    return time(jam, menit)


def beban_kuliah(hari_ke):
    """Jam kuliah dan kuliah_pagi untuk satu hari dalam seminggu (0 = Senin)."""
    sesi = [j for j in JADWAL if j[1] == hari_ke]
    jam_kuliah = 0.0
    kuliah_pagi = 0
    for _, _, mulai, selesai, _ in sesi:
        m, s = ke_jam(mulai), ke_jam(selesai)
        jam_kuliah += (s.hour * 60 + s.minute - m.hour * 60 - m.minute) / 60
        if m < time(8, 0):
            kuliah_pagi = 1
    return jam_kuliah, kuliah_pagi


def jam_kegiatan_efektif(hari_ke):
    """Jam kegiatan rutin x faktor tingkat pada satu hari dalam seminggu."""
    total = 0.0
    for _, _, tingkat, hari, mulai, selesai, _ in KEGIATAN_RUTIN:
        if hari == hari_ke:
            m, s = ke_jam(mulai), ke_jam(selesai)
            total += (s.hour * 60 + s.minute - m.hour * 60 - m.minute) / 60 * FAKTOR[tingkat]
    return total


def beban_deadline(tanggal, daftar_deadline):
    """Jumlah bobot deadline dibagi jarak harinya (deadline dalam 14 hari ke depan).

    Deadline di hari yang sama dihitung berjarak 1 hari supaya tidak dibagi nol.
    """
    total = 0.0
    for judul, tgl, bobot in daftar_deadline:
        jarak = (tgl - tanggal).days
        if 0 <= jarak <= 14:
            total += bobot / max(jarak, 1)
    return total


def deadline_terdekat(tanggal, daftar_deadline):
    akan_datang = [(tgl, judul) for judul, tgl, _ in daftar_deadline if tgl >= tanggal]
    return min(akan_datang)[1] if akan_datang else "tugas kuliah"


def batasi(nilai, bawah, atas):
    return max(bawah, min(atas, nilai))


def buat_catatan(tanggal, daftar_deadline):
    hari_ke = tanggal.weekday()
    jam_kuliah, kuliah_pagi = beban_kuliah(hari_ke)
    beban = beban_deadline(tanggal, daftar_deadline)
    akhir_pekan = hari_ke >= 5

    # Tidur: berkurang saat kuliah pagi dan deadline dekat, bertambah di akhir pekan
    tidur = random.gauss(7.0, 1.3) - 1.0 * kuliah_pagi - 0.4 * min(beban, 3)
    if akhir_pekan:
        tidur += 1.6  # "balas dendam" tidur, kadang sampai kebanyakan
    tidur = round(batasi(tidur, 3.5, 11.0) * 2) / 2  # kelipatan 0,5 jam

    # Stres sesuai rumus dokumen + penalti kuadrat untuk titik optimum
    stres = (
        8.4
        - 0.7 * tidur
        + 0.2 * jam_kuliah
        + 0.4 * jam_kegiatan_efektif(hari_ke)
        + 1 * kuliah_pagi
        + 0.8 * beban
        + PENALTI_TIDUR * max(0.0, tidur - BATAS_TIDUR) ** 2
        + random.gauss(0, 0.8)
    )
    stres = int(batasi(round(stres), 1, 10))

    # Cerita dan pemicu dipilih sesuai tingkat stres
    nama_deadline = deadline_terdekat(tanggal, daftar_deadline)
    if stres >= 7:
        pilihan = random.sample(CERITA_BERAT, k=2 if stres >= 9 else 1)
        if beban > 1:  # deadline dekat: pastikan pemicu akademik ikut muncul
            pilihan[0] = random.choice(CERITA_BERAT[:2])
    elif stres >= 4:
        pilihan = [random.choice(CERITA_SEDANG)]
    else:
        pilihan = []

    if pilihan:
        cerita = " ".join(teks.format(deadline=nama_deadline) for teks, _ in pilihan)
        pemicu = ",".join(dict.fromkeys(p for _, p in pilihan))  # tanpa duplikat
    else:
        cerita = random.choice(CERITA_RINGAN)
        pemicu = None

    return CatatanHarian(
        user_id=DEFAULT_USER_ID,
        tanggal=tanggal,
        tidur=tidur,
        stres=stres,
        cerita=cerita,
        sentimen=skor_sentimen(cerita),  # skor dari model sentimen (services/sentimen.py)
        pemicu=pemicu,
        updated_at=datetime.combine(tanggal, time(21, 30)),
    )


def kosongkan_data():
    """Hapus data lama milik profil default (profil sendiri tidak dihapus)."""
    for model in (SesiPersiapan, ChatHistory, CatatanHarian, Deadline, JadwalKuliah):
        model.query.filter_by(user_id=DEFAULT_USER_ID).delete()
    ids = [k.id for k in Kegiatan.query.filter_by(user_id=DEFAULT_USER_ID)]
    if ids:
        KegiatanBatal.query.filter(KegiatanBatal.kegiatan_id.in_(ids)).delete(synchronize_session=False)
    Kegiatan.query.filter_by(user_id=DEFAULT_USER_ID).delete()
    db.session.commit()


def seed():
    db.create_all()
    if db.session.get(Profil, DEFAULT_USER_ID) is None:
        db.session.add(Profil(id=DEFAULT_USER_ID))
        db.session.commit()

    kosongkan_data()
    hari_ini = date.today()

    # 1. Jadwal kuliah
    for matkul, hari, mulai, selesai, ruang in JADWAL:
        db.session.add(
            JadwalKuliah(
                user_id=DEFAULT_USER_ID,
                matkul=matkul,
                hari=hari,
                jam_mulai=ke_jam(mulai),
                jam_selesai=ke_jam(selesai),
                ruang=ruang,
                semester=SEMESTER,
            )
        )

    db.session.flush()
    jadwal_per_matkul = {j.matkul: j for j in JadwalKuliah.query.filter_by(user_id=DEFAULT_USER_ID)}

    # 2. Deadline (yang sudah lewat ditandai selesai)
    daftar_deadline = []
    for judul, selisih, bobot, jenis, matkul in DEADLINE:
        tgl = hari_ini + timedelta(days=selisih)
        kuliah = jadwal_per_matkul.get(matkul)
        if kuliah:
            tgl += timedelta(days=(kuliah.hari - tgl.weekday()) % 7)
        daftar_deadline.append((judul, tgl, bobot))
        selesai = tgl < hari_ini
        db.session.add(
            Deadline(
                user_id=DEFAULT_USER_ID,
                judul=judul,
                tanggal=tgl,
                bobot=bobot,
                selesai=selesai,
                jenis=jenis,
                tempat="kelas" if kuliah else "kumpul",
                jadwal_id=kuliah.id if kuliah else None,
                jam=kuliah.jam_mulai if kuliah else time(23, 59),
                estimasi_jam=estimasi.patokan_jam(jenis, bobot),
                progres=100 if selesai else 0,
            )
        )

    # 2b. Kegiatan non-akademik (rutin sejak awal data catatan, supaya model personal ikut belajar)
    senin_depan = hari_ini + timedelta(days=7 - hari_ini.weekday())
    rutin = {}
    for judul, kategori, tingkat, hari, mulai, selesai, tempat in KEGIATAN_RUTIN:
        rutin[judul] = Kegiatan(user_id=DEFAULT_USER_ID, judul=judul, kategori=kategori, tingkat=tingkat,
                                berulang="mingguan", hari=hari, jam_mulai=ke_jam(mulai), jam_selesai=ke_jam(selesai),
                                tempat=tempat, berlaku_mulai=hari_ini - timedelta(days=JUMLAH_HARI),
                                berlaku_sampai=hari_ini + timedelta(days=120))
        db.session.add(rutin[judul])
    pleno = Kegiatan(user_id=DEFAULT_USER_ID, judul="Rapat pleno Dies Natalis", kategori="organisasi",
                     tingkat="berat", berulang="sekali", tanggal=senin_depan + timedelta(days=2),
                     jam_mulai=time(19, 0), jam_selesai=time(22, 0), tempat="Aula rektorat")
    db.session.add(pleno)
    db.session.flush()
    # Rapat BEM minggu depan libur
    db.session.add(KegiatanBatal(kegiatan_id=rutin["Rapat BEM"].id, tanggal=senin_depan + timedelta(days=3)))
    db.session.add(Deadline(user_id=DEFAULT_USER_ID, judul="Presentasi konsep acara", jenis="presentasi",
                            kategori="organisasi", tempat="kegiatan", kegiatan_id=pleno.id, tanggal=pleno.tanggal,
                            jam=pleno.jam_mulai, bobot=2, estimasi_jam=estimasi.patokan_jam("presentasi", 2)))
    db.session.add(Deadline(user_id=DEFAULT_USER_ID, judul="Proposal Dies Natalis", jenis="tugas",
                            kategori="organisasi", tempat="kumpul", tanggal=hari_ini + timedelta(days=13),
                            jam=time(20, 0), bobot=2, estimasi_jam=5.0))

    # 3. Catatan harian 60 hari, berakhir kemarin
    #    (beberapa hari sengaja dikosongkan/tidak lengkap supaya realistis)
    hari_bolong = set(random.sample(range(JUMLAH_HARI), 3))
    hari_tanpa_stres = set(random.sample(range(JUMLAH_HARI), 2)) - hari_bolong
    for i in range(JUMLAH_HARI):
        if i in hari_bolong:
            continue
        tanggal = hari_ini - timedelta(days=JUMLAH_HARI - i)
        catatan = buat_catatan(tanggal, daftar_deadline)
        if i in hari_tanpa_stres:
            catatan.stres = None
        db.session.add(catatan)

    db.session.commit()

    # 4. Sesi persiapan untuk deadline yang akan datang
    rencana = penjadwal.susun_rencana(DEFAULT_USER_ID)

    jumlah = CatatanHarian.query.filter_by(user_id=DEFAULT_USER_ID).count()
    print(f"Jadwal kuliah : {len(JADWAL)} sesi ({SEMESTER})")
    print(f"Deadline      : {len(DEADLINE) + 2} (2 non-akademik)")
    print(f"Kegiatan      : {len(KEGIATAN_RUTIN)} rutin + 1 sekali")
    print(f"Sesi persiapan: {len(rencana['sesi'])}")
    print(f"Catatan harian: {jumlah} hari (sampai {hari_ini - timedelta(days=1)})")
    print(f"Sweet Spot asli: tidur {OPTIMUM_TIDUR:.2f} jam")


if __name__ == "__main__":
    with app.app_context():
        seed()
