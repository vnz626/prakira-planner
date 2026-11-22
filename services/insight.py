"""Insight dan rekomendasi.

- Rekomendasi harian berbasis aturan + jadwal besok
- Data dashboard (/api/data)
- Pemicu stres pribadi
- Sweet Spot personal (regresi kuadrat)
- SKSehat Wrapped mingguan (statistik + narasi LLM, disimpan di tabel wrapped)
"""

import json
import logging
from datetime import date, datetime, timedelta

import numpy as np
from sklearn.linear_model import LinearRegression

from models import DEFAULT_USER_ID, CatatanHarian, Wrapped, db
from services import jadwal as layanan_jadwal

log = logging.getLogger(__name__)

MAKS_SARAN = 3
TARGET_AIR = 8  # gelas
TARGET_OLAHRAGA = 30  # menit
DURASI_TIDUR_IDEAL = timedelta(hours=7, minutes=30)
PERSIAPAN_PAGI = timedelta(hours=1)  # bangun 1 jam sebelum kuliah pertama


def format_jam(t):
    return t.strftime("%H.%M")


def kuliah_pertama(tanggal, user_id=DEFAULT_USER_ID):
    """Jam mulai kuliah paling awal pada tanggal itu (semester aktif), atau None."""
    jadwal = layanan_jadwal.jadwal_semester(layanan_jadwal.semester_aktif(user_id), user_id)
    mulai = [j.jam_mulai for j in jadwal if j.hari == tanggal.weekday()]
    return min(mulai) if mulai else None


def saran_jadwal_besok(jam_kuliah_besok):
    """Saran jam tidur jika besok ada kuliah pagi (mulai sebelum 08.00)."""
    if jam_kuliah_besok is None or jam_kuliah_besok >= layanan_jadwal.BATAS_KULIAH_PAGI:
        return None
    bangun = datetime.combine(date.today(), jam_kuliah_besok) - PERSIAPAN_PAGI
    tidur = (bangun - DURASI_TIDUR_IDEAL).time()
    return f"Besok kuliah jam {format_jam(jam_kuliah_besok)}, usahakan tidur sebelum {format_jam(tidur)}."


def buat_rekomendasi(catatan_hari_ini, jam_kuliah_besok=None):
    """Maksimal 3 saran dari catatan hari ini (sesuai tabel aturan di rancangan) dan jadwal besok.

    `catatan_hari_ini` boleh None (belum ada catatan). Kolom yang kosong tidak dinilai.
    """
    saran = []
    besok = saran_jadwal_besok(jam_kuliah_besok)

    if catatan_hari_ini is None:
        saran.append("Belum ada catatan hari ini. Ceritain harimu dulu ya, biar saranku lebih pas.")
        if besok:
            saran.append(besok)
        return saran[:MAKS_SARAN]

    c = catatan_hari_ini
    # Urutan prioritas: stres tinggi, tidur, jadwal besok, air, olahraga
    if c.stres is not None and c.stres >= 7:
        saran.append("Stresmu tinggi. Ambil jeda, tarik napas, atau cerita ke teman.")
    if c.tidur is not None and c.tidur < 7:
        saran.append("Usahakan tidur 7-9 jam malam ini.")
    elif c.tidur is not None and c.tidur > 9:
        saran.append("Tidurmu sudah lebih dari cukup, coba bangun lebih pagi.")
    if besok:
        saran.append(besok)
    air = c.air or 0
    if air < TARGET_AIR:
        saran.append(f"Kurang {TARGET_AIR - air} gelas lagi untuk target hari ini.")
    if (c.olahraga or 0) < TARGET_OLAHRAGA:
        saran.append("Coba jalan kaki 15-30 menit hari ini.")

    if not saran:
        saran.append("Kerja bagus! Pertahankan kebiasaan hari ini.")
    return saran[:MAKS_SARAN]


def rekomendasi_hari_ini(catatan_hari_ini, tanggal=None, user_id=DEFAULT_USER_ID):
    """buat_rekomendasi() lengkap dengan jadwal kuliah besok."""
    tanggal = tanggal or date.today()
    return buat_rekomendasi(catatan_hari_ini, kuliah_pertama(tanggal + timedelta(days=1), user_id))


