"""Indikator beban harian: jam terisi per kategori dan persen terhadap jam aktif.

Prakiraan ini tidak butuh data historis: begitu jadwal kuliah, kegiatan, dan deadline diisi,
7 hari ke depan langsung bisa diprakirakan.

    jam_efektif = jam kuliah x 1,0
                + jumlah (jam kegiatan x faktor tingkat)      berat 1,2 / normal 1,0 / ringan 0,6 / memulihkan 0
                + jam sesi persiapan x 1,0                    (rencana + selesai)
    jam_setara  (beban tanpa durasi, masing-masing dengan teksnya):
                  kuliah/kegiatan mulai sebelum 08.00        + 1,0
                  agenda di kelas/kegiatan hari itu          + 0,75 x bobot
                  tenggat kumpul hari itu                    + 0,5 x bobot
                  tekanan deadline 1-7 hari ke depan         + min(1,5; 0,25 x jumlah bobot/jarak)
                  (agenda dan tenggat di hari H tidak dihitung lagi di tekanan)
    persen      = (jam_efektif + jumlah jam_setara) / jam_aktif x 100

Label: <= 40 Longgar, <= 65 Normal, <= 85 Padat, selebihnya Penuh (juga di atas 100%).
Sebarannya bisa diperiksa dengan `flask sebaran-beban`.
"""

import math
from datetime import time, timedelta
from typing import NamedTuple, Optional

from models import DEFAULT_USER_ID, Deadline, Profil, SesiPersiapan, db
from services import jadwal as layanan_jadwal
from services import kegiatan as layanan_kegiatan
from services import waktu

JAM_AKTIF_DEFAULT = 12.0
JENDELA_TEKANAN = 7  # hari; deadline lebih jauh dari ini belum dianggap menekan
HARI_PERINGATAN = 3  # hari Penuh dalam 3 hari ke depan memunculkan peringatan
BATAS_PAGI = time(8, 0)

SETARA = {
    "pagi": 1.0,             # jam setara untuk kuliah/kegiatan yang mulai sebelum 08.00
    "agenda": 0.75,          # x bobot agenda di kelas/kegiatan
    "kumpul": 0.5,           # x bobot tenggat kumpul hari itu
    "tekanan": 0.25,         # x jumlah bobot/jarak deadline 1-7 hari ke depan
    "tekanan_maks": 1.5,
}
MIN_CATATAN = 0.5  # jam setara terkecil yang disebut sebagai catatan
PANJANG_NAMA = 22  # karakter nama di dalam alasan

# (batas atas persen, kunci, nama)
LEVEL = [
    (40, "longgar", "Longgar"),
    (65, "normal", "Normal"),
    (85, "padat", "Padat"),
    (math.inf, "penuh", "Penuh"),
]
NAMA_LEVEL = {kunci: nama for _, kunci, nama in LEVEL}
BATAS_PENUH = LEVEL[2][0]  # persen di atas ini = Penuh

# Urutan segmen tetap di seluruh aplikasi
URUTAN_SEGMEN = ["akademik", "organisasi", "kerja", "ukm", "pribadi", "persiapan", "setara"]
NAMA_SEGMEN = {**{k: v["nama"] for k, v in layanan_kegiatan.KATEGORI.items()},
               "persiapan": "Persiapan", "setara": "Beban lain"}


def angka(x):
    """1.0 -> '1', 3.5 -> '3,5' (format Indonesia)."""
    x = round(float(x), 1)
    return str(int(x)) if x == int(x) else str(x).replace(".", ",")


def bulat(x):
    """Pembulatan setengah ke atas (58,5 -> 59)."""
    return int(math.floor(x + 0.5))


def level_beban(persen):
    if persen <= 40:
        return "longgar"
    if persen <= 65:
        return "normal"
    if persen <= 85:
        return "padat"
    return "penuh"


class DeadlineRingkas(NamedTuple):
    """Data deadline yang dibutuhkan rumus beban (tanpa objek database)."""

    judul: str
    tanggal: object  # date
    bobot: int
    tempat: str = "kumpul"  # "kelas", "kegiatan", atau "kumpul"
    singkatan: Optional[str] = None


