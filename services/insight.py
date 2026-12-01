"""Insight dan rekomendasi.

- Rekomendasi harian berbasis aturan + jadwal besok
- Data dashboard (/api/data)
- Pemicu stres pribadi
- Sweet Spot tidur personal (regresi kuadrat)
"""

import logging
from datetime import date, datetime, timedelta

import numpy as np
from sklearn.linear_model import LinearRegression

from models import DEFAULT_USER_ID, CatatanHarian, SesiPersiapan
from services import estimasi
from services import jadwal as layanan_jadwal
from services.sentimen import label_sentimen
from services import waktu
from services.llm import KATEGORI_PEMICU

log = logging.getLogger(__name__)

MAKS_SARAN = 3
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
    bangun = datetime.combine(waktu.hari_ini(), jam_kuliah_besok) - PERSIAPAN_PAGI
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
    # Urutan prioritas: stres tinggi, tidur, jadwal besok
    if c.stres is not None and c.stres >= 7:
        saran.append("Stresmu tinggi. Ambil jeda, tarik napas, atau cerita ke teman.")
    if c.tidur is not None and c.tidur < 7:
        saran.append("Usahakan tidur 7-9 jam malam ini.")
    elif c.tidur is not None and c.tidur > 9:
        saran.append("Tidurmu sudah lebih dari cukup, coba bangun lebih pagi.")
    if besok:
        saran.append(besok)

    if not saran:
        saran.append("Kerja bagus! Pertahankan kebiasaan hari ini.")
    return saran[:MAKS_SARAN]


def rekomendasi_hari_ini(catatan_hari_ini, tanggal=None, user_id=DEFAULT_USER_ID):
    """buat_rekomendasi() lengkap dengan jadwal kuliah besok."""
    tanggal = tanggal or waktu.hari_ini()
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
    if kolom == "stres":
        return "hijau" if nilai <= 3 else "kuning" if nilai <= 6 else "merah"
    return None


KATA_STATUS = {
    "tidur": {"hijau": "pas", "kuning": "hampir pas", "merah": "perlu dibenahi"},
    "stres": {"hijau": "tenang", "kuning": "sedang", "merah": "tinggi"},
}


def kata_status(kolom, status):
    """Kata pendamping warna status, supaya status tidak hanya ditunjukkan lewat warna."""
    return KATA_STATUS[kolom].get(status, "belum dicatat") if status else "belum dicatat"


def data_dashboard(jumlah_hari=7, user_id=DEFAULT_USER_ID):
    """Kartu hari ini, tren harian, dan rata-rata stres per hari dalam seminggu."""
    hari_ini = waktu.hari_ini()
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
    for kolom in ("tidur", "stres"):
        tren[kolom] = [getattr(catatan[t], kolom) if t in catatan else None for t in tanggal]

    c = catatan.get(hari_ini)
    kartu = {}
    for kolom in ("tidur", "stres"):
        nilai = getattr(c, kolom) if c else None
        status = status_kebiasaan(kolom, nilai)
        kartu[kolom] = {"nilai": nilai, "status": status, "kata": kata_status(kolom, status)}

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

# Catatan lama memakai kategori umum; dipetakan saat dibaca, data di database tidak diubah
PEMICU_LAMA = {"tugas": "deadline", "dosen": "lainnya", "keuangan": "lainnya", "keluarga": "lainnya",
               "hubungan": "lainnya", "kesehatan": "lainnya"}
NAMA_BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus",
              "September", "Oktober", "November", "Desember"]
MIN_KEMUNCULAN = 2  # pemicu harus muncul minimal 2 hari supaya rata-ratanya layak dibandingkan


def _angka(x):
    x = round(float(x), 1)
    return str(int(x)) if x.is_integer() else str(x).replace(".", ",")


def _daftar_pemicu(teks):
    daftar = (PEMICU_LAMA.get(p, p) for p in (teks or "").split(","))
    return list(dict.fromkeys(p for p in daftar if p in KATEGORI_PEMICU))