# ---------------------------------------------------------------------------
# Data dashboard (/api/data)
# ---------------------------------------------------------------------------

NAMA_HARI = layanan_jadwal.NAMA_HARI


def status_kebiasaan(kolom, nilai):
    """Warna status kartu hari ini: hijau (baik), kuning (cukup), merah (perlu perhatian)."""
    if nilai is None:
        return None
    if kolom == "tidur":
        return "hijau" if 7 <= nilai <= 9 else "kuning" if 6 <= nilai <= 10 else "merah"
    if kolom == "air":
        return "hijau" if nilai >= TARGET_AIR else "kuning" if nilai >= 5 else "merah"
    if kolom == "olahraga":
        return "hijau" if nilai >= TARGET_OLAHRAGA else "kuning" if nilai >= 15 else "merah"
    if kolom == "stres":
        return "hijau" if nilai <= 3 else "kuning" if nilai <= 6 else "merah"
    return None


KATA_STATUS = {
    "tidur": {"hijau": "pas", "kuning": "hampir pas", "merah": "perlu dibenahi"},
    "air": {"hijau": "target tercapai", "kuning": "sedikit lagi", "merah": "masih kurang"},
    "olahraga": {"hijau": "cukup aktif", "kuning": "sedikit lagi", "merah": "masih kurang"},
    "stres": {"hijau": "tenang", "kuning": "sedang", "merah": "tinggi"},
}


def kata_status(kolom, status):
    """Kata pendamping warna status, supaya status tidak hanya ditunjukkan lewat warna."""
    return KATA_STATUS[kolom].get(status, "belum dicatat") if status else "belum dicatat"


def data_dashboard(jumlah_hari=7, user_id=DEFAULT_USER_ID):
    """Kartu hari ini, tren harian, dan rata-rata stres per hari dalam seminggu."""
    hari_ini = date.today()
    mulai = hari_ini - timedelta(days=jumlah_hari - 1)
    catatan = {
        c.tanggal: c
        for c in CatatanHarian.query.filter(
            CatatanHarian.user_id == user_id, CatatanHarian.tanggal >= mulai, CatatanHarian.tanggal <= hari_ini
        )
    }

    # Tren: satu titik per tanggal; hari tanpa catatan bernilai null supaya garis grafik terputus
    tanggal = [mulai + timedelta(days=i) for i in range(jumlah_hari)]
    tren = {"tanggal": [t.isoformat() for t in tanggal]}
    for kolom in ("tidur", "air", "olahraga", "stres"):
        tren[kolom] = [getattr(catatan[t], kolom) if t in catatan else None for t in tanggal]

    c = catatan.get(hari_ini)
    kartu = {}
    for kolom in ("tidur", "air", "olahraga", "stres"):
        nilai = getattr(c, kolom) if c else None
        # Air & olahraga bernilai 0 di catatan baru; tanpa catatan dianggap belum dicatat
        status = status_kebiasaan(kolom, nilai)
        kartu[kolom] = {"nilai": nilai, "status": status, "kata": kata_status(kolom, status)}
    kartu["air"]["target"] = TARGET_AIR

    # Rata-rata stres per hari dalam seminggu dihitung dari SEMUA catatan (bukan hanya rentang ini)
    per_hari = {i: [] for i in range(7)}
    for row in CatatanHarian.query.filter(CatatanHarian.user_id == user_id, CatatanHarian.stres.isnot(None)):
        per_hari[row.tanggal.weekday()].append(row.stres)
    rata_per_hari = [
        {"hari": NAMA_HARI[i], "rata_stres": round(sum(v) / len(v), 1) if v else None, "jumlah": len(v)}
        for i, v in per_hari.items()
    ]
    terisi = [r for r in rata_per_hari if r["rata_stres"] is not None]
    terberat = max(terisi, key=lambda r: r["rata_stres"])["hari"] if terisi else None

    return {
        "range": jumlah_hari,
        "hari_ini": {"tanggal": hari_ini.isoformat(), "ada_catatan": c is not None, **kartu},
        "tren": tren,
        "stres_per_hari": rata_per_hari,
        "hari_terberat": terberat,
        "rekomendasi": rekomendasi_hari_ini(c, hari_ini, user_id),
    }