def ringkas(d):
    return DeadlineRingkas(d.judul, d.tanggal, d.bobot, d.tempat, d.singkatan)


def nama_pendek(judul, maks=PANJANG_NAMA, singkatan=None):
    """Singkatan buatan pengguna kalau ada; kalau tidak, judul dipotong di batas kata + "…"."""
    if singkatan:
        return singkatan
    judul = " ".join(judul.split())
    if len(judul) <= maks:
        return judul
    hasil = ""
    for kata in judul.split(" "):
        calon = f"{hasil} {kata}".strip()
        if len(calon) > maks - 1:
            break
        hasil = calon
    return (hasil or judul[: maks - 1]) + "…"


def huruf_kecil_awal(teks):
    """'Rapat BEM' -> 'rapat BEM', tapi 'UAS Basis Data' tetap (singkatan)."""
    if len(teks) > 1 and teks[1].isupper():
        return teks
    return teks[:1].lower() + teks[1:]


def deadline_aktif(user_id=DEFAULT_USER_ID):
    """Deadline yang belum selesai sebagai list DeadlineRingkas."""
    return [ringkas(d) for d in Deadline.query.filter_by(user_id=user_id, selesai=False)]


def jam_aktif_pengguna(user_id=DEFAULT_USER_ID):
    profil = db.session.get(Profil, user_id)
    return float(profil.jam_aktif) if profil and profil.jam_aktif else JAM_AKTIF_DEFAULT


# ---------------------------------------------------------------------------
# Tekanan deadline
# ---------------------------------------------------------------------------

def _menekan(tanggal, daftar_deadline):
    """(bobot/jarak, jarak, deadline) untuk deadline 1-7 hari setelah `tanggal`.
    Hari H tidak dihitung: agenda dan tenggat di hari H sudah masuk jam setaranya sendiri."""
    for d in daftar_deadline:
        jarak = (d.tanggal - tanggal).days
        if 1 <= jarak <= JENDELA_TEKANAN:
            yield d.bobot / jarak, jarak, d


def beban_deadline(tanggal, daftar_deadline):
    """Jumlah bobot/jarak deadline 1-7 hari ke depan (masukan model personal)."""
    return round(sum(nilai for nilai, _, _ in _menekan(tanggal, daftar_deadline)), 3)


def deadline_terberat(tanggal, daftar_deadline, maks=PANJANG_NAMA):
    """Deadline yang paling menekan pada tanggal itu, sebagai teks 'UAS Basis Data H-2'."""
    kandidat = list(_menekan(tanggal, daftar_deadline))
    if not kandidat:
        return None
    _, jarak, d = max(kandidat, key=lambda x: (x[0], -x[1]))
    nama = nama_pendek(d.judul, maks, d.singkatan if maks == PANJANG_NAMA else None)
    return f"{nama} H-{jarak}"


# ---------------------------------------------------------------------------
# Data per hari (satu query untuk banyak hari)
# ---------------------------------------------------------------------------

def jam_persiapan_per_hari(mulai, jumlah_hari, user_id=DEFAULT_USER_ID):
    """{tanggal: jam persiapan} untuk sesi yang direncanakan atau selesai."""
    sesi = SesiPersiapan.query.filter(
        SesiPersiapan.user_id == user_id, SesiPersiapan.status != "terlewat",
        SesiPersiapan.tanggal >= mulai, SesiPersiapan.tanggal < mulai + timedelta(days=jumlah_hari))
    hasil = {}
    for s in sesi:
        menit = s.menit_realisasi if s.status == "selesai" and s.menit_realisasi else s.menit
        hasil[s.tanggal] = hasil.get(s.tanggal, 0) + menit / 60
    return hasil


def agenda_per_hari(mulai, jumlah_hari, user_id=DEFAULT_USER_ID):
    """{tanggal: [DeadlineRingkas]} untuk agenda yang terjadi di kelas atau di kegiatan."""
    daftar = Deadline.query.filter(
        Deadline.user_id == user_id, Deadline.tempat.in_(("kelas", "kegiatan")),
        Deadline.tanggal >= mulai, Deadline.tanggal < mulai + timedelta(days=jumlah_hari))
    hasil = {}
    for d in daftar:
        hasil.setdefault(d.tanggal, []).append(ringkas(d))
    return hasil


