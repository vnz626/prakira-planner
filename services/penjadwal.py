"""Penyusun rencana sesi persiapan (CP-SAT dengan cadangan greedy) dan perubahan pada sesi.

Aturan:
- Sisa kerja tiap deadline (services/estimasi.py) dipecah menjadi blok 60-120 menit.
- Rentang hari: sampai H-1 untuk agenda di kelas; sampai hari tenggat (selesai paling lambat
  1 jam sebelum jam tenggat) untuk tugas yang dikumpulkan.
- Kapasitas harian = maks_jam_belajar - 0,5 x (jam_kuliah + jam kegiatan efektif) (minimal 0,5 jam),
  dikurangi sesi yang sudah dikunci atau selesai di hari itu. Jam kegiatan efektif = jam x faktor
  tingkat (kegiatan "memulihkan" tidak mengurangi kapasitas).
- Slot di dalam jendela jam belajar, tidak menabrak kuliah maupun kegiatan (plus jeda 30 menit
  sesudahnya; 15 menit untuk kegiatan "memulihkan").
- Antar sesi persiapan selalu ada jeda 30 menit. Hanya pemindahan manual yang boleh berdempetan.
- Hari libur tidak diisi kecuali tidak ada cara lain.
- Sesi yang dikunci, selesai, atau (untuk hari ini) sudah mulai tidak pernah diubah.

Pada hari yang diprediksi model personal berstres >= 7, kapasitas dikurangi 30%.

Dua metode dengan masukan dan keluaran yang sama:
- "cpsat" (bawaan, services/cpsat.py): optimasi Constraint Programming.
- "greedy" (pembanding dan cadangan kalau CP-SAT gagal): deadline diurutkan dari tenggat
  terdekat lalu bobot terberat; tiap blok ditaruh di hari dengan sisa kapasitas terbesar
  (seri: hari dengan persen beban lebih rendah).
"""

import copy
import logging
import math
import time as jam_dinding
from datetime import datetime, time, timedelta

from models import DEFAULT_USER_ID, Deadline, KapasitasKhusus, Profil, SesiPersiapan, db
from services import beban, estimasi, prediksi, waktu
from services import kegiatan as layanan_kegiatan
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
TOLERANSI_TERTINGGAL = 10  # poin persen di bawah target sebelum dianggap tertinggal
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
    if d.tempat in ("kelas", "kegiatan"):  # agenda: persiapan selesai sebelum hari H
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


def _tempatkan_sesi_tugas(t, hasil, hari, dipakai, tahapan, tugas_map):
    """Mencoba menempatkan sisa blok tugas `t` sesuai daftar tahapan pelonggaran."""
    sisa = t["sisa"]
    kejar = bool(t.get("kejar", False))
    for pakai_libur, maks_per_hari, hanya_awal, pakai_darurat in tahapan:
        while sisa > 0:
            kandidat = sorted(
                (
                    tgl for tgl, h in hari.items()
                    if tgl <= t["akhir"]
                    and tgl not in t.get("hindari", ())
                    and (pakai_libur or not h["libur"])
                    and (h["awal"] or not hanya_awal)
                    and dipakai.get(tgl, 0) < maks_per_hari
                ),
                key=lambda tgl: (
                    - (hari[tgl]["kapasitas"] + (hari[tgl].get("darurat", 0) if pakai_darurat else 0)),
                    hari[tgl]["beban"],
                    tgl,
                ),
            )
            minimal = min(BLOK_MIN, sisa)
            pilihan = None
            for tgl in kandidat:
                h = hari[tgl]
                tersedia = h["kapasitas"] + (h.get("darurat", 0) if pakai_darurat else 0)
                durasi = min(ukuran_blok(sisa), turun_slot(tersedia))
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
            h = hari[tgl]
            pakai_normal = min(max(0, h["kapasitas"]), durasi)
            sisa_ke_darurat = durasi - pakai_normal
            h["kapasitas"] -= pakai_normal
            if sisa_ke_darurat > 0:
                h["darurat"] = max(0, h.get("darurat", 0) - sisa_ke_darurat)
            h["sibuk"].append(sibuk_sesi(mulai, mulai + durasi))
            dipakai[tgl] = dipakai.get(tgl, 0) + 1
            sisa -= durasi
            hasil.append({
                "deadline_id": t["id"],
                "tanggal": tgl,
                "mulai": mulai,
                "selesai": mulai + durasi,
                "pelonggaran": h["libur"],
                "darurat": sisa_ke_darurat > 0,
            })
        # Sebelum masuk ke jam darurat, coba geser sesi tugas non-kejar yang tenggatnya masih jauh
        if kejar and sisa > 0 and not pakai_darurat and not pakai_libur and maks_per_hari >= 2:
            sisa = _geser_non_kejar_untuk_kejar(t, sisa, hasil, hari, dipakai, tugas_map)
    return sisa