# ---------------------------------------------------------------------------
# Pemicu stres pribadi
# ---------------------------------------------------------------------------

KATEGORI_PEMICU = ["tugas", "ujian", "dosen", "organisasi", "keuangan", "keluarga", "hubungan", "kesehatan", "lainnya"]
NAMA_BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus",
              "September", "Oktober", "November", "Desember"]
MIN_KEMUNCULAN = 2  # pemicu harus muncul minimal 2 hari supaya rata-ratanya layak dibandingkan


def _angka(x):
    x = round(float(x), 1)
    return str(int(x)) if x.is_integer() else str(x).replace(".", ",")


def _daftar_pemicu(teks):
    return [p for p in (teks or "").split(",") if p in KATEGORI_PEMICU]


def statistik_pemicu(tahun=None, bulan=None, user_id=DEFAULT_USER_ID):
    """Porsi tiap pemicu dalam satu bulan dan rata-rata stres saat pemicu itu muncul."""
    hari_ini = date.today()
    tahun, bulan = tahun or hari_ini.year, bulan or hari_ini.month
    awal = date(tahun, bulan, 1)
    akhir = date(tahun + (bulan == 12), bulan % 12 + 1, 1)
    catatan = CatatanHarian.query.filter(
        CatatanHarian.user_id == user_id, CatatanHarian.tanggal >= awal, CatatanHarian.tanggal < akhir
    ).all()
    nama_periode = f"{NAMA_BULAN[bulan - 1]} {tahun}"

    hitung = {p: 0 for p in KATEGORI_PEMICU}
    for c in catatan:
        for p in _daftar_pemicu(c.pemicu):
            hitung[p] += 1
    total = sum(hitung.values())
    if total == 0:
        return {"ada": False, "periode": nama_periode, "pesan": "Belum ada pemicu stres yang tercatat bulan ini."}

    dengan_stres = [c for c in catatan if c.stres is not None]
    daftar = []
    for p in KATEGORI_PEMICU:
        if hitung[p] == 0:
            continue
        ada = [c.stres for c in dengan_stres if p in _daftar_pemicu(c.pemicu)]
        tanpa = [c.stres for c in dengan_stres if p not in _daftar_pemicu(c.pemicu)]
        rata_ada = round(sum(ada) / len(ada), 1) if ada else None
        rata_tanpa = round(sum(tanpa) / len(tanpa), 1) if tanpa else None
        daftar.append({
            "pemicu": p,
            "jumlah": hitung[p],
            "porsi": round(hitung[p] / total * 100, 1),
            "rata_stres": rata_ada,
            "rata_stres_tanpa": rata_tanpa,
            "selisih": round(rata_ada - rata_tanpa, 1) if rata_ada is not None and rata_tanpa is not None else None,
        })
    daftar.sort(key=lambda d: (-d["jumlah"], d["pemicu"]))

    terbesar = daftar[0]
    kalimat = [f"Bulan ini pemicu terbesarmu {terbesar['pemicu']} ({_angka(terbesar['porsi'])}%)."]
    layak = [d for d in daftar if d["selisih"] is not None and d["jumlah"] >= MIN_KEMUNCULAN and d["selisih"] > 0]
    if layak:
        berat = max(layak, key=lambda d: d["selisih"])
        kalimat.append(f"Di hari dengan pemicu {berat['pemicu']}, stresmu rata-rata "
                       f"{_angka(berat['selisih'])} poin lebih tinggi.")
    return {"ada": True, "periode": nama_periode, "total": total, "jumlah_hari": len(catatan),
            "pemicu": daftar, "insight": " ".join(kalimat)}


# ---------------------------------------------------------------------------
# Sweet Spot personal
# ---------------------------------------------------------------------------

MIN_HARI_SWEET_SPOT = 21