def kumpul_per_hari(mulai, jumlah_hari, user_id=DEFAULT_USER_ID):
    """{tanggal: [(DeadlineRingkas, jam)]} tugas yang dikumpulkan dan belum selesai."""
    daftar = Deadline.query.filter(
        Deadline.user_id == user_id, Deadline.tempat == "kumpul", Deadline.selesai.is_(False),
        Deadline.tanggal >= mulai, Deadline.tanggal < mulai + timedelta(days=jumlah_hari))
    hasil = {}
    for d in daftar:
        hasil.setdefault(d.tanggal, []).append((ringkas(d), d.jam or time(23, 59)))
    return hasil


def kegiatan_per_hari(mulai, jumlah_hari, user_id=DEFAULT_USER_ID):
    """{tanggal: [kemunculan kegiatan]}"""
    akhir = mulai + timedelta(days=jumlah_hari - 1)
    return layanan_kegiatan.per_tanggal(layanan_kegiatan.kemunculan_kegiatan(user_id, mulai, akhir))


# ---------------------------------------------------------------------------
# Inti perhitungan (fungsi murni)
# ---------------------------------------------------------------------------

def isi_hari(kuliah, kegiatan_hari, jam_persiapan):
    """Kontributor jam nyata satu hari: [{"kategori", "label", "label_lengkap", "jam", "faktor"}].

    `kuliah`: daftar JadwalKuliah hari itu; `kegiatan_hari`: kemunculan kegiatan hari itu.
    """
    isi = []
    jam_kuliah = layanan_jadwal.hitung_beban_dari_sesi(kuliah)["jam_kuliah"] if kuliah else 0.0
    if jam_kuliah:
        isi.append({"kategori": "akademik", "label": "kuliah", "label_lengkap": "kuliah",
                    "jam": float(jam_kuliah), "faktor": 1.0, "tingkat": None, "judul": "Kuliah"})
    per_judul = {}
    for x in kegiatan_hari:
        kunci = (x["judul"], x["kategori"], x["tingkat"])
        per_judul[kunci] = per_judul.get(kunci, 0) + x["menit"] / 60
    for (judul, kategori, tingkat), jam in per_judul.items():
        isi.append({"kategori": kategori, "label": huruf_kecil_awal(nama_pendek(judul)),
                    "label_lengkap": huruf_kecil_awal(judul), "jam": round(jam, 2),
                    "faktor": layanan_kegiatan.FAKTOR[tingkat], "tingkat": tingkat, "judul": judul})
    if jam_persiapan:
        isi.append({"kategori": "persiapan", "label": "persiapan", "label_lengkap": "persiapan",
                    "jam": round(float(jam_persiapan), 2), "faktor": 1.0, "tingkat": None,
                    "judul": "Sesi persiapan"})
    return isi


def setara_hari(tanggal, kuliah, kegiatan_hari, agenda_hari, kumpul_hari, daftar_deadline):
    """Beban tanpa durasi: [{"jenis", "teks", "teks_lengkap", "jam"}]."""
    hasil = []
    pagi = [(j.jam_mulai, "kuliah") for j in kuliah if j.jam_mulai < BATAS_PAGI]
    pagi += [(x["jam_mulai"], "kegiatan") for x in kegiatan_hari
             if x["jam_mulai"] < BATAS_PAGI and x["tingkat"] != "memulihkan"]
    if pagi:
        jam, jenis = min(pagi)
        teks = f"{jenis} pagi {jam.strftime('%H.%M')}"
        hasil.append({"jenis": "pagi", "teks": teks, "teks_lengkap": teks, "jam": SETARA["pagi"]})
    for d in agenda_hari:
        hasil.append({"jenis": "agenda", "teks": huruf_kecil_awal(nama_pendek(d.judul, singkatan=d.singkatan)),
                      "teks_lengkap": huruf_kecil_awal(d.judul), "jam": SETARA["agenda"] * d.bobot})
    for d, jam in kumpul_hari:
        akhir = jam.strftime("%H.%M")
        hasil.append({"jenis": "kumpul",
                      "teks": f"tenggat {huruf_kecil_awal(nama_pendek(d.judul, singkatan=d.singkatan))} {akhir}",
                      "teks_lengkap": f"tenggat {huruf_kecil_awal(d.judul)} {akhir}",
                      "jam": SETARA["kumpul"] * d.bobot})
    tekanan = beban_deadline(tanggal, daftar_deadline)
    if tekanan:
        hasil.append({"jenis": "tekanan", "teks": deadline_terberat(tanggal, daftar_deadline),
                      "teks_lengkap": deadline_terberat(tanggal, daftar_deadline, 150),
                      "jam": round(min(SETARA["tekanan_maks"], SETARA["tekanan"] * tekanan), 2)})
    return hasil