def _geser_non_kejar_untuk_kejar(t, sisa, hasil, hari, dipakai, tugas_map):
    """Satu putaran: kembalikan sesi non-kejar yang tenggatnya jauh dari hari <= t['akhir']."""
    kandidat_cabut = [
        idx for idx, s in enumerate(hasil)
        if not tugas_map.get(s["deadline_id"], {}).get("kejar", False)
        and s["tanggal"] <= t["akhir"]
        and tugas_map.get(s["deadline_id"], {}).get("akhir", t["akhir"]) > t["akhir"]
    ]
    if not kandidat_cabut:
        return sisa
    dicabut = []
    for idx in sorted(kandidat_cabut, reverse=True):
        s = hasil.pop(idx)
        tgl = s["tanggal"]
        dur = s["selesai"] - s["mulai"]
        hari[tgl]["kapasitas"] += dur
        sibuk_target = sibuk_sesi(s["mulai"], s["selesai"])
        if sibuk_target in hari[tgl]["sibuk"]:
            hari[tgl]["sibuk"].remove(sibuk_target)
        dicabut.append(s)

    # Coba tempatkan sisa tugas kejar di ruang yang baru terbuka
    sisa = _tempatkan_sesi_tugas(
        {**t, "sisa": sisa}, hasil, hari, dipakai, [(False, 2, False, False)], tugas_map
    )

    # Kembalikan tugas yang dicabut ke antrean hari lain (normal lalu libur, tanpa darurat)
    per_tugas = {}
    for s in dicabut:
        per_tugas[s["deadline_id"]] = per_tugas.get(s["deadline_id"], 0) + (s["selesai"] - s["mulai"])
    for did, m_dicabut in per_tugas.items():
        tj = tugas_map[did]
        dipakai_lain = {}
        for x in hasil:
            if x["deadline_id"] == did:
                dipakai_lain[x["tanggal"]] = dipakai_lain.get(x["tanggal"], 0) + 1
        _tempatkan_sesi_tugas(
            {**tj, "sisa": m_dicabut},
            hasil,
            hari,
            dipakai_lain,
            [(False, 1, True, False), (False, 1, False, False), (False, 99, False, False), (True, 1, False, False)],
            tugas_map,
        )
    return sisa


def susun_greedy(tugas, hari):
    """Menaruh blok persiapan.

    tugas: list {"id", "sisa" (menit), "akhir" (date), "jam_akhir" (menit|None), "urutan" (tuple)}
    hari : {date: {"kapasitas" (menit), "beban" (angka), "libur" (bool), "buka", "tutup",
                   "sibuk": [(mulai, selesai)], "awal": bool (di dalam horizon)}}
    Mengubah `hari` di tempat. Mengembalikan (daftar_sesi, {id: menit_kurang}).
    """
    hasil, kurang = [], {}
    tugas_urut = sorted(
        tugas,
        key=lambda x: (
            not x.get("kejar", False),
            not x.get("prioritas", False),
            x["akhir"],
            -x.get("bobot", 2),
            x["urutan"],
        ),
    )
    tugas_map = {t["id"]: t for t in tugas_urut}
    for t in tugas_urut:
        dipakai = {}  # tanggal -> jumlah blok deadline ini
        if t.get("kejar", False):
            tahapan = [
                (False, 1, True, False),
                (False, 1, False, False),
                (False, 2, False, False),
                (False, 2, False, True),
                (True, 2, False, True),
            ]
        else:
            tahapan = [
                (False, 1, True, False),
                (False, 1, False, False),
                (False, 99, False, False),
                (True, 1, False, False),
                (True, 99, False, False),
            ]
        sisa = _tempatkan_sesi_tugas(t, hasil, hari, dipakai, tahapan, tugas_map)
        if sisa > 0:
            kurang[t["id"]] = sisa
    return hasil, kurang


# ---------------------------------------------------------------------------
# Susun rencana dari database
# ---------------------------------------------------------------------------

def kapasitas_dasar(maks_jam_belajar, komponen):
    """Kapasitas sesi persiapan (jam) sebelum penyesuaian stres dan tambahan khusus."""
    return max(0.5, maks_jam_belajar - 0.5 * (komponen["jam_kuliah"] + komponen["jam_kegiatan_efektif"]))


def _profil(user_id):
    profil = db.session.get(Profil, user_id)
    if profil is None:
        profil = Profil(id=user_id)
        db.session.add(profil)
        db.session.commit()
    return profil


def _jadwal_aktif(user_id):
    return layanan_jadwal.jadwal_semester(layanan_jadwal.semester_aktif(user_id), user_id)