def _kurva_kuadrat(x, y, kolom):
    """Regresi y = b0 + b1*x + b2*x^2 ; titik terendah = -b1 / (2*b2) jika kurva melengkung ke atas."""
    model = LinearRegression().fit(np.c_[x, x ** 2], y)
    b1, b2 = (float(b) for b in model.coef_)
    hasil = {"b0": round(float(model.intercept_), 4), "b1": round(b1, 4), "b2": round(b2, 6),
             "rentang_data": [float(x.min()), float(x.max())]}

    grid = np.linspace(x.min(), x.max(), 40)
    prediksi = model.predict(np.c_[grid, grid ** 2])
    hasil["kurva"] = [{"x": round(float(a), 2), "y": round(float(b), 2)} for a, b in zip(grid, prediksi)]

    if b2 <= 0:
        hasil.update(ada=False, alasan="kurva tidak melengkung")
        return hasil
    optimum = -b1 / (2 * b2)
    if not x.min() <= optimum <= x.max():
        hasil.update(ada=False, alasan="titik terendah di luar data yang tercatat")
        return hasil

    # Zona terbaik: rentang x yang prediksi stresnya paling jauh 0,3 poin di atas titik terendah
    stres_min = float(model.predict([[optimum, optimum ** 2]])[0])
    zona = grid[prediksi <= stres_min + 0.3]
    bulat = 0.5 if kolom == "tidur" else 5
    hasil.update(
        ada=True,
        optimum=round(optimum, 2),
        optimum_bulat=round(round(optimum / bulat) * bulat, 1),
        stres_terendah=round(stres_min, 1),
        zona=[round(float(zona.min()), 1), round(float(zona.max()), 1)] if len(zona) else None,
    )
    return hasil


def sweet_spot(user_id=DEFAULT_USER_ID):
    """Jumlah tidur dan olahraga dengan prediksi stres terendah untuk user ini."""
    baris = CatatanHarian.query.filter(
        CatatanHarian.user_id == user_id, CatatanHarian.tidur.isnot(None), CatatanHarian.stres.isnot(None)
    ).all()
    if len(baris) < MIN_HARI_SWEET_SPOT:
        return {"cukup": False, "jumlah_data": len(baris), "minimal": MIN_HARI_SWEET_SPOT,
                "pesan": f"Data belum cukup: Sweet Spot butuh minimal {MIN_HARI_SWEET_SPOT} hari catatan."}

    stres = np.array([c.stres for c in baris], dtype=float)
    hasil = {"cukup": True, "jumlah_data": len(baris)}
    for kolom in ("tidur", "olahraga"):
        x = np.array([getattr(c, kolom) or 0 for c in baris], dtype=float)
        hasil[kolom] = _kurva_kuadrat(x, stres, kolom)
        hasil[kolom]["titik"] = [{"x": float(a), "y": int(b)} for a, b in zip(x, stres)]

    t, o = hasil["tidur"], hasil["olahraga"]
    if t["ada"] and o["ada"]:
        hasil["insight"] = (f"Stresmu paling rendah saat tidur {_angka(t['optimum_bulat'])} jam "
                            f"dan olahraga sekitar {_angka(o['optimum_bulat'])} menit.")
    elif t["ada"]:
        hasil["insight"] = (f"Stresmu paling rendah saat tidur {_angka(t['optimum_bulat'])} jam. "
                            f"Untuk olahraga, pola belum terlihat, lanjutkan mencatat.")
    elif o["ada"]:
        hasil["insight"] = (f"Stresmu paling rendah saat olahraga sekitar {_angka(o['optimum_bulat'])} menit. "
                            f"Untuk tidur, pola belum terlihat, lanjutkan mencatat.")
    else:
        hasil["insight"] = "Pola belum terlihat, lanjutkan mencatat."
    return hasil


# ---------------------------------------------------------------------------
# SKSehat Wrapped mingguan
# ---------------------------------------------------------------------------

def senin_dari(tanggal):
    return tanggal - timedelta(days=tanggal.weekday())


def _rata(baris, kolom):
    nilai = [getattr(c, kolom) for c in baris if getattr(c, kolom) is not None]
    return round(sum(nilai) / len(nilai), 1) if nilai else None


