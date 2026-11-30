"""Penyusun rencana sesi persiapan (CP-SAT dengan cadangan greedy) dan perubahan pada sesi.

Aturan:
- Sisa kerja tiap deadline (services/estimasi.py) dipecah menjadi blok 60-120 menit.
- Rentang hari: sampai H-1 untuk agenda di kelas; sampai hari tenggat (selesai paling lambat
  1 jam sebelum jam tenggat) untuk tugas yang dikumpulkan.
- Kapasitas harian = maks_jam_belajar - 0,5 x jam_kuliah (minimal 0,5 jam), dikurangi sesi
  yang sudah dikunci atau selesai di hari itu.
- Slot di dalam jendela jam belajar, tidak menabrak kuliah (plus jeda 30 menit sesudahnya).
- Antar sesi persiapan selalu ada jeda 30 menit. Hanya pemindahan manual yang boleh berdempetan.
- Hari libur tidak diisi kecuali tidak ada cara lain.
- Sesi yang dikunci, selesai, atau (untuk hari ini) sudah mulai tidak pernah diubah.

Pada hari yang diprediksi model personal berstres >= 7, kapasitas dikurangi 30%.

Dua metode dengan masukan dan keluaran yang sama:
- "cpsat" (bawaan, services/cpsat.py): optimasi Constraint Programming.
- "greedy" (pembanding dan cadangan kalau CP-SAT gagal): deadline diurutkan dari tenggat
  terdekat lalu bobot terberat; tiap blok ditaruh di hari dengan sisa kapasitas terbesar
  (seri: hari dengan skor beban lebih rendah).
"""

import copy
import logging
import math
import time as jam_dinding
from datetime import datetime, time, timedelta

from models import DEFAULT_USER_ID, Deadline, Profil, SesiPersiapan, db
from services import beban, estimasi, prediksi, waktu
from services import jadwal as layanan_jadwal

log = logging.getLogger(__name__)

HORIZON = 14  # hari; deadline yang lebih jauh dicicil di horizon ini dulu
HORIZON_MAKS = 120
SLOT = 30  # menit
BLOK_MIN, BLOK_IDEAL, BLOK_MAKS = 60, 90, 120
JEDA_SETELAH_KULIAH = 30
JEDA_ANTAR_SESI = 30
SELISIH_SUSUN_ULANG = 30  # menit
BATAS_SEBELUM_KUMPUL = 60
TOLERANSI = 10  # menit; selisih pembulatan progres tidak dihitung sebagai kerja tambahan
POTONG_KAPASITAS_STRES = 0.3
METODE = ("cpsat", "greedy")


# ---------------------------------------------------------------------------
# Helper waktu
# ---------------------------------------------------------------------------

def menit(t):
    return t.hour * 60 + t.minute