def bangun_masalah(user_id=DEFAULT_USER_ID, mulai=None, horizon=HORIZON, sekarang=None, hindari=None):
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
    libur = profil.daftar_libur()
    tugas = []
    for d in aktif:
        sudah_terpasang = sum(s.menit for s in tetap if s.deadline_id == d.id and s.status == "rencana")
        sisa = max(0, bulatkan_kerja(estimasi.sisa_deadline(d)) - sudah_terpasang)
        if sisa:
            akhir, jam_akhir = batas_deadline(d)
            tugas.append({
                "id": d.id,
                "sisa": naik_slot(sisa),
                "akhir": akhir,
                "jam_akhir": jam_akhir,
                "tenggat": d.tanggal,
                "bobot": d.bobot,
                "kejar": adalah_kejar(d, mulai, libur),
                "prioritas": bool(d.prioritas),
                "hari_ke_batas": max(1, (akhir - mulai).days),
                "urutan": (d.tanggal, d.jam or time(23, 59), -d.bobot, d.id),
                "hindari": frozenset((hindari or {}).get(d.id, ())),
            })

    # Keadaan tiap hari
    hari = {}
    if tugas:
        akhir_terjauh = max(t["akhir"] for t in tugas)
        jumlah = min(HORIZON_MAKS, max(horizon, (akhir_terjauh - mulai).days + 1))
        daftar_deadline = beban.deadline_aktif(user_id)
        agenda = beban.agenda_per_hari(mulai, jumlah, user_id)
        kumpul = beban.kumpul_per_hari(mulai, jumlah, user_id)
        kegiatan = beban.kegiatan_per_hari(mulai, jumlah, user_id)
        jam_aktif = float(profil.jam_aktif or beban.JAM_AKTIF_DEFAULT)
        khusus_map = {
            k.tanggal: k
            for k in KapasitasKhusus.query.filter(
                KapasitasKhusus.user_id == user_id,
                KapasitasKhusus.tanggal >= mulai,
            ).all()
        }
        sebelumnya_per_hari = {}
        for s in lepas.values():
            blok = max(1, s.menit // SLOT)
            sebelumnya_per_hari.setdefault(s.tanggal, {})
            sebelumnya_per_hari[s.tanggal][s.deadline_id] = (
                sebelumnya_per_hari[s.tanggal].get(s.deadline_id, 0) + blok
            )
        jam_darurat_menit = max(0, int(round((profil.jam_darurat if profil.jam_darurat is not None else 2.0) * 60)))
        model = prediksi.ambil_model(user_id)
        asumsi = prediksi.kebiasaan_3_hari(user_id) if model else None
        for i in range(jumlah):
            tgl = mulai + timedelta(days=i)
            kuliah = [j for j in jadwal if j.hari == tgl.weekday()]
            tetap_hari = [s for s in tetap if s.tanggal == tgl]
            # Persen beban hari itu sebelum sesi baru ditaruh (sesi tetap sudah ikut dihitung)
            dasar = beban.beban_hari(tgl, user_id, jadwal, daftar_deadline,
                                     {tgl: sum(s.menit for s in tetap_hari) / 60}, agenda, kumpul,
                                     kegiatan, jam_aktif)
            persen = dasar["persen"]
            stres = prediksi.prediksi(model, prediksi.fitur_hari(asumsi, dasar["komponen"])) if model else None

            kapasitas = kapasitas_dasar(profil.maks_jam_belajar, dasar["komponen"]) * 60
            if stres is not None and stres >= prediksi.BATAS_STRES_BERAT:
                kapasitas *= 1 - POTONG_KAPASITAS_STRES
            khusus = khusus_map.get(tgl)
            if khusus:
                kapasitas += khusus.tambah_menit
            kapasitas -= sum(s.menit for s in tetap_hari)
            buka = menit(profil.jam_belajar_mulai)
            if tgl == sekarang.date():
                buka = max(buka, naik_slot(menit(sekarang.time()) + 1))
            tutup = menit(profil.jam_belajar_selesai)
            darurat = jam_darurat_menit if tutup - buka >= SLOT else 0
            libur_hari = tgl.weekday() in libur and not (khusus and khusus.buka_libur)
            sibuk = [(menit(j.jam_mulai), menit(j.jam_selesai) + JEDA_SETELAH_KULIAH) for j in kuliah]
            sibuk += [(menit(x["jam_mulai"]), menit(x["jam_selesai"]) + layanan_kegiatan.jeda_setelah(x["tingkat"]))
                      for x in kegiatan.get(tgl, [])]
            sibuk += [sibuk_sesi(menit(s.jam_mulai), menit(s.jam_selesai)) for s in tetap_hari]
            hari[tgl] = {
                "kapasitas": max(0, kapasitas),
                "kapasitas_normal": max(0, kapasitas),
                "darurat": darurat,
                "sebelumnya": sebelumnya_per_hari.get(tgl, {}),
                "beban": persen,
                "persen": persen,
                "persen_per_blok": SLOT / 60 / jam_aktif * 100,
                "stres": stres,
                "libur": libur_hari,
                "buka": buka,
                "tutup": tutup,
                "sibuk": sibuk,
                "awal": i < horizon,
            }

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


def bulat_setengah_atas(x):
    """Pembulatan setengah ke atas (2,5 -> 3; 62,5 -> 63)."""
    return int(math.floor(x + 0.5))


def hitung_target_sesi(progres_sekarang, daftar_menit, kurang_menit=0):
    """Target progres kumulatif (%) untuk tiap sesi rencana, diurutkan menurut waktu."""
    if not daftar_menit:
        return []
    total = sum(daftar_menit) + max(0, kurang_menit)
    if total <= 0:
        return [progres_sekarang for _ in daftar_menit]
    hasil = []
    kum = 0
    for m in daftar_menit:
        kum += m
        nilai = bulat_setengah_atas(progres_sekarang + (100 - progres_sekarang) * (kum / total))
        hasil.append(max(progres_sekarang, min(100, nilai)))
    if kurang_menit <= 0:
        hasil[-1] = 100
    return hasil


def _terapkan_rencana_ke_sesi(m, sesi, user_id, tetap_ids=None):
    """Menerapkan hasil `selesaikan` ke tabel `sesi_persiapan` (belum commit).

    Mengembalikan (hilang_dict, baru_dict, baru_objs).
    """
    lepas = dict(m["lepas"])
    hilang = {}
    for s in m["buang"]:
        hilang[s.deadline_id] = hilang.get(s.deadline_id, 0) + 1
    for s in m["terlewat"]:
        s.status = "terlewat"
    for s in m["buang"]:
        db.session.delete(s)
    baru = {}
    baru_objs = []
    for s in sesi:
        kunci = (s["deadline_id"], s["tanggal"], s["mulai"], s["selesai"])
        if lepas.pop(kunci, None) is None:
            baru[s["deadline_id"]] = baru.get(s["deadline_id"], 0) + 1
            obj = SesiPersiapan(
                user_id=user_id,
                deadline_id=s["deadline_id"],
                tanggal=s["tanggal"],
                jam_mulai=jam(s["mulai"]),
                jam_selesai=jam(s["selesai"]),
            )
            db.session.add(obj)
            baru_objs.append(obj)
    for lama in lepas.values():
        hilang[lama.deadline_id] = hilang.get(lama.deadline_id, 0) + 1
        db.session.delete(lama)
    db.session.flush()
    return hilang, baru, baru_objs


def _isi_target_progres(deadlines, mulai, kurang):
    """Mengisi `target_progres` pada semua sesi `rencana` untuk setiap deadline aktif."""
    for d in deadlines:
        rencana_dl = (
            SesiPersiapan.query.filter(
                SesiPersiapan.deadline_id == d.id,
                SesiPersiapan.status == "rencana",
                SesiPersiapan.tanggal >= mulai,
            )
            .order_by(SesiPersiapan.tanggal, SesiPersiapan.jam_mulai, SesiPersiapan.id)
            .all()
        )
        targets = hitung_target_sesi(d.progres, [s.menit for s in rencana_dl], kurang.get(d.id, 0))
        for s, target in zip(rencana_dl, targets):
            s.target_progres = target


def susun_rencana(user_id=DEFAULT_USER_ID, mulai=None, horizon=HORIZON, metode="cpsat", sekarang=None,
                  hindari=None):
    """Menyusun ulang sesi berstatus 'rencana' yang tidak dikunci.

    Mengembalikan {"sesi": [...], "kurang": [{"deadline_id", "kurang_jam"}], "metode": ...,
    "dipindah": jumlah sesi lama yang tanggal atau jamnya berubah, "id_berubah": [...]}.
    `hindari`: {deadline_id: {tanggal}} hari yang tidak boleh dipakai deadline itu kali ini.
    """
    sekarang = sekarang or waktu.sekarang()
    mulai_tgl = mulai or sekarang.date()
    m = bangun_masalah(user_id, mulai_tgl, horizon, sekarang, hindari)
    sesi, kurang, dipakai = selesaikan(metode, m["tugas"], m["hari"])
    hilang, baru, baru_objs = _terapkan_rencana_ke_sesi(m, sesi, user_id)
    _isi_target_progres(m["deadline"], mulai_tgl, kurang)
    _profil(user_id).rencana_disusun = sekarang.date()
    db.session.commit()
    return {
        "sesi": sesi,
        "kurang": [{"deadline_id": i, "kurang_jam": m_ / 60} for i, m_ in kurang.items()],
        "metode": dipakai,
        "dipindah": hitung_dipindah(hilang, baru),
        "id_berubah": [obj.id for obj in baru_objs],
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


def susun_ulang_lengkap_jika_perlu(sebelum, user_id=DEFAULT_USER_ID):
    """Seperti susun_ulang_jika_perlu(), tapi mengembalikan hasil lengkap susun_rencana() atau None."""
    daftar = Deadline.query.filter(Deadline.user_id == user_id, Deadline.id.in_(list(sebelum))).all()
    if any(
        (perlu_susun_ulang(d) and abs(selisih_jadwal(d) - sebelum[d.id]) >= SELISIH_SUSUN_ULANG)
        or (target_tertinggal(d) is not None and selisih_jadwal(d) > 0)
        for d in daftar
    ):
        return susun_rencana(user_id)
    return None


def susun_ulang_jika_perlu(sebelum, user_id=DEFAULT_USER_ID):
    """Dipanggil setelah centang atau pencatatan progres. `sebelum` dari potret_selisih().

    Mengembalikan jumlah sesi yang digeser.
    """
    hasil = susun_ulang_lengkap_jika_perlu(sebelum, user_id)
    return hasil["dipindah"] if hasil else 0


def pesan_dipindah(jumlah):
    return f"Rencana diperbarui, {jumlah} sesi digeser." if jumlah else ""


# ---------------------------------------------------------------------------
# Evaluasi: greedy vs CP-SAT (bahan laporan)
# ---------------------------------------------------------------------------

def _metrik(m, sesi, kurang, detik):
    tambahan = {}
    for s in sesi:
        per_blok = m["hari"].get(s["tanggal"], {}).get("persen_per_blok", SLOT / 60 / beban.JAM_AKTIF_DEFAULT * 100)
        tambahan[s["tanggal"]] = tambahan.get(s["tanggal"], 0) + (s["selesai"] - s["mulai"]) / SLOT * per_blok
    persen = [h["persen"] + tambahan.get(tgl, 0) for tgl, h in m["hari"].items()]
    jarak = []
    for t in m["tugas"]:
        tanggal = [s["tanggal"] for s in sesi if s["deadline_id"] == t["id"]]
        if tanggal:
            jarak.append((t["tenggat"] - max(tanggal)).days)
    return {
        "beban_puncak": round(max(persen, default=0)),
        "hari_penuh": sum(1 for x in persen if x > beban.BATAS_PENUH),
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

def target_tertinggal(d):
    """Target tertinggi dari sesi yang sudah lewat waktunya bila progres tertinggal > 10 poin."""
    if d.selesai:
        return None
    tertinggal = [
        s.target_progres for s in d.sesi
        if s.status in ("selesai", "terlewat")
        and s.target_progres is not None
        and s.target_progres > d.progres + TOLERANSI_TERTINGGAL
    ]
    return max(tertinggal) if tertinggal else None


def adalah_kejar(d, hari_ini=None, libur=frozenset()):
    """True jika deadline berstatus 'tertinggal' atau 'kurang' (sudah pernah dijadwalkan)."""
    if d.selesai:
        return False
    if target_tertinggal(d) is not None:
        return True
    return bool(d.sesi) and status_deadline(d, hari_ini, libur)["kode"] == "kurang"


def status_deadline(d, hari_ini=None, libur=frozenset()):
    """{"kode", "kata", "keterangan", "sisa_jam", "kurang_jam"} untuk satu deadline.

    Urutan prioritas: kurang > tertinggal > mepet > aman.
    """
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
    target = target_tertinggal(d)
    if target is not None:
        return {"kode": "tertinggal", "kata": "Tertinggal", "keterangan": f"{d.progres}% dari target {target}%",
                "sisa_jam": sisa / 60, "kurang_jam": 0, "target": target}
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
    """Perubahan sesi tidak diizinkan; pesannya ditampilkan ke pengguna.

    `kode` dipakai bot Telegram untuk memilih kalimat: "sudah_dicatat", "slot_tidak_kosong",
    atau "validasi".
    """

    def __init__(self, pesan, kode="validasi"):
        super().__init__(pesan)
        self.kode = kode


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


def catat_sesi(sesi, menit_durasi, persen=None, jam_nyata=None, cara_sisa="gabungan", sekarang=None):
    """Mencatat hasil sebuah sesi persiapan.

    menit_durasi : lama mengerjakan (5-720).
    persen       : progres keseluruhan deadline setelah sesi ini (0-100). None = dihitung
                   otomatis dari waktu. Tidak boleh lebih kecil dari progres sekarang.
    jam_nyata    : opsional, hanya dipakai saat persen = 100 (0,5-200).
    cara_sisa    : "gabungan" (bawaan) atau "estimasi".
    """
    if sesi.status == "selesai":
        raise SesiError("Sesi ini sudah dicatat. Batalkan dulu kalau mau mengubahnya.", "sudah_dicatat")
    if isinstance(menit_durasi, bool) or not isinstance(menit_durasi, int) or not 5 <= menit_durasi <= 12 * 60:
        raise SesiError("Lama pengerjaan harus antara 5 menit dan 12 jam.")
    if cara_sisa not in ("gabungan", "estimasi"):
        raise SesiError("Cara perkiraan sisa tidak dikenal.")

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
    d.cara_sisa = cara_sisa

    sesi_dihapus = 0
    deadline_selesai = persen_baru == 100
    if deadline_selesai:
        d.selesai = True
        d.prioritas = False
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
        raise SesiError("Hanya sesi yang belum selesai yang bisa ditandai tidak sempat.", "sudah_dicatat")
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


# ---------------------------------------------------------------------------
# Pratinjau dampak dan ringkasan perubahan
# ---------------------------------------------------------------------------

def _potret_rencana_aktif(user_id=DEFAULT_USER_ID, mulai=None, kecuali_sesi_id=None):
    """Daftar sesi 'rencana' dari `mulai` ke depan sebagai dict ringan."""
    mulai = mulai or waktu.hari_ini()
    baris = (
        SesiPersiapan.query.filter(
            SesiPersiapan.user_id == user_id,
            SesiPersiapan.status == "rencana",
            SesiPersiapan.tanggal >= mulai,
        )
        .order_by(SesiPersiapan.tanggal, SesiPersiapan.jam_mulai, SesiPersiapan.id)
        .all()
    )
    return [
        {
            "id": s.id,
            "deadline_id": s.deadline_id,
            "judul": s.deadline.judul,
            "tanggal": s.tanggal,
            "mulai": menit(s.jam_mulai),
            "selesai": menit(s.jam_selesai),
            "menit": s.menit,
            "dikunci": s.dikunci,
        }
        for s in baris
        if s.id != kecuali_sesi_id
    ]


def _label_slot(tgl, mulai_menit, selesai_menit=None):
    hari = layanan_jadwal.NAMA_HARI[tgl.weekday()][:3]
    jm = jam(mulai_menit).strftime("%H.%M")
    if selesai_menit is None:
        return f"{hari} {jm}"
    return f"{hari} {jm}–{jam(selesai_menit).strftime('%H.%M')}"


def hitung_dampak(sebelum_sesi, sesudah_sesi, hari_masalah, kurang_dict, deadlines, d_utama_id=None):
    """Membandingkan sesi rencana sebelum vs sesudah penyusunan.

    Mengembalikan {"perubahan", "kurang", "pakai_darurat", "pakai_libur"}.
    """
    per_dl_lama = {}
    for s in sebelum_sesi:
        per_dl_lama.setdefault(s["deadline_id"], []).append(s)
    per_dl_baru = {}
    for s in sesudah_sesi:
        per_dl_baru.setdefault(s["deadline_id"], []).append(s)

    dl_map = {d.id: d for d in deadlines}
    semua_id = sorted(
        set(per_dl_lama) | set(per_dl_baru),
        key=lambda i: (
            i != d_utama_id,
            dl_map[i].tanggal if i in dl_map else waktu.hari_ini(),
            i,
        ),
    )

    perubahan = []
    tetap_kandidat = []
    for did in semua_id:
        lama = per_dl_lama.get(did, [])
        baru = per_dl_baru.get(did, [])
        judul = (dl_map[did].judul if did in dl_map
                 else (lama[0]["judul"] if lama else baru[0]["judul"]))
        kunci_lama = [(s["tanggal"], s["mulai"], s["selesai"]) for s in lama]
        kunci_baru = [(s["tanggal"], s["mulai"], s["selesai"]) for s in baru]
        if kunci_lama == kunci_baru:
            if did != d_utama_id and did in dl_map:
                tetap_kandidat.append((dl_map[did].tanggal, dl_map[did].jam or time(23, 59), did, judul))
            continue

        total_lama = sum(s["selesai"] - s["mulai"] for s in lama)
        total_baru = sum(s["selesai"] - s["mulai"] for s in baru)
        diff = total_baru - total_lama
        set_lama = set(kunci_lama)
        sesi_baru_list = [s for s in baru if (s["tanggal"], s["mulai"], s["selesai"]) not in set_lama]
        if diff > 0:
            perubahan.append({
                "deadline_id": did,
                "judul": judul,
                "jenis": "tambah",
                "menit": diff,
                "sesi": [_label_slot(s["tanggal"], s["mulai"], s["selesai"]) for s in (sesi_baru_list or baru)],
            })
        elif diff < 0:
            perubahan.append({
                "deadline_id": did,
                "judul": judul,
                "jenis": "hapus" if not baru else "kurang",
                "menit": -diff,
                "sesi": [_label_slot(s["tanggal"], s["mulai"], s["selesai"]) for s in baru],
            })
        else:
            hilang_slot = [s for s in lama if (s["tanggal"], s["mulai"], s["selesai"]) not in set(kunci_baru)]
            baru_slot = sesi_baru_list
            if len(hilang_slot) == 1 and len(baru_slot) == 1:
                perubahan.append({
                    "deadline_id": did,
                    "judul": judul,
                    "jenis": "pindah",
                    "dari": _label_slot(hilang_slot[0]["tanggal"], hilang_slot[0]["mulai"]),
                    "ke": _label_slot(baru_slot[0]["tanggal"], baru_slot[0]["mulai"]),
                })
            else:
                perubahan.append({
                    "deadline_id": did,
                    "judul": judul,
                    "jenis": "pindah",
                    "dari": ", ".join(_label_slot(s["tanggal"], s["mulai"]) for s in hilang_slot) or "-",
                    "ke": ", ".join(_label_slot(s["tanggal"], s["mulai"]) for s in baru_slot) or "-",
                })

    if perubahan and tetap_kandidat:
        _, _, tid, tjudul = min(tetap_kandidat)
        perubahan.append({"deadline_id": tid, "judul": tjudul, "jenis": "tetap"})

    pakai_darurat = []
    pakai_libur = []
    if hari_masalah:
        baru_harian = {}
        for s in sesudah_sesi:
            if not s.get("tetap"):
                baru_harian[s["tanggal"]] = baru_harian.get(s["tanggal"], 0) + (s["selesai"] - s["mulai"])
        for tgl in sorted(hari_masalah):
            h = hari_masalah[tgl]
            total_hari = baru_harian.get(tgl, 0)
            kap_normal = h.get("kapasitas_normal", h["kapasitas"])
            if total_hari > kap_normal:
                pakai_darurat.append({
                    "tanggal": tgl.isoformat(),
                    "hari": layanan_jadwal.NAMA_HARI[tgl.weekday()],
                    "menit": int(total_hari - kap_normal),
                })
            if h["libur"] and total_hari > 0:
                pakai_libur.append({
                    "tanggal": tgl.isoformat(),
                    "hari": layanan_jadwal.NAMA_HARI[tgl.weekday()],
                    "menit": int(total_hari),
                })

    kurang = [
        {
            "deadline_id": did,
            "judul": dl_map[did].judul if did in dl_map else "",
            "kurang_jam": round(m_ / 60, 2),
        }
        for did, m_ in kurang_dict.items()
    ]
    return {
        "perubahan": perubahan,
        "kurang": kurang,
        "pakai_darurat": pakai_darurat,
        "pakai_libur": pakai_libur,
    }


def ringkasan_perubahan(perubahan, d_utama_id=None):
    """Satu kalimat ringkas untuk toast setelah rencana berubah."""
    bagian = []
    for p in perubahan:
        if p["jenis"] == "tetap":
            continue
        if p["jenis"] == "tambah":
            bagian.append(f"{p['judul']} +{estimasi.angka(p['menit'] / 60)} jam.")
        elif p["jenis"] == "kurang":
            bagian.append(f"{p['judul']} -{estimasi.angka(p['menit'] / 60)} jam.")
        elif p["jenis"] == "hapus" and p["deadline_id"] != d_utama_id:
            bagian.append(f"Sesi {p['judul']} dihapus.")
        elif p["jenis"] == "pindah":
            hari_tujuan = p["ke"].split()[0] if p.get("ke") else ""
            nama_hari = next((n for n in layanan_jadwal.NAMA_HARI if n.startswith(hari_tujuan)), p.get("ke", ""))
            bagian.append(f"{p['judul']} digeser ke {nama_hari}.")
    return " ".join(bagian[:3])


def simulasi_pratinjau(sesi, aksi_fn, user_id=DEFAULT_USER_ID, sekarang=None):
    """Mensimulasikan perubahan `aksi_fn()` + penyusunan ulang tanpa menyimpan ke database."""
    sekarang = sekarang or waktu.sekarang()
    mulai_tgl = sekarang.date()
    d = sesi.deadline
    sebelum_sesi = _potret_rencana_aktif(user_id, mulai_tgl, kecuali_sesi_id=sesi.id)
    sebelum_selisih = selisih_jadwal(d, mulai_tgl)

    aksi_fn()

    if d.selesai:
        sesudah_sesi = _potret_rencana_aktif(user_id, mulai_tgl)
        dampak = hitung_dampak(sebelum_sesi, sesudah_sesi, {}, {}, [d], d_utama_id=d.id)
        return dampak

    perlu_replan = (
        sesi.status == "terlewat"
        or (perlu_susun_ulang(d) and abs(selisih_jadwal(d, mulai_tgl) - sebelum_selisih) >= SELISIH_SUSUN_ULANG)
        or (target_tertinggal(d) is not None and selisih_jadwal(d, mulai_tgl) > 0)
    )
    if not perlu_replan:
        sesudah_sesi = _potret_rencana_aktif(user_id, mulai_tgl)
        dampak = hitung_dampak(sebelum_sesi, sesudah_sesi, {}, {}, [d], d_utama_id=d.id)
        return dampak

    m = bangun_masalah(user_id, mulai_tgl, HORIZON, sekarang)
    sesi_baru, kurang, _ = selesaikan("cpsat", m["tugas"], m["hari"])
    sesudah_sesi = [
        {
            "deadline_id": s["deadline_id"],
            "judul": next((x.judul for x in m["deadline"] if x.id == s["deadline_id"]), ""),
            "tanggal": s["tanggal"],
            "mulai": s["mulai"],
            "selesai": s["selesai"],
            "tetap": False,
        }
        for s in sesi_baru
    ]
    # Pertahankan sesi yang terkunci / sudah mulai di hari ini pada potret sesudah
    lepas_ids = {s.id for s in m["lepas"].values()} | {s.id for s in m["buang"]} | {s.id for s in m["terlewat"]}
    for s in sebelum_sesi:
        if s["id"] not in lepas_ids and s["id"] != sesi.id:
            sesudah_sesi.append({**s, "tetap": True})
    return hitung_dampak(sebelum_sesi, sesudah_sesi, m["hari"], kurang, m["deadline"], d_utama_id=d.id)


def pindahkan(s, tanggal, mulai, user_id=DEFAULT_USER_ID, hari_ini=None):
    """Memindahkan sesi (drag & drop atau menu "Pindahkan"), lalu menguncinya."""
    hari_ini = hari_ini or waktu.hari_ini()
    if s.status != "rencana":
        raise SesiError("Sesi yang sudah selesai tidak bisa dipindah.", "sudah_dicatat")
    if tanggal < hari_ini:
        raise SesiError("Tidak bisa dipindah ke hari yang sudah lewat.")
    awal = menit(mulai)
    akhir = awal + s.menit
    if akhir > 24 * 60 - 1:
        raise SesiError("Sesi jadi melewati tengah malam.", "slot_tidak_kosong")
    if not sebelum_batas(s.deadline, tanggal, akhir):
        batas = "sebelum hari H" if s.deadline.tempat in ("kelas", "kegiatan") else "paling lambat 1 jam sebelum tenggat"
        raise SesiError(f"Persiapan {s.deadline.judul} harus {batas}.")
    for j in _jadwal_aktif(user_id):
        if j.hari == tanggal.weekday() and awal < menit(j.jam_selesai) and menit(j.jam_mulai) < akhir:
            raise SesiError(f"Bentrok dengan kuliah {j.matkul}.", "slot_tidak_kosong")
    from services import kegiatan as layanan_kegiatan

    for x in layanan_kegiatan.kemunculan_kegiatan(user_id, tanggal, tanggal):
        if awal < menit(x["jam_selesai"]) and menit(x["jam_mulai"]) < akhir:
            raise SesiError(f"Bentrok dengan kegiatan {x['judul']}.", "slot_tidak_kosong")
    lain = SesiPersiapan.query.filter(SesiPersiapan.user_id == user_id, SesiPersiapan.tanggal == tanggal,
                                      SesiPersiapan.status != "terlewat", SesiPersiapan.id != s.id)
    for x in lain:
        # Sesi lain yang belum dikunci akan disusun ulang, jadi hanya yang tetap yang dianggap bentrok
        if (x.dikunci or x.status == "selesai") and awal < menit(x.jam_selesai) and menit(x.jam_mulai) < akhir:
            raise SesiError(f"Bentrok dengan sesi {x.deadline.judul}.", "slot_tidak_kosong")
    s.tanggal, s.jam_mulai, s.jam_selesai = tanggal, jam(awal), jam(akhir)
    s.dikunci = True



# ---------------------------------------------------------------------------
# Waktu kosong (perintah /luang di bot)
# ---------------------------------------------------------------------------

LUANG_MIN_MENIT = 30
LUANG_MINGGU_MIN_MENIT = 60
LUANG_MINGGU_MAKS_SLOT = 2


def celah_kosong(buka, tutup, sibuk, min_menit=LUANG_MIN_MENIT):
    """Fungsi murni: celah [mulai, selesai) dalam menit di dalam [buka, tutup] yang tidak
    tertutup `sibuk` dan panjangnya minimal `min_menit`."""
    hasil, kursor = [], buka
    for mulai, selesai in sorted(sibuk):
        if mulai > kursor:
            akhir = min(mulai, tutup)
            if akhir - kursor >= min_menit:
                hasil.append((kursor, akhir))
        kursor = max(kursor, selesai)
        if kursor >= tutup:
            break
    if tutup - kursor >= min_menit:
        hasil.append((kursor, tutup))
    return hasil


def slot_luang(tanggal, jumlah_hari=1, user_id=DEFAULT_USER_ID, sekarang=None):
    """Waktu kosong per hari di dalam jendela jam belajar, setelah kuliah, kegiatan, dan sesi
    persiapan (dengan jeda yang sama seperti penjadwal).

    Untuk lebih dari satu hari hanya celah >= 1 jam, maksimal 2 terpanjang per hari.
    """
    from services import kegiatan as layanan_kegiatan

    sekarang = sekarang or waktu.sekarang()
    profil = _profil(user_id)
    jadwal = _jadwal_aktif(user_id)
    akhir = tanggal + timedelta(days=jumlah_hari - 1)
    kemunculan = layanan_kegiatan.per_tanggal(layanan_kegiatan.kemunculan_kegiatan(user_id, tanggal, akhir))
    sesi = SesiPersiapan.query.filter(SesiPersiapan.user_id == user_id, SesiPersiapan.status != "terlewat",
                                      SesiPersiapan.tanggal >= tanggal, SesiPersiapan.tanggal <= akhir).all()
    min_menit = LUANG_MIN_MENIT if jumlah_hari == 1 else LUANG_MINGGU_MIN_MENIT
    hari = []
    for i in range(jumlah_hari):
        tgl = tanggal + timedelta(days=i)
        buka, tutup = menit(profil.jam_belajar_mulai), menit(profil.jam_belajar_selesai)
        if tgl == sekarang.date():
            buka = max(buka, naik_slot(menit(sekarang.time())))
        sibuk = [(menit(j.jam_mulai), menit(j.jam_selesai) + JEDA_SETELAH_KULIAH)
                 for j in jadwal if j.hari == tgl.weekday()]
        sibuk += [(menit(x["jam_mulai"]), menit(x["jam_selesai"]) + layanan_kegiatan.jeda_setelah(x["tingkat"]))
                  for x in kemunculan.get(tgl, [])]
        sibuk += [sibuk_sesi(menit(s.jam_mulai), menit(s.jam_selesai)) for s in sesi if s.tanggal == tgl]
        celah = celah_kosong(buka, tutup, sibuk, min_menit) if tgl >= sekarang.date() else []
        if jumlah_hari > 1:
            celah = sorted(sorted(celah, key=lambda c: c[0] - c[1])[:LUANG_MINGGU_MAKS_SLOT])
        hari.append({"tanggal": tgl.isoformat(),
                     "slot": [{"mulai": jam(m).strftime("%H.%M"), "selesai": jam(s).strftime("%H.%M"),
                               "menit": s - m} for m, s in celah]})
    return {"jendela": f"{profil.jam_belajar_mulai.strftime('%H.%M')}–{profil.jam_belajar_selesai.strftime('%H.%M')}",
            "hari": hari}



# ---------------------------------------------------------------------------
# Mencatat dari bot Telegram
# ---------------------------------------------------------------------------

def sesi_belum_dicatat(user_id=DEFAULT_USER_ID, sekarang=None):
    """Sesi berstatus rencana kemarin dan hari ini yang sudah mulai, urut waktu."""
    sekarang = sekarang or waktu.sekarang()
    hari_ini = sekarang.date()
    daftar = (SesiPersiapan.query.filter(
        SesiPersiapan.user_id == user_id, SesiPersiapan.status == "rencana",
        SesiPersiapan.tanggal >= hari_ini - timedelta(days=1), SesiPersiapan.tanggal <= hari_ini)
        .order_by(SesiPersiapan.tanggal, SesiPersiapan.jam_mulai).all())
    return [x for x in daftar if x.tanggal < hari_ini or x.jam_mulai <= sekarang.time()]


def sesi_dicatat_pada(tanggal, user_id=DEFAULT_USER_ID):
    """Sesi yang sudah dicatat untuk tanggal itu (ringkasan "Dicatat")."""
    return (SesiPersiapan.query.filter_by(user_id=user_id, status="selesai", tanggal=tanggal)
            .order_by(SesiPersiapan.jam_mulai).all())


def catat_semua_sesuai_rencana(tanggal, user_id=DEFAULT_USER_ID, sekarang=None):
    """Mencatat semua sesi yang belum dicatat pada `tanggal` dengan durasi rencana dan progres
    otomatis (fungsi catat_sesi yang sama dengan web), lalu satu kali susun ulang bila perlu.

    Mengembalikan {"dicatat": [{"judul", "menit", "progres"}], "dipindah", "pesan"}.
    """
    sekarang = sekarang or waktu.sekarang()
    daftar = [x for x in sesi_belum_dicatat(user_id, sekarang) if x.tanggal == tanggal]
    deadline = {x.deadline for x in daftar}
    sebelum = potret_selisih(deadline)
    dicatat = []
    for x in daftar:
        if x.deadline.selesai:
            continue
        hasil = catat_sesi(x, x.menit, sekarang=sekarang)
        dicatat.append({"judul": x.deadline.judul, "menit": x.menit, "progres": hasil["progres"]})
    db.session.commit()
    replan = susun_ulang_lengkap_jika_perlu(sebelum, user_id) if dicatat else None
    dipindah = replan["dipindah"] if replan else 0
    return {"dicatat": dicatat, "dipindah": dipindah, "pesan": pesan_dipindah(dipindah)}


def pindah_hari_otomatis(sesi, user_id=DEFAULT_USER_ID, sekarang=None):
    """Sesi hari ini tidak dipakai; waktunya ditaruh penjadwal di hari lain (bukan hari ini).

    Mengembalikan sesi pengganti pertama untuk deadline itu, atau None kalau tidak ada tempat.
    """
    sekarang = sekarang or waktu.sekarang()
    d = sesi.deadline
    lama = {(x.tanggal, x.jam_mulai) for x in d.sesi if x.status == "rencana" and x.id != sesi.id}
    tidak_sempat(sesi)
    db.session.commit()
    susun_rencana(user_id, sekarang=sekarang, hindari={d.id: {sesi.tanggal}})
    pengganti = sorted((x for x in d.sesi if x.status == "rencana" and x.tanggal != sesi.tanggal
                        and (x.tanggal, x.jam_mulai) not in lama), key=lambda x: (x.tanggal, x.jam_mulai))
    return pengganti[0] if pengganti else None