def susun_beban(tanggal, jam_aktif, isi, setara):
    """Fungsi murni: kontributor + jam setara -> ringkasan beban satu hari (lihat beban_hari)."""
    segmen = []
    for kategori in URUTAN_SEGMEN[:-1]:
        bagian = [x for x in isi if x["kategori"] == kategori and x["faktor"] > 0]
        if bagian:
            segmen.append({"kategori": kategori, "nama": NAMA_SEGMEN[kategori],
                           "jam": round(sum(x["jam"] for x in bagian), 2),
                           "jam_efektif": round(sum(x["jam"] * x["faktor"] for x in bagian), 2),
                           "rincian": [f"{x['judul']} · {angka(x['jam'])} jam"
                                       + (f" ({x['tingkat']})" if x.get("tingkat") else "") for x in bagian]})
    jam_setara = round(sum(x["jam"] for x in setara), 2)
    if jam_setara:
        segmen.append({"kategori": "setara", "nama": NAMA_SEGMEN["setara"], "jam": jam_setara,
                       "jam_efektif": jam_setara,
                       "rincian": [f"{x['teks_lengkap']} · setara {angka(x['jam'])} jam" for x in setara]})

    jam_efektif = sum(s["jam_efektif"] for s in segmen if s["kategori"] != "setara")
    total = jam_efektif + jam_setara
    persen = bulat(total / jam_aktif * 100) if jam_aktif else 0
    level = level_beban(persen)

    # Alasan: dua kontributor jam terbesar; catatan: jam setara terbesar (>= 0,5 jam)
    kontributor = sorted((x for x in isi if x["faktor"] > 0), key=lambda x: -x["jam"] * x["faktor"])[:2]
    alasan, alasan_lengkap = (
        " + ".join(f"{x[kunci]} {angka(x['jam'])} jam" for x in kontributor)
        for kunci in ("label", "label_lengkap"))
    terbesar = max(setara, key=lambda x: x["jam"], default=None)
    catatan = f"+ {terbesar['teks']}" if terbesar and terbesar["jam"] >= MIN_CATATAN else ""
    catatan_lengkap = f"+ {terbesar['teks_lengkap']}" if catatan else ""
    if not alasan:
        alasan = alasan_lengkap = terbesar["teks"] if terbesar else "tanpa kegiatan"
        if terbesar:
            alasan_lengkap, catatan, catatan_lengkap = terbesar["teks_lengkap"], "", ""

    lebih = total - jam_aktif
    # Lebar segmen di batang (persen dari jam aktif); di atas 100% batang diskalakan penuh
    skala = 100 / max(100, total / jam_aktif * 100) if jam_aktif else 0
    for s in segmen:
        s["lebar"] = round(s["jam_efektif"] / jam_aktif * 100 * skala, 2) if jam_aktif else 0
        s["tip"] = "; ".join(s["rincian"])
    hasil_aria = aria_beban(tanggal, NAMA_LEVEL[level], isi, setara, jam_aktif)
    return {
        "tanggal": tanggal.isoformat(),
        "hari": layanan_jadwal.NAMA_HARI[tanggal.weekday()],
        "jam_aktif": jam_aktif,
        "segmen": segmen,
        "jam_terisi": round(sum(x["jam"] for x in isi if x["faktor"] > 0), 2),
        "jam_memulihkan": round(sum(x["jam"] for x in isi if x["faktor"] == 0), 2),
        "jam_efektif": round(jam_efektif, 2),
        "setara": [{"teks": x["teks"], "jam": x["jam"]} for x in setara],
        "persen": persen,
        "level": level,
        "level_nama": NAMA_LEVEL[level],
        "keterangan": f"melebihi jam aktif {angka(lebih)} jam" if lebih > 0.05 else "",
        "lebih": lebih > 0.05,
        "lebih_teks": f"+{angka(lebih)} jam di atas jam aktif" if lebih > 0.05 else "",
        "aria": hasil_aria,
        "jam_terisi_teks": angka(sum(x["jam"] for x in isi if x["faktor"] > 0)),
        "jam_aktif_teks": angka(jam_aktif),
        "alasan": alasan,
        "alasan_lengkap": alasan_lengkap,
        "catatan": catatan,
        "catatan_lengkap": catatan_lengkap,
    }


BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober",
         "November", "Desember"]
SEBUTAN_SEGMEN = {"akademik": "kuliah", "organisasi": "organisasi", "kerja": "kerja", "ukm": "UKM/hobi",
                  "pribadi": "pribadi", "persiapan": "persiapan"}


def aria_beban(tanggal, nama_level, isi, setara, jam_aktif):
    """'Selasa 1 Desember: padat, 8,5 dari 12 jam terisi. Kuliah 5 jam, organisasi 2 jam,
    persiapan 1,5 jam, ditambah kuliah pagi 07.00.'"""
    hari = f"{layanan_jadwal.NAMA_HARI[tanggal.weekday()]} {tanggal.day} {BULAN[tanggal.month - 1]}"
    terisi = sum(x["jam"] for x in isi if x["faktor"] > 0)
    bagian = []
    for kategori in URUTAN_SEGMEN[:-1]:
        jam = sum(x["jam"] for x in isi if x["kategori"] == kategori and x["faktor"] > 0)
        if jam:
            bagian.append(f"{SEBUTAN_SEGMEN[kategori]} {angka(jam)} jam")
    teks = f"{hari}: {nama_level.lower()}, {angka(terisi)} dari {angka(jam_aktif)} jam terisi."
    if bagian:
        rincian = ", ".join(bagian)
        teks += " " + rincian[:1].upper() + rincian[1:]
    if setara:
        teks += (", ditambah " if bagian else " Ditambah ") + " dan ".join(x["teks"] for x in setara)
    pulih = sum(x["jam"] for x in isi if x["faktor"] == 0)
    if pulih:
        teks += f". Kegiatan memulihkan {angka(pulih)} jam tidak dihitung"
    return teks + "."


# ---------------------------------------------------------------------------
# Dari database
# ---------------------------------------------------------------------------