def statistik_pemicu(tahun=None, bulan=None, user_id=DEFAULT_USER_ID):
    """Porsi tiap pemicu dalam satu bulan dan rata-rata stres saat pemicu itu muncul."""
    hari_ini = waktu.hari_ini()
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
    """Jumlah jam tidur dengan prediksi stres terendah untuk user ini (khusus tidur)."""
    baris = CatatanHarian.query.filter(
        CatatanHarian.user_id == user_id, CatatanHarian.tidur.isnot(None), CatatanHarian.stres.isnot(None)
    ).all()
    if len(baris) < MIN_HARI_SWEET_SPOT:
        return {"cukup": False, "jumlah_data": len(baris), "minimal": MIN_HARI_SWEET_SPOT,
                "pesan": f"Data belum cukup: Sweet Spot butuh minimal {MIN_HARI_SWEET_SPOT} hari catatan."}

    stres = np.array([c.stres for c in baris], dtype=float)
    x = np.array([c.tidur for c in baris], dtype=float)
    tidur = _kurva_kuadrat(x, stres, "tidur")
    tidur["titik"] = [{"x": float(a), "y": int(b)} for a, b in zip(x, stres)]
    hasil = {"cukup": True, "jumlah_data": len(baris), "tidur": tidur}
    if tidur["ada"]:
        hasil["insight"] = f"Stresmu paling rendah saat tidur sekitar {_angka(tidur['optimum_bulat'])} jam."
    else:
        hasil["insight"] = "Pola tidurmu belum terlihat, lanjutkan check-in."
    return hasil


# ---------------------------------------------------------------------------
# Kebiasaan persiapan dan riwayat check-in
# ---------------------------------------------------------------------------

MAKS_WARNA_PEMICU = 5


def ringkas_pemicu(daftar, maks=MAKS_WARNA_PEMICU):
    """Untuk donut: maksimal `maks` potongan; sisanya digabung ke "lainnya".

    Rata-rata stres gabungan diboboti jumlah kemunculan (perkiraan, karena satu hari bisa punya
    beberapa pemicu).
    """
    if len(daftar) <= maks:
        return daftar
    utama = [d for d in daftar if d["pemicu"] != "lainnya"][: maks - 1]
    sisa = [d for d in daftar if d not in utama]
    berstres = [d for d in sisa if d["rata_stres"] is not None]
    bobot = sum(d["jumlah"] for d in berstres)
    gabung = {
        "pemicu": "lainnya",
        "jumlah": sum(d["jumlah"] for d in sisa),
        "porsi": round(sum(d["porsi"] for d in sisa), 1),
        "rata_stres": round(sum(d["rata_stres"] * d["jumlah"] for d in berstres) / bobot, 1) if bobot else None,
    }
    return utama + [gabung]


def kebiasaan_persiapan(user_id=DEFAULT_USER_ID):
    """Persentase sesi yang diselesaikan, rata-rata menit nyata, dan perkiraan vs waktu nyata."""
    sesi = SesiPersiapan.query.filter(SesiPersiapan.user_id == user_id,
                                      SesiPersiapan.status.in_(["selesai", "terlewat"])).all()
    selesai = sum(1 for s in sesi if s.status == "selesai")
    tercatat = [s for s in sesi if s.status == "selesai" and s.menit_realisasi is not None]
    lebih_singkat = sum(1 for s in tercatat if s.menit_realisasi < s.menit)
    rata_nyata = round(sum(s.menit_realisasi for s in tercatat) / len(tercatat)) if tercatat else None
    rata_rencana = round(sum(s.menit for s in tercatat) / len(tercatat)) if tercatat else None
    per_jenis = []
    for kunci, nama in estimasi.JENIS.items():
        # Hanya deadline selesai yang punya waktu tercatat
        data = [(m, e) for m, e in estimasi.riwayat_jenis(kunci, user_id) if m > 0]
        if data:
            realisasi = sum(m for m, _ in data) / 60
            perkiraan = sum(e for _, e in data)
            per_jenis.append({"nama": nama, "jumlah": len(data), "estimasi": perkiraan,
                              "realisasi": realisasi, "rasio": realisasi / perkiraan})
    return {
        "selesai": selesai,
        "terlewat": len(sesi) - selesai,
        "persen": round(selesai / len(sesi) * 100) if sesi else None,
        "lebih_singkat": lebih_singkat,
        "rata_nyata": rata_nyata,
        "rata_rencana": rata_rencana,
        "jenis": per_jenis,
    }


def riwayat_checkin(user_id=DEFAULT_USER_ID):
    """Catatan harian terbaru dulu, dengan hasil analisis ceritanya."""
    daftar = (CatatanHarian.query.filter_by(user_id=user_id)
              .order_by(CatatanHarian.tanggal.desc()).all())
    return [{
        "catatan": c,
        "suasana": label_sentimen(c.sentimen) if c.cerita and c.sentimen is not None else None,
        "pemicu": _daftar_pemicu(c.pemicu),
        "kelas_stres": "" if c.stres is None else
                       "stres-rendah" if c.stres <= 3 else "stres-sedang" if c.stres <= 6 else "stres-tinggi",
    } for c in daftar]




# ---------------------------------------------------------------------------
# Komposisi minggu (arahan Workload 4.6)
# ---------------------------------------------------------------------------