def statistik_mingguan(minggu_mulai, user_id=DEFAULT_USER_ID):
    """Statistik Senin-Minggu untuk Wrapped. None jika minggu itu tidak ada catatan."""
    from services import clustering

    akhir = minggu_mulai + timedelta(days=6)
    catatan = CatatanHarian.query.filter(
        CatatanHarian.user_id == user_id, CatatanHarian.tanggal >= minggu_mulai, CatatanHarian.tanggal <= akhir
    ).order_by(CatatanHarian.tanggal).all()
    if not catatan:
        return None

    dengan_stres = [c for c in catatan if c.stres is not None]
    tenang = min(dengan_stres, key=lambda c: (c.stres, c.tanggal)) if dengan_stres else None
    berat = max(dengan_stres, key=lambda c: (c.stres, -c.tanggal.toordinal())) if dengan_stres else None

    hitung = {}
    for c in catatan:
        for p in _daftar_pemicu(c.pemicu):
            hitung[p] = hitung.get(p, 0) + 1
    pemicu_terbesar = max(sorted(hitung), key=hitung.get) if hitung else None

    lalu = CatatanHarian.query.filter(
        CatatanHarian.user_id == user_id,
        CatatanHarian.tanggal >= minggu_mulai - timedelta(days=7),
        CatatanHarian.tanggal < minggu_mulai,
    ).all()
    rata_stres, rata_stres_lalu = _rata(catatan, "stres"), _rata(lalu, "stres")

    # Pola hari (cluster) yang paling sering muncul di minggu ini
    cluster = clustering.analisis_cluster(user_id, dengan_evaluasi=False)
    label_minggu = {}
    if cluster.get("cukup"):
        for t in cluster["titik"]:
            if minggu_mulai.isoformat() <= t["tanggal"] <= akhir.isoformat():
                label_minggu[t["label"]] = label_minggu.get(t["label"], 0) + 1

    def info_hari(c):
        return {"hari": NAMA_HARI[c.tanggal.weekday()], "tanggal": c.tanggal.isoformat(), "stres": c.stres}

    return {
        "minggu_mulai": minggu_mulai.isoformat(),
        "minggu_akhir": akhir.isoformat(),
        "hari_tercatat": len(catatan),
        "total_tidur_jam": round(sum(c.tidur for c in catatan if c.tidur is not None), 1),
        "rata_tidur_jam": _rata(catatan, "tidur"),
        "rata_air_gelas": _rata(catatan, "air"),
        "total_olahraga_menit": int(sum(c.olahraga or 0 for c in catatan)),
        "rata_stres": rata_stres,
        "rata_stres_minggu_lalu": rata_stres_lalu,
        "perubahan_stres": (round(rata_stres - rata_stres_lalu, 1)
                            if rata_stres is not None and rata_stres_lalu is not None else None),
        "hari_paling_tenang": info_hari(tenang) if tenang else None,
        "hari_paling_berat": info_hari(berat) if berat else None,
        "pemicu_terbesar": pemicu_terbesar,
        "pola_terbanyak": max(sorted(label_minggu), key=label_minggu.get) if label_minggu else None,
    }


def narasi_cadangan(s):
    """Narasi template jika LLM tidak tersedia."""
    kalimat = [f"Minggu ini kamu tidur total {_angka(s['total_tidur_jam'])} jam dan mencatat "
               f"{s['hari_tercatat']} hari 😴."]
    if s["hari_paling_tenang"] and s["hari_paling_berat"]:
        kalimat.append(f"Hari paling tenangmu {s['hari_paling_tenang']['hari']} ☀️, "
                       f"dan hari terberatmu {s['hari_paling_berat']['hari']}.")
    if s["pemicu_terbesar"]:
        kalimat.append(f"Pemicu terbesarmu minggu ini {s['pemicu_terbesar']}.")
    if s["perubahan_stres"] is not None:
        if s["perubahan_stres"] < 0:
            kalimat.append(f"Kabar baik: stresmu turun {_angka(-s['perubahan_stres'])} dari minggu lalu!")
        elif s["perubahan_stres"] > 0:
            kalimat.append(f"Stresmu naik {_angka(s['perubahan_stres'])} dari minggu lalu, pelan-pelan aja ya.")
        else:
            kalimat.append("Stresmu stabil dibanding minggu lalu, pertahankan!")
    return " ".join(kalimat)