def beban_hari(tanggal, user_id=DEFAULT_USER_ID, jadwal=None, daftar_deadline=None, persiapan=None,
               agenda=None, kumpul=None, kegiatan=None, jam_aktif=None):
    """{
      "tanggal": "YYYY-MM-DD", "hari": "Selasa", "jam_aktif": 12.0,
      "segmen": [{"kategori": "akademik", "nama", "jam": 5.0, "jam_efektif": 5.0}, ...],   # urut tetap
      "jam_terisi": 8.5,            # jumlah jam nyata (tanpa memulihkan)
      "jam_memulihkan": 1.5,        # ditampilkan terpisah
      "setara": [{"teks": "kuliah pagi 07.00", "jam": 1.0}, ...],
      "persen": 79, "level": "padat", "level_nama": "Padat", "keterangan": "",
      "alasan": "kuliah 5 jam + rapat BEM 2 jam", "catatan": "+ kuliah pagi 07.00",
      "komponen": {...}             # masukan penjadwal dan model personal
    }

    `jadwal`, `daftar_deadline`, `persiapan`, `agenda`, `kumpul`, dan `kegiatan` boleh diisi
    (hasil fungsi *_per_hari) supaya tidak query ulang saat dipanggil untuk banyak hari.
    """
    if jadwal is None:
        jadwal = layanan_jadwal.jadwal_semester(layanan_jadwal.semester_aktif(user_id), user_id)
    if daftar_deadline is None:
        daftar_deadline = deadline_aktif(user_id)
    if persiapan is None:
        persiapan = jam_persiapan_per_hari(tanggal, 1, user_id)
    if agenda is None:
        agenda = agenda_per_hari(tanggal, 1, user_id)
    if kumpul is None:
        kumpul = kumpul_per_hari(tanggal, 1, user_id)
    if kegiatan is None:
        kegiatan = kegiatan_per_hari(tanggal, 1, user_id)
    if jam_aktif is None:
        jam_aktif = jam_aktif_pengguna(user_id)

    kuliah = [j for j in jadwal if j.hari == tanggal.weekday()]
    kegiatan_hari = kegiatan.get(tanggal, [])
    agenda_hari = agenda.get(tanggal, [])
    isi = isi_hari(kuliah, kegiatan_hari, persiapan.get(tanggal, 0))
    setara = setara_hari(tanggal, kuliah, kegiatan_hari, agenda_hari, kumpul.get(tanggal, []), daftar_deadline)
    hasil = susun_beban(tanggal, jam_aktif, isi, setara)

    jam_kuliah = sum(x["jam"] for x in isi if x["kategori"] == "akademik")
    hasil["komponen"] = {
        "jam_kuliah": round(jam_kuliah, 2),
        "jam_persiapan": round(sum(x["jam"] for x in isi if x["kategori"] == "persiapan"), 2),
        "jam_kegiatan_efektif": round(sum(x["jam"] * x["faktor"] for x in isi
                                          if x["kategori"] in layanan_kegiatan.KATEGORI_KEGIATAN), 2),
        "kuliah_pagi": int(any(x["jenis"] == "pagi" for x in setara)),
        "tekanan": beban_deadline(tanggal, daftar_deadline),
    }
    jam_pertama = min((j.jam_mulai for j in kuliah), default=None)
    hasil["jam_pertama"] = jam_pertama.strftime("%H.%M") if jam_pertama else None
    hasil["agenda"] = [nama_pendek(d.judul, singkatan=d.singkatan) for d in agenda_hari]
    hasil["kegiatan"] = [{"judul": x["judul"], "kategori": x["kategori"], "tingkat": x["tingkat"],
                          "jam_mulai": x["jam_mulai"].strftime("%H.%M"),
                          "jam_selesai": x["jam_selesai"].strftime("%H.%M")} for x in kegiatan_hari]
    return hasil


def prakiraan_beban(mulai=None, jumlah_hari=7, user_id=DEFAULT_USER_ID):
    """Prakiraan beban untuk `jumlah_hari` mulai `mulai` (default hari ini): daftar beban_hari."""
    mulai = mulai or waktu.hari_ini()
    jadwal = layanan_jadwal.jadwal_semester(layanan_jadwal.semester_aktif(user_id), user_id)
    daftar_deadline = deadline_aktif(user_id)
    persiapan = jam_persiapan_per_hari(mulai, jumlah_hari, user_id)
    agenda = agenda_per_hari(mulai, jumlah_hari, user_id)
    kumpul = kumpul_per_hari(mulai, jumlah_hari, user_id)
    kegiatan = kegiatan_per_hari(mulai, jumlah_hari, user_id)
    jam_aktif = jam_aktif_pengguna(user_id)
    hari = [beban_hari(mulai + timedelta(days=i), user_id, jadwal, daftar_deadline, persiapan, agenda, kumpul,
                       kegiatan, jam_aktif) for i in range(jumlah_hari)]
    terberat = max(hari, key=lambda h: h["persen"])
    return {
        "hari": hari,
        "terberat": {k: terberat[k] for k in ("tanggal", "hari", "persen", "level", "level_nama", "alasan")},
        "ada_data": bool(jadwal or daftar_deadline or kegiatan),
    }


def peringatan_dini(prakiraan):
    """Hari Penuh dalam 3 hari ke depan (hari ini sampai lusa)."""
    return [h for h in prakiraan["hari"][:HARI_PERINGATAN] if h["level"] == "penuh"]