def _label_minggu(senin):
    akhir = senin + timedelta(days=6)
    bulan = lambda t: ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"][t.month - 1]
    if senin.month == akhir.month:
        return f"{senin.day}–{akhir.day} {bulan(akhir)}"
    return f"{senin.day} {bulan(senin)}–{akhir.day} {bulan(akhir)}"


def _selisih(sekarang, lalu, satuan):
    beda = round(sekarang - lalu, 1)
    if abs(beda) < 0.05:
        return "sama dengan minggu lalu"
    teks = str(abs(beda)).replace(".0", "").replace(".", ",")
    return f"{'+' if beda > 0 else '−'}{teks} {satuan} dari minggu lalu"


def ringkas_komposisi(daftar_minggu):
    """Fungsi murni: [{"per_kategori", "hari_penuh"}] urut lama -> baru, menjadi angka ringkas,
    selisih dengan minggu lalu, dan satu kalimat temuan."""
    from services.beban import NAMA_SEGMEN
    from services.kegiatan import KATEGORI_KEGIATAN

    for m in daftar_minggu:
        k = m["per_kategori"]
        m["total"] = round(sum(k.values()), 1)
        m["akademik"] = round(k.get("akademik", 0) + k.get("persiapan", 0), 1)
        m["non_akademik"] = round(sum(k.get(x, 0) for x in KATEGORI_KEGIATAN), 1)
    ini, lalu = daftar_minggu[-1], (daftar_minggu[-2] if len(daftar_minggu) > 1 else None)

    def porsi(m, kat):
        return round(m["per_kategori"].get(kat, 0) / m["total"] * 100) if m and m["total"] else 0

    calon = [k for k in KATEGORI_KEGIATAN if ini["per_kategori"].get(k)]
    dominan = max(calon, key=lambda k: ini["per_kategori"][k]) if calon else None
    if dominan:
        nama, p_ini, p_lalu = NAMA_SEGMEN[dominan], porsi(ini, dominan), porsi(lalu, dominan)
        if lalu is None or p_ini == p_lalu:
            arah = "sama seperti minggu lalu" if lalu else ""
        else:
            arah = f"{'naik' if p_ini > p_lalu else 'turun'} dari {p_lalu}%"
        temuan = f"{nama} memakai {p_ini}% waktumu minggu ini" + (f", {arah}." if arah else ".")
    elif ini["total"]:
        temuan = "Minggu ini isinya kuliah dan persiapan. Catat rapat atau kerja supaya gambaran bebanmu lengkap."
    else:
        temuan = "Belum ada jam terisi minggu ini."
    return {
        "minggu": daftar_minggu, "ini": ini, "dominan": dominan,
        "dominan_nama": NAMA_SEGMEN[dominan].lower() if dominan else None,
        "selisih": {
            "total": _selisih(ini["total"], lalu["total"], "jam") if lalu else "",
            "akademik": _selisih(ini["akademik"], lalu["akademik"], "jam") if lalu else "",
            "non_akademik": _selisih(ini["non_akademik"], lalu["non_akademik"], "jam") if lalu else "",
            "hari_penuh": _selisih(ini["hari_penuh"], lalu["hari_penuh"], "hari") if lalu else "",
        },
        "temuan": temuan,
    }


def komposisi_minggu(user_id=DEFAULT_USER_ID, jumlah=4):
    """Jam terisi per kategori untuk `jumlah` minggu terakhir (Senin-Minggu, minggu ini paling akhir)."""
    from services import beban

    hari_ini = waktu.hari_ini()
    senin_ini = hari_ini - timedelta(days=hari_ini.weekday())
    daftar = []
    for k in range(jumlah - 1, -1, -1):
        senin = senin_ini - timedelta(weeks=k)
        hari = beban.prakiraan_beban(senin, 7, user_id)["hari"]
        per_kat = {kat: 0.0 for kat in beban.URUTAN_SEGMEN[:-1]}
        for h in hari:
            for seg in h["segmen"]:
                if seg["kategori"] in per_kat:
                    per_kat[seg["kategori"]] += seg["jam"]
        daftar.append({"label": _label_minggu(senin), "per_kategori": {k: round(v, 1) for k, v in per_kat.items()},
                       "hari_penuh": sum(1 for h in hari if h["level"] == "penuh")})
    hasil = ringkas_komposisi(daftar)
    hasil["grafik"] = {
        "label": [m["label"] for m in daftar],
        "seri": [{"kategori": kat, "nama": beban.NAMA_SEGMEN[kat], "data": [m["per_kategori"][kat] for m in daftar]}
                 for kat in beban.URUTAN_SEGMEN[:-1] if any(m["per_kategori"][kat] for m in daftar)],
    }
    return hasil