def jam(m):
    return time(min(m // 60, 23), m % 60 if m < 24 * 60 else 59)


def naik_slot(m):
    return math.ceil(m / SLOT) * SLOT


def turun_slot(m):
    return int(m // SLOT) * SLOT


def bulatkan_kerja(sisa_jam):
    """Sisa kerja (jam) menjadi menit kelipatan 30."""
    m = sisa_jam * 60
    return 0 if m <= TOLERANSI else naik_slot(m - TOLERANSI)


def batas_deadline(d):
    """(hari terakhir yang boleh diisi, menit selesai paling lambat di hari itu atau None)."""
    if d.tempat == "kelas":
        return d.tanggal - timedelta(days=1), None
    jam_tenggat = d.jam or time(23, 59)
    return d.tanggal, max(0, menit(jam_tenggat) - BATAS_SEBELUM_KUMPUL)


def sebelum_batas(d, tanggal, selesai_menit):
    akhir, jam_akhir = batas_deadline(d)
    if tanggal > akhir:
        return False
    return not (tanggal == akhir and jam_akhir is not None and selesai_menit > jam_akhir)


# ---------------------------------------------------------------------------
# Inti greedy (fungsi murni, tanpa database)
# ---------------------------------------------------------------------------

def ukuran_blok(sisa):
    """Ukuran blok berikutnya (menit) untuk sisa kerja `sisa`."""
    if sisa <= BLOK_MAKS:
        return sisa
    blok = BLOK_IDEAL
    if sisa - blok < BLOK_MIN:  # jangan sisakan potongan kecil
        blok = sisa - BLOK_MIN
    return blok


def sibuk_sesi(mulai, selesai):
    """Rentang yang ditutup sebuah sesi. Jedanya dipasang di kedua sisi: kalau hanya di belakang,
    sesi yang ditaruh belakangan masih bisa selesai tepat saat sesi ini mulai."""
    return mulai - JEDA_ANTAR_SESI, selesai + JEDA_ANTAR_SESI


def cari_slot(hari, durasi, selesai_maks=None):
    """Menit mulai slot kosong pertama (kelipatan 30), atau None.

    `hari`: {"buka": menit, "tutup": menit, "sibuk": [(mulai, selesai)]}
    """
    tutup = hari["tutup"] if selesai_maks is None else min(hari["tutup"], selesai_maks)
    mulai = naik_slot(hari["buka"])
    while mulai + durasi <= tutup:
        bentrok = [s for m, s in hari["sibuk"] if mulai < s and m < mulai + durasi]
        if not bentrok:
            return mulai
        mulai = naik_slot(max(bentrok))
    return None


def susun_greedy(tugas, hari):
    """Menaruh blok persiapan.

    tugas: list {"id", "sisa" (menit), "akhir" (date), "jam_akhir" (menit|None), "urutan" (tuple)}
    hari : {date: {"kapasitas" (menit), "beban" (angka), "libur" (bool), "buka", "tutup",
                   "sibuk": [(mulai, selesai)], "awal": bool (di dalam horizon)}}
    Mengubah `hari` di tempat. Mengembalikan (daftar_sesi, {id: menit_kurang}).
    """
    hasil, kurang = [], {}
    for t in sorted(tugas, key=lambda x: x["urutan"]):
        sisa = t["sisa"]
        dipakai = {}  # tanggal -> jumlah blok deadline ini
        # Tahapan pelonggaran: horizon dulu, lalu seluruh rentang, lalu >1 blok per hari, lalu hari libur
        tahapan = [(False, 1, True), (False, 1, False), (False, 99, False), (True, 1, False), (True, 99, False)]
        for pakai_libur, maks_per_hari, hanya_awal in tahapan:
            while sisa > 0:
                kandidat = sorted(
                    (tgl for tgl, h in hari.items()
                     if tgl <= t["akhir"] and (pakai_libur or not h["libur"])
                     and (h["awal"] or not hanya_awal) and dipakai.get(tgl, 0) < maks_per_hari),
                    key=lambda tgl: (-hari[tgl]["kapasitas"], hari[tgl]["beban"], tgl),
                )
                minimal = min(BLOK_MIN, sisa)
                pilihan = None
                for tgl in kandidat:
                    h = hari[tgl]
                    durasi = min(ukuran_blok(sisa), turun_slot(h["kapasitas"]))
                    selesai_maks = t["jam_akhir"] if tgl == t["akhir"] else None
                    while durasi >= minimal and pilihan is None:
                        mulai = cari_slot(h, durasi, selesai_maks)
                        if mulai is not None:
                            pilihan = (tgl, mulai, durasi)
                        durasi -= SLOT
                    if pilihan:
                        break
                if pilihan is None:
                    break
                tgl, mulai, durasi = pilihan
                hari[tgl]["kapasitas"] -= durasi
                hari[tgl]["sibuk"].append(sibuk_sesi(mulai, mulai + durasi))
                dipakai[tgl] = dipakai.get(tgl, 0) + 1
                sisa -= durasi
                hasil.append({"deadline_id": t["id"], "tanggal": tgl, "mulai": mulai,
                              "selesai": mulai + durasi, "pelonggaran": hari[tgl]["libur"]})
        if sisa > 0:
            kurang[t["id"]] = sisa
    return hasil, kurang


# ---------------------------------------------------------------------------
# Susun rencana dari database
# ---------------------------------------------------------------------------

def _profil(user_id):
    profil = db.session.get(Profil, user_id)
    if profil is None:
        profil = Profil(id=user_id)
        db.session.add(profil)
        db.session.commit()
    return profil


def _jadwal_aktif(user_id):
    return layanan_jadwal.jadwal_semester(layanan_jadwal.semester_aktif(user_id), user_id)


def bangun_masalah(user_id=DEFAULT_USER_ID, mulai=None, horizon=HORIZON, sekarang=None):
    """Menyiapkan masukan penjadwal tanpa mengubah database.

    Mengembalikan {"tugas", "hari", "lepas", "buang", "terlewat", "deadline"}:
    - lepas    : sesi yang boleh disusun ulang, {(deadline, tanggal, mulai, selesai): baris}
    - buang    : baris yang harus dihapus (tidak sah lagi atau kembar)
    - terlewat : sesi kemarin yang belum dicentang
    """
    sekarang = sekarang or waktu.sekarang()
    mulai = mulai or sekarang.date()
    profil = _profil(user_id)
    jadwal = _jadwal_aktif(user_id)
    aktif = Deadline.query.filter(Deadline.user_id == user_id, Deadline.selesai.is_(False),
                                  Deadline.tanggal >= mulai).all()
    aktif_ids = {d.id for d in aktif}

    tetap, lepas, buang, terlewat = [], {}, [], []
    for s in SesiPersiapan.query.filter_by(user_id=user_id).all():
        if s.status == "terlewat":
            continue
        if s.status == "selesai":
            if s.tanggal >= mulai:
                tetap.append(s)
            continue
        if s.tanggal < mulai:
            terlewat.append(s)  # waktunya kembali ke sisa kerja
            continue
        sudah_mulai = s.tanggal == mulai and menit(s.jam_mulai) <= menit(sekarang.time())
        masih_sah = s.deadline_id in aktif_ids and sebelum_batas(s.deadline, s.tanggal, menit(s.jam_selesai))
        if masih_sah and (s.dikunci or sudah_mulai):
            tetap.append(s)
            continue
        kunci = (s.deadline_id, s.tanggal, menit(s.jam_mulai), menit(s.jam_selesai))
        if not masih_sah or kunci in lepas:
            buang.append(s)
        else:
            lepas[kunci] = s

    # Pekerjaan yang masih harus dijadwalkan
    tugas = []
    for d in aktif:
        sudah_terpasang = sum(s.menit for s in tetap if s.deadline_id == d.id and s.status == "rencana")
        sisa = max(0, bulatkan_kerja(estimasi.sisa_deadline(d)) - sudah_terpasang)
        if sisa:
            akhir, jam_akhir = batas_deadline(d)
            tugas.append({"id": d.id, "sisa": naik_slot(sisa), "akhir": akhir, "jam_akhir": jam_akhir,
                          "tenggat": d.tanggal, "bobot": d.bobot,
                          "urutan": (d.tanggal, d.jam or time(23, 59), -d.bobot, d.id)})

    # Keadaan tiap hari
    hari = {}
    if tugas:
        akhir_terjauh = max(t["akhir"] for t in tugas)
        jumlah = min(HORIZON_MAKS, max(horizon, (akhir_terjauh - mulai).days + 1))
        libur = profil.daftar_libur()
        daftar_deadline = beban.deadline_aktif(user_id)
        agenda = beban.agenda_per_hari(mulai, jumlah, user_id)
        kumpul = beban.kumpul_per_hari(mulai, jumlah, user_id)
        model = prediksi.ambil_model(user_id)
        asumsi = prediksi.kebiasaan_3_hari(user_id) if model else None
        for i in range(jumlah):
            tgl = mulai + timedelta(days=i)
            kuliah = [j for j in jadwal if j.hari == tgl.weekday()]
            tetap_hari = [s for s in tetap if s.tanggal == tgl]
            # Skor beban hari itu sebelum sesi baru ditaruh (tanpa batas atas 10)
            dasar = beban.skor_hari(tgl, user_id, jadwal, daftar_deadline,
                                    {tgl: sum(s.menit for s in tetap_hari) / 60}, agenda, kumpul)
            skor = sum(dasar["sumbangan"].values())
            stres = prediksi.prediksi(model, prediksi.fitur_hari(asumsi, dasar["komponen"])) if model else None

            kapasitas = max(0.5, profil.maks_jam_belajar - 0.5 * dasar["komponen"]["jam_kuliah"]) * 60
            if stres is not None and stres >= prediksi.BATAS_STRES_BERAT:
                kapasitas *= 1 - POTONG_KAPASITAS_STRES
            kapasitas -= sum(s.menit for s in tetap_hari)
            buka = menit(profil.jam_belajar_mulai)
            if tgl == sekarang.date():
                buka = max(buka, naik_slot(menit(sekarang.time()) + 1))
            sibuk = [(menit(j.jam_mulai), menit(j.jam_selesai) + JEDA_SETELAH_KULIAH) for j in kuliah]
            sibuk += [sibuk_sesi(menit(s.jam_mulai), menit(s.jam_selesai)) for s in tetap_hari]
            hari[tgl] = {"kapasitas": max(0, kapasitas), "beban": skor, "skor": skor, "stres": stres,
                         "libur": tgl.weekday() in libur, "buka": buka,
                         "tutup": menit(profil.jam_belajar_selesai), "sibuk": sibuk, "awal": i < horizon}

    return {"tugas": tugas, "hari": hari, "lepas": lepas, "buang": buang, "terlewat": terlewat,
            "deadline": aktif}


def selesaikan(metode, tugas, hari):
    """Menjalankan satu metode pada salinan `hari`. Mengembalikan (sesi, kurang, metode_dipakai).

    CP-SAT yang gagal (OR-Tools tidak terpasang atau tidak ada solusi) jatuh ke greedy.
    """
    if metode not in METODE:
        raise ValueError(f"metode tidak dikenal: {metode}")
    if metode == "cpsat":
        from services.cpsat import susun_cpsat

        try:
            sesi, kurang = susun_cpsat(tugas, copy.deepcopy(hari))
            return sesi, kurang, "cpsat"
        except Exception as e:  # cadangan: rencana harus tetap tersusun
            log.warning("CP-SAT gagal, memakai greedy: %s", e)
    sesi, kurang = susun_greedy(tugas, copy.deepcopy(hari))
    return sesi, kurang, "greedy"


def susun_rencana(user_id=DEFAULT_USER_ID, mulai=None, horizon=HORIZON, metode="cpsat", sekarang=None):
    """Menyusun ulang sesi berstatus 'rencana' yang tidak dikunci.

    Mengembalikan {"sesi": [...], "kurang": [{"deadline_id", "kurang_jam"}], "metode": ...,
    "dipindah": jumlah sesi lama yang tanggal atau jamnya berubah}.
    """
    sekarang = sekarang or waktu.sekarang()
    m = bangun_masalah(user_id, mulai, horizon, sekarang)
    lepas = m["lepas"]
    sesi, kurang, dipakai = selesaikan(metode, m["tugas"], m["hari"])

    # Sesi lama yang hilang per deadline, dicatat sebelum barisnya dihapus
    hilang = {}
    for s in m["buang"]:
        hilang[s.deadline_id] = hilang.get(s.deadline_id, 0) + 1

    for s in m["terlewat"]:
        s.status = "terlewat"
    for s in m["buang"]:
        db.session.delete(s)
    # Sesi yang hasilnya sama persis mempertahankan barisnya, supaya id-nya tidak
    # berganti setiap kali rencana disusun ulang
    baru = {}
    for s in sesi:
        if lepas.pop((s["deadline_id"], s["tanggal"], s["mulai"], s["selesai"]), None) is None:
            baru[s["deadline_id"]] = baru.get(s["deadline_id"], 0) + 1
            db.session.add(SesiPersiapan(user_id=user_id, deadline_id=s["deadline_id"], tanggal=s["tanggal"],
                                         jam_mulai=jam(s["mulai"]), jam_selesai=jam(s["selesai"])))
    for lama in lepas.values():
        hilang[lama.deadline_id] = hilang.get(lama.deadline_id, 0) + 1
        db.session.delete(lama)
    _profil(user_id).rencana_disusun = sekarang.date()
    db.session.commit()
    return {
        "sesi": sesi,
        "kurang": [{"deadline_id": i, "kurang_jam": m_ / 60} for i, m_ in kurang.items()],
        "metode": dipakai,
        "dipindah": hitung_dipindah(hilang, baru),
    }


def hitung_dipindah(hilang, baru):
    """Sesi "digeser" = sesi lama yang punya pengganti pada deadline yang sama. Sesi yang hanya
    dihapus (kerjanya berkurang) atau hanya ditambah (kerja baru) tidak dihitung."""
    return sum(min(jumlah, baru.get(i, 0)) for i, jumlah in hilang.items())


# ---------------------------------------------------------------------------
# Susun ulang hanya kalau perlu
# ---------------------------------------------------------------------------

def selisih_jadwal(deadline, hari_ini=None):
    """Sisa kerja dikurangi total sesi 'rencana' yang terjadwal, dalam menit.

    Positif = kerja belum terjadwal, negatif = sesi terjadwal berlebih.
    """
    hari_ini = hari_ini or waktu.hari_ini()
    if deadline.selesai or deadline.tanggal < hari_ini:
        return 0
    terjadwal = sum(s.menit for s in deadline.sesi if s.status == "rencana" and s.tanggal >= hari_ini)
    return bulatkan_kerja(estimasi.sisa_deadline(deadline)) - terjadwal


def perlu_susun_ulang(deadline):
    """True kalau selisih sisa kerja dan total sesi 'rencana' yang terjadwal >= 30 menit."""
    return abs(selisih_jadwal(deadline)) >= SELISIH_SUSUN_ULANG


def potret_selisih(daftar_deadline):
    """{id: selisih} sebelum sebuah aksi, untuk dibandingkan sesudahnya."""
    return {d.id: selisih_jadwal(d) for d in daftar_deadline}


def susun_ulang_jika_perlu(sebelum, user_id=DEFAULT_USER_ID):
    """Dipanggil setelah centang atau pencatatan progres. `sebelum` dari potret_selisih().

    Menyusun ulang hanya kalau ada deadline yang selisihnya sekarang >= 30 menit DAN berubah
    >= 30 menit akibat aksi itu. Syarat kedua mencegah deadline yang sejak awal "Kurang waktu"
    memicu susun ulang (dan menggeser sesi lain) di setiap centang.
    Mengembalikan jumlah sesi yang digeser.
    """
    daftar = Deadline.query.filter(Deadline.user_id == user_id, Deadline.id.in_(list(sebelum))).all()
    if any(perlu_susun_ulang(d) and abs(selisih_jadwal(d) - sebelum[d.id]) >= SELISIH_SUSUN_ULANG
           for d in daftar):
        return susun_rencana(user_id)["dipindah"]
    return 0


def pesan_dipindah(jumlah):
    return f"Rencana diperbarui, {jumlah} sesi digeser." if jumlah else ""


# ---------------------------------------------------------------------------
# Evaluasi: greedy vs CP-SAT (bahan laporan)
# ---------------------------------------------------------------------------

def _metrik(m, sesi, kurang, detik):
    tambahan = {}
    for s in sesi:
        jam_sesi = (s["selesai"] - s["mulai"]) / 60
        tambahan[s["tanggal"]] = tambahan.get(s["tanggal"], 0) + beban.BOBOT["jam_persiapan"] * jam_sesi
    skor = [h["skor"] + tambahan.get(tgl, 0) for tgl, h in m["hari"].items()]
    jarak = []
    for t in m["tugas"]:
        tanggal = [s["tanggal"] for s in sesi if s["deadline_id"] == t["id"]]
        if tanggal:
            jarak.append((t["tenggat"] - max(tanggal)).days)
    return {
        "beban_puncak": round(max(skor, default=0), 1),
        "hari_badai": sum(1 for x in skor if x > 8),
        "kurang": None if kurang is None else len(kurang),
        "jarak_sesi_terakhir": round(sum(jarak) / len(jarak), 1) if jarak else None,
        "waktu_ms": None if detik is None else round(detik * 1000),
    }


def bandingkan(user_id=DEFAULT_USER_ID, sekarang=None):
    """Menjalankan semua metode pada masalah yang sama tanpa menyimpan apa pun.

    "tanpa_rencana" (semua sisa kerja dikerjakan H-1) menjadi pembanding paling dasar.
    """
    sekarang = sekarang or waktu.sekarang()
    m = bangun_masalah(user_id, sekarang=sekarang)
    dasar = [{"deadline_id": t["id"], "mulai": 0, "selesai": t["sisa"],
              "tanggal": max(sekarang.date(), t["tenggat"] - timedelta(days=1))} for t in m["tugas"]]
    hasil = {"tanpa_rencana": _metrik(m, dasar, None, None)}
    if "ortools" not in __import__("sys").modules:
        from ortools.sat.python import cp_model  # noqa: F401  (impor tidak ikut dihitung)
    for metode in ("greedy", "cpsat"):
        awal = jam_dinding.perf_counter()
        sesi, kurang, dipakai = selesaikan(metode, m["tugas"], m["hari"])
        hasil[metode] = {**_metrik(m, sesi, kurang, jam_dinding.perf_counter() - awal), "metode": dipakai}
    db.session.rollback()
    return {"jumlah_tugas": len(m["tugas"]), "jumlah_hari": len(m["hari"]), "hasil": hasil}


def susun_harian_jika_perlu(user_id=DEFAULT_USER_ID):
    """Sekali sehari saat halaman pertama dibuka: tangani sesi yang terlewat.

    Mengembalikan hasil susun_rencana(), atau None kalau hari ini sudah disusun.
    """
    if _profil(user_id).rencana_disusun != waktu.hari_ini():
        return susun_rencana(user_id)
    return None


# ---------------------------------------------------------------------------
# Status deadline (dibaca dari rencana yang tersimpan)
# ---------------------------------------------------------------------------

def status_deadline(d, hari_ini=None, libur=frozenset()):
    """{"kode", "kata", "keterangan", "sisa_jam", "kurang_jam"} untuk satu deadline."""
    hari_ini = hari_ini or waktu.hari_ini()
    if d.selesai:
        return {"kode": "selesai", "kata": "Selesai", "keterangan": "", "sisa_jam": 0, "kurang_jam": 0}
    sisa = bulatkan_kerja(estimasi.sisa_deadline(d))
    if d.tanggal < hari_ini:
        return {"kode": "kurang", "kata": "Lewat tenggat", "keterangan": "tandai selesai atau ubah tanggal",
                "sisa_jam": sisa / 60, "kurang_jam": 0}
    terencana = [s for s in d.sesi if s.status == "rencana" and s.tanggal >= hari_ini]
    kurang = max(0, sisa - sum(s.menit for s in terencana))
    angka = estimasi.angka
    if kurang > 0:
        return {"kode": "kurang", "kata": "Kurang waktu", "keterangan": f"kurang {angka(kurang / 60)} jam",
                "sisa_jam": sisa / 60, "kurang_jam": kurang / 60}
    if sisa == 0:
        return {"kode": "aman", "kata": "Aman", "keterangan": "persiapan beres", "sisa_jam": 0, "kurang_jam": 0}
    akhir, _ = batas_deadline(d)
    mepet = (d.tanggal - hari_ini).days <= 2 or any(
        s.tanggal == akhir or s.tanggal.weekday() in libur for s in terencana)
    return {"kode": "mepet" if mepet else "aman", "kata": "Mepet" if mepet else "Aman",
            "keterangan": f"sisa {angka(sisa / 60)} jam" if mepet else "tercicil rapi",
            "sisa_jam": sisa / 60, "kurang_jam": 0}


# ---------------------------------------------------------------------------
# Perubahan sesi oleh pengguna (dipanggil sebelum susun ulang)
# ---------------------------------------------------------------------------

class SesiError(ValueError):
    """Perubahan sesi tidak diizinkan; pesannya ditampilkan ke pengguna."""


def format_durasi(menit_durasi):
    """Format durasi menit gaya Indonesia: 30 -> '30 mnt', 90 -> '1,5 jam', 75 -> '1 jam 15 mnt'."""
    m = int(menit_durasi)
    if m < 60:
        return f"{m} mnt"
    if m % 30 == 0:
        return f"{estimasi.angka(m / 60)} jam"
    jam_utuh, sisa_mnt = divmod(m, 60)
    return f"{jam_utuh} jam {sisa_mnt} mnt"


def catatan_terakhir(deadline):
    """Sesi 'selesai' terakhir yang dicatat pada deadline ini, atau None."""
    selesai = [s for s in deadline.sesi if s.status == "selesai"]
    if not selesai:
        return None
    return max(selesai, key=lambda s: (s.dicatat_pada or datetime.min, s.tanggal, s.jam_mulai, s.id))


def catat_sesi(sesi, menit_durasi, persen=None, jam_nyata=None, sekarang=None):
    """Mencatat hasil sebuah sesi persiapan.

    menit_durasi : lama mengerjakan (5-720).
    persen       : progres keseluruhan deadline setelah sesi ini (0-100). None = dihitung
                   otomatis dari waktu. Tidak boleh lebih kecil dari progres sekarang.
    jam_nyata    : opsional, hanya dipakai saat persen = 100 (0,5-200).
    """
    if sesi.status == "selesai":
        raise SesiError("Sesi ini sudah dicatat. Batalkan dulu kalau mau mengubahnya.")
    if isinstance(menit_durasi, bool) or not isinstance(menit_durasi, int) or not 5 <= menit_durasi <= 12 * 60:
        raise SesiError("Lama pengerjaan harus antara 5 menit dan 12 jam.")

    d = sesi.deadline
    sebelum = d.progres

    if persen is None:
        persen_baru = max(sebelum, estimasi.progres_otomatis(d.estimasi_jam, estimasi.menit_terpakai(d) + menit_durasi))
    else:
        if isinstance(persen, bool) or not isinstance(persen, int) or not 0 <= persen <= 100:
            raise SesiError("Progres harus berupa bilangan bulat antara 0 dan 100.")
        if persen < sebelum:
            raise SesiError(f"Progres tidak boleh lebih kecil dari progres sekarang ({sebelum}%).")
        persen_baru = persen

    jam_nyata_bersih = None
    if jam_nyata is not None:
        if persen_baru != 100:
            raise SesiError("Total jam nyata hanya diisi saat progres 100%.")
        if isinstance(jam_nyata, bool):
            raise SesiError("Total jam nyata harus antara 0,5 dan 200 jam.")
        try:
            jam_nyata_float = float(jam_nyata)
        except (TypeError, ValueError):
            raise SesiError("Total jam nyata harus antara 0,5 dan 200 jam.")
        if not 0.5 <= jam_nyata_float <= 200:
            raise SesiError("Total jam nyata harus antara 0,5 dan 200 jam.")
        jam_nyata_bersih = round(jam_nyata_float, 2)

    sesi.progres_sebelum = sebelum
    sesi.progres_sesudah = persen_baru
    sesi.menit_realisasi = menit_durasi
    sesi.dicatat_pada = sekarang or waktu.sekarang()
    sesi.status = "selesai"
    d.progres = persen_baru

    sesi_dihapus = 0
    deadline_selesai = persen_baru == 100
    if deadline_selesai:
        d.selesai = True
        sesi.menyelesaikan = True
        if jam_nyata_bersih is not None:
            d.jam_nyata = jam_nyata_bersih
        sisa_rencana = SesiPersiapan.query.filter(
            SesiPersiapan.deadline_id == d.id,
            SesiPersiapan.status == "rencana",
            SesiPersiapan.id != sesi.id,
        ).all()
        for lain in sisa_rencana:
            db.session.delete(lain)
        sesi_dihapus = len(sisa_rencana)
    else:
        sesi.menyelesaikan = False

    db.session.flush()
    if sesi_dihapus:
        db.session.expire(d, ["sesi"])

    return {
        "progres": d.progres,
        "sisa_jam": estimasi.sisa_deadline(d),
        "deadline_selesai": deadline_selesai,
        "sesi_dihapus": sesi_dihapus,
    }


def tidak_sempat(sesi):
    """Menandai sesi sebagai 'terlewat' tanpa mencatat menit atau progres."""
    if sesi.status != "rencana":
        raise SesiError("Hanya sesi yang belum selesai yang bisa ditandai tidak sempat.")
    sesi.status = "terlewat"
    sesi.dikunci = False
    db.session.flush()


def batalkan_catatan(sesi):
    """Mengembalikan catatan sesi terakhir pada deadline itu."""
    if sesi.status != "selesai":
        raise SesiError("Sesi ini belum dicatat.")
    d = sesi.deadline
    terakhir = catatan_terakhir(d)
    if terakhir is not None and terakhir.id != sesi.id:
        raise SesiError("Batalkan dulu catatan sesi yang lebih baru.")

    d.progres = sesi.progres_sebelum if sesi.progres_sebelum is not None else 0
    if sesi.menyelesaikan:
        d.selesai = False
        d.jam_nyata = None
    sesi.status = "rencana"
    sesi.menit_realisasi = None
    sesi.progres_sebelum = None
    sesi.progres_sesudah = None
    sesi.menyelesaikan = False
    sesi.dicatat_pada = None
    sesi.dikunci = True
    db.session.flush()
    return {
        "progres": d.progres,
        "sisa_jam": estimasi.sisa_deadline(d),
        "deadline_selesai": d.selesai,
        "sesi_dihapus": 0,
    }


def tandai_selesai(s, menit_realisasi=None):
    """Pembungkus kompatibilitas: mencatat sesi dengan progres otomatis."""
    if s.status == "selesai":
        return
    durasi = s.menit if menit_realisasi is None else menit_realisasi
    if isinstance(durasi, bool) or not isinstance(durasi, int):
        raise SesiError("Lama pengerjaan harus antara 5 menit dan 12 jam.")
    return catat_sesi(s, durasi)


def batalkan_selesai(s):
    """Pembungkus kompatibilitas: membatalkan catatan sesi."""
    if s.status != "selesai":
        return
    return batalkan_catatan(s)


def pindahkan(s, tanggal, mulai, user_id=DEFAULT_USER_ID, hari_ini=None):
    """Memindahkan sesi (drag & drop atau menu "Pindahkan"), lalu menguncinya."""
    hari_ini = hari_ini or waktu.hari_ini()
    if s.status != "rencana":
        raise SesiError("Sesi yang sudah selesai tidak bisa dipindah.")
    if tanggal < hari_ini:
        raise SesiError("Tidak bisa dipindah ke hari yang sudah lewat.")
    awal = menit(mulai)
    akhir = awal + s.menit
    if akhir > 24 * 60 - 1:
        raise SesiError("Sesi jadi melewati tengah malam.")
    if not sebelum_batas(s.deadline, tanggal, akhir):
        batas = "sebelum hari H" if s.deadline.tempat == "kelas" else "paling lambat 1 jam sebelum tenggat"
        raise SesiError(f"Persiapan {s.deadline.judul} harus {batas}.")
    for j in _jadwal_aktif(user_id):
        if j.hari == tanggal.weekday() and awal < menit(j.jam_selesai) and menit(j.jam_mulai) < akhir:
            raise SesiError(f"Bentrok dengan kuliah {j.matkul}.")
    lain = SesiPersiapan.query.filter(SesiPersiapan.user_id == user_id, SesiPersiapan.tanggal == tanggal,
                                      SesiPersiapan.status != "terlewat", SesiPersiapan.id != s.id)
    for x in lain:
        # Sesi lain yang belum dikunci akan disusun ulang, jadi hanya yang tetap yang dianggap bentrok
        if (x.dikunci or x.status == "selesai") and awal < menit(x.jam_selesai) and menit(x.jam_mulai) < akhir:
            raise SesiError(f"Bentrok dengan sesi {x.deadline.judul}.")
    s.tanggal, s.jam_mulai, s.jam_selesai = tanggal, jam(awal), jam(akhir)
    s.dikunci = True