def fakta_wrapped(s):
    """Statistik diubah jadi kalimat fakta yang mudah dibaca LLM (angka sudah diformat)."""
    fakta = [
        f"Mencatat {s['hari_tercatat']} dari 7 hari",
        f"Total tidur {_angka(s['total_tidur_jam'])} jam (rata-rata {_angka(s['rata_tidur_jam'])} jam per malam)"
        if s["rata_tidur_jam"] is not None else None,
        f"Total olahraga {s['total_olahraga_menit']} menit",
        f"Rata-rata minum {_angka(s['rata_air_gelas'])} gelas air per hari" if s["rata_air_gelas"] is not None else None,
        f"Hari paling tenang: {s['hari_paling_tenang']['hari']} (stres {s['hari_paling_tenang']['stres']})"
        if s["hari_paling_tenang"] else None,
        f"Hari paling berat: {s['hari_paling_berat']['hari']} (stres {s['hari_paling_berat']['stres']})"
        if s["hari_paling_berat"] else None,
        f"Pemicu stres yang paling sering muncul: {s['pemicu_terbesar']}" if s["pemicu_terbesar"] else None,
        f"Pola hari yang paling sering: {s['pola_terbanyak']}" if s["pola_terbanyak"] else None,
    ]
    if s["perubahan_stres"] is not None:
        arah = "naik" if s["perubahan_stres"] > 0 else "turun" if s["perubahan_stres"] < 0 else "sama"
        selisih = f" {_angka(abs(s['perubahan_stres']))} poin" if s["perubahan_stres"] else ""
        fakta.append(f"Rata-rata stres {_angka(s['rata_stres'])}, {arah}{selisih} dibanding minggu lalu")
    elif s["rata_stres"] is not None:
        fakta.append(f"Rata-rata stres {_angka(s['rata_stres'])}")
    return [f for f in fakta if f]


def susun_narasi(statistik):
    """Narasi 3-4 kalimat dari LLM; cadangan template jika LLM gagal."""
    from services import llm

    try:
        teks, _ = llm.chat(
            [{"role": "system", "content": llm.PROMPT_WRAPPED},
             {"role": "user", "content": "Fakta minggu ini:\n- " + "\n- ".join(fakta_wrapped(statistik))}],
            temperature=0.7, max_tokens=500, timeout=20, reasoning_effort="low",
        )
        return " ".join(teks.split())
    except llm.LLMError as e:
        log.warning("Narasi Wrapped memakai template: %s", e)
        return narasi_cadangan(statistik)


def buat_wrapped(minggu_mulai, user_id=DEFAULT_USER_ID, paksa=False):
    """Membuat (atau mengambil) Wrapped untuk minggu yang dimulai Senin `minggu_mulai`.

    Wrapped yang sudah tersimpan tidak dihitung ulang (kecuali paksa=True),
    supaya rekap minggu lalu tidak berubah. None jika minggu itu tidak ada catatan.
    """
    minggu_mulai = senin_dari(minggu_mulai)
    ada = Wrapped.query.filter_by(user_id=user_id, minggu_mulai=minggu_mulai).first()
    if ada and not paksa:
        return ada
    statistik = statistik_mingguan(minggu_mulai, user_id)
    if statistik is None:
        return None
    narasi = susun_narasi(statistik)
    if ada:
        ada.statistik, ada.narasi = json.dumps(statistik, ensure_ascii=False), narasi
    else:
        ada = Wrapped(user_id=user_id, minggu_mulai=minggu_mulai,
                      statistik=json.dumps(statistik, ensure_ascii=False), narasi=narasi)
        db.session.add(ada)
    db.session.commit()
    return ada


def wrapped_minggu_lalu(user_id=DEFAULT_USER_ID):
    """Wrapped untuk minggu lengkap terakhir (Senin-Minggu sebelum minggu ini)."""
    return buat_wrapped(senin_dari(date.today()) - timedelta(days=7), user_id)


def wrapped_ke_dict(w):
    return {"minggu_mulai": w.minggu_mulai.isoformat(), "statistik": json.loads(w.statistik or "{}"),
            "narasi": w.narasi}
