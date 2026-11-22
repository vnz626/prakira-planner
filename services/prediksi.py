"""Prediksi stres dengan regresi linear.

1. Regresi harian (dipakai dashboard, simulator what-if, dan chatbot):
       stres = b0 + b1*tidur + b2*air + b3*olahraga
   Dievaluasi dengan split 80:20 berdasarkan urutan waktu (R², MAE).

2. Prakiraan Cuaca Mental 7 hari (regresi linear personal):
       stres = b0 + b1*tidur_3hari + b2*olahraga_3hari + b3*jam_kuliah + b4*kuliah_pagi
               + b5*beban_deadline + b6*sentimen_3hari
   Tidur, olahraga, dan sentimen hari-hari ke depan diisi rata-rata 3 hari terakhir
   (asumsi kebiasaan tetap); jam kuliah dan deadline diambil dari jadwal dan daftar deadline.
"""

from datetime import date, timedelta

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, r2_score

from models import DEFAULT_USER_ID, CatatanHarian, Deadline
from services import jadwal as layanan_jadwal

FITUR_HARIAN = ["tidur", "air", "olahraga"]
MIN_HARI_REGRESI = 10  # regresi dan prakiraan hanya berjalan jika data cukup
PORSI_LATIH = 0.8  # split 80:20 berdasarkan urutan waktu


def angka(x):
    """Format angka gaya Indonesia: 0.7 -> '0,7', 7.0 -> '7'."""
    x = round(float(x), 1)
    return str(int(x)) if x.is_integer() else str(x).replace(".", ",")


def batasi_stres(nilai):
    """Hasil prediksi dibatasi ke skala stres 1-10."""
    return round(min(10.0, max(1.0, float(nilai))), 1)


def evaluasi_waktu(df, fitur, target="stres"):
    """Latih pada 80% data pertama (urut waktu), uji pada 20% sisanya. Mengembalikan R², MAE."""
    batas = int(round(len(df) * PORSI_LATIH))
    latih, uji = df.iloc[:batas], df.iloc[batas:]
    if len(uji) < 2:
        return {"r2": None, "mae": None, "jumlah_latih": len(latih), "jumlah_uji": len(uji)}
    model = LinearRegression().fit(latih[fitur], latih[target])
    prediksi = np.clip(model.predict(uji[fitur]), 1, 10)
    return {
        "r2": round(float(r2_score(uji[target], prediksi)), 3),
        "mae": round(float(mean_absolute_error(uji[target], prediksi)), 2),
        "jumlah_latih": len(latih),
        "jumlah_uji": len(uji),
        "tanggal_uji_mulai": uji["tanggal"].iloc[0].isoformat(),
    }


# ===========================================================================
# 1. Regresi harian
# ===========================================================================

def data_harian(user_id=DEFAULT_USER_ID):
    """DataFrame catatan yang bisa dipakai regresi (tidur dan stres terisi), urut tanggal."""
    baris = (
        CatatanHarian.query.filter(
            CatatanHarian.user_id == user_id,
            CatatanHarian.tidur.isnot(None),
            CatatanHarian.stres.isnot(None),
        )
        .order_by(CatatanHarian.tanggal)
        .all()
    )
    return pd.DataFrame(
        [{"tanggal": c.tanggal, "tidur": c.tidur, "air": c.air or 0,
          "olahraga": c.olahraga or 0, "stres": c.stres} for c in baris],
        columns=["tanggal", *FITUR_HARIAN, "stres"],
    )


def latih_model_harian(user_id=DEFAULT_USER_ID):
    """Melatih LinearRegression dari catatan user. None jika data kurang dari MIN_HARI_REGRESI."""
    df = data_harian(user_id)
    if len(df) < MIN_HARI_REGRESI:
        return None
    model = LinearRegression().fit(df[FITUR_HARIAN], df["stres"])
    return {"model": model, "jumlah_data": len(df), "data": df}


def prediksi_stres(tidur, air, olahraga, user_id=DEFAULT_USER_ID, hasil_latih=None):
    """Prediksi stres untuk kombinasi tidur (jam), air (gelas), olahraga (menit).

    Mengembalikan float 1-10, atau None jika data belum cukup.
    `hasil_latih` boleh diberikan supaya model tidak dilatih ulang.
    """
    hasil_latih = hasil_latih or latih_model_harian(user_id)
    if hasil_latih is None:
        return None
    x = pd.DataFrame([[tidur, air, olahraga]], columns=FITUR_HARIAN)
    return batasi_stres(hasil_latih["model"].predict(x)[0])


def rata_rata_kebiasaan(user_id=DEFAULT_USER_ID, hari=7):
    """Rata-rata tidur/air/olahraga dalam `hari` terakhir (dipakai sebagai nilai 'biasanya')."""
    df = data_harian(user_id)
    if df.empty:
        return None
    terbaru = df[df["tanggal"] >= date.today() - timedelta(days=hari - 1)]
    if terbaru.empty:
        terbaru = df.tail(hari)  # tidak ada data minggu ini: pakai catatan terakhir
    return {k: round(float(terbaru[k].mean()), 1) for k in FITUR_HARIAN}


# Satuan insight: efek koefisien dinyatakan per satuan yang mudah dibayangkan
SATUAN_INSIGHT = {
    "tidur": (1, "Tiap +1 jam tidur"),
    "air": (1, "Tiap +1 gelas air"),
    "olahraga": (30, "Tiap +30 menit olahraga"),
}


def kalimat_efek(pembuka, efek):
    if abs(efek) < 0.05:
        return f"{pembuka}, stres hampir tidak berubah."
    return f"{pembuka}, stres {'naik' if efek > 0 else 'turun'} {angka(abs(efek))} poin."


def analisis_regresi(user_id=DEFAULT_USER_ID):
    """Koefisien, insight, evaluasi R²/MAE, dan data stres aktual vs prediksi untuk dashboard."""
    hasil_latih = latih_model_harian(user_id)
    if hasil_latih is None:
        jumlah = len(data_harian(user_id))
        return {"cukup": False, "jumlah_data": jumlah, "minimal": MIN_HARI_REGRESI,
                "pesan": f"Data belum cukup: regresi butuh minimal {MIN_HARI_REGRESI} hari catatan."}

    model, df = hasil_latih["model"], hasil_latih["data"]
    koef = dict(zip(FITUR_HARIAN, (float(b) for b in model.coef_)))
    insight = [kalimat_efek(SATUAN_INSIGHT[k][1], koef[k] * SATUAN_INSIGHT[k][0]) for k in FITUR_HARIAN]
    evaluasi = evaluasi_waktu(df, FITUR_HARIAN)

    prediksi_semua = np.clip(model.predict(df[FITUR_HARIAN]), 1, 10)
    batas_uji = evaluasi.get("tanggal_uji_mulai")
    return {
        "cukup": True,
        "jumlah_data": len(df),
        "intercept": round(float(model.intercept_), 3),
        "koefisien": {k: round(v, 3) for k, v in koef.items()},
        "persamaan": (f"stres = {angka(model.intercept_)} "
                      + " ".join(f"{'+' if koef[k] >= 0 else '-'} {abs(koef[k]):.3f}·{k}" for k in FITUR_HARIAN)),
        "insight": insight,
        "evaluasi": evaluasi,
        "aktual_vs_prediksi": [
            {"tanggal": t.isoformat(), "aktual": int(a), "prediksi": round(float(p), 1),
             "data_uji": bool(batas_uji and t.isoformat() >= batas_uji)}
            for t, a, p in zip(df["tanggal"], df["stres"], prediksi_semua)
        ],
    }


# ===========================================================================
# 2. Prakiraan Cuaca Mental
# ===========================================================================

FITUR_PRAKIRAAN = ["tidur_3hari", "olahraga_3hari", "jam_kuliah", "kuliah_pagi", "beban_deadline", "sentimen_3hari"]
JENDELA_DEADLINE = 14  # hari; deadline lebih jauh dari ini belum dianggap membebani
AMBANG_ALASAN = 0.25  # kontribusi minimal (poin stres) supaya faktor disebut sebagai alasan

# (batas atas skor, ikon, nama, kunci) dari tabel rancangan
KATEGORI_CUACA = [
    (3, "☀️", "Tenang", "tenang"),
    (5, "⛅", "Berawan", "berawan"),
    (7, "🌧️", "Hujan", "hujan"),
    (10, "⛈️", "Badai", "badai"),
]


def kategori_cuaca(skor):
    bulat = int(round(skor))
    for batas, ikon, nama, kunci in KATEGORI_CUACA:
        if bulat <= batas:
            return {"ikon": ikon, "nama": nama, "kunci": kunci}
    return {"ikon": "⛈️", "nama": "Badai", "kunci": "badai"}


def beban_deadline(tanggal, daftar_deadline):
    """Jumlah bobot deadline dibagi jarak harinya (deadline dalam 14 hari ke depan).

    Deadline di hari yang sama dihitung berjarak 1 hari supaya tidak dibagi nol.
    `daftar_deadline`: list (judul, tanggal, bobot).
    """
    total = 0.0
    for _, tgl, bobot in daftar_deadline:
        jarak = (tgl - tanggal).days
        if 0 <= jarak <= JENDELA_DEADLINE:
            total += bobot / max(jarak, 1)
    return round(total, 3)


def deadline_terberat(tanggal, daftar_deadline):
    """Deadline yang paling membebani pada tanggal itu, sebagai teks 'H-1 UTS Basis Data'."""
    kandidat = []
    for judul, tgl, bobot in daftar_deadline:
        jarak = (tgl - tanggal).days
        if 0 <= jarak <= JENDELA_DEADLINE:
            kandidat.append((bobot / max(jarak, 1), jarak, judul))
    if not kandidat:
        return None
    _, jarak, judul = max(kandidat)
    return f"hari H {judul}" if jarak == 0 else f"H-{jarak} {judul}"


def _semua_deadline(user_id, hanya_aktif):
    query = Deadline.query.filter_by(user_id=user_id)
    if hanya_aktif:
        query = query.filter_by(selesai=False)
    return [(d.judul, d.tanggal, d.bobot) for d in query]


def data_prakiraan(user_id=DEFAULT_USER_ID):
    """Fitur prakiraan untuk setiap hari yang punya nilai stres (data latih)."""
    catatan = (
        CatatanHarian.query.filter_by(user_id=user_id).order_by(CatatanHarian.tanggal).all()
    )
    if not catatan:
        return pd.DataFrame(columns=["tanggal", *FITUR_PRAKIRAAN, "stres"])

    df = pd.DataFrame([{"tanggal": c.tanggal, "tidur": c.tidur, "olahraga": c.olahraga or 0,
                        "sentimen": c.sentimen, "stres": c.stres} for c in catatan])
    seri = df.set_index(pd.to_datetime(df["tanggal"]))

    def rata_3_hari_sebelumnya(kolom):
        # Rata-rata 3 hari kalender SEBELUM hari itu (hari kosong dilewati)
        geser = seri[kolom].astype(float).shift(freq="1D")
        return geser.rolling("3D", min_periods=1).mean().reindex(seri.index).to_numpy()

    # Data latih: tidur = tidur semalam (sudah diketahui pagi itu). Olahraga dan sentimen diambil
    # dari 3 hari sebelumnya, karena sentimen hari itu berasal dari cerita yang sama dengan nilai
    # stresnya (bocor) dan rata-rata yang memuat akhir pekan mengaburkan efek tidur.
    # Saat memprakirakan hari ke depan, ketiganya diisi rata-rata 3 hari terakhir (lihat kebiasaan_3_hari).
    tidur_3_hari = seri["tidur"].astype(float).rolling("3D", min_periods=1).mean().to_numpy()
    df["tidur_3hari"] = df["tidur"].astype(float).fillna(pd.Series(tidur_3_hari)).fillna(df["tidur"].mean())
    df["olahraga_3hari"] = pd.Series(rata_3_hari_sebelumnya("olahraga")).fillna(df["olahraga"].mean())
    df["sentimen_3hari"] = pd.Series(rata_3_hari_sebelumnya("sentimen")).fillna(0.0)  # tanpa cerita = netral

    # Beban akademik per tanggal (deadline yang sudah selesai tetap dihitung: dulu ia pernah membebani)
    jadwal = layanan_jadwal.jadwal_semester(layanan_jadwal.semester_aktif(user_id), user_id)
    deadline = _semua_deadline(user_id, hanya_aktif=False)
    beban = [layanan_jadwal.hitung_beban_kuliah(t, user_id, jadwal) for t in df["tanggal"]]
    df["jam_kuliah"] = [b["jam_kuliah"] for b in beban]
    df["kuliah_pagi"] = [b["kuliah_pagi"] for b in beban]
    df["beban_deadline"] = [beban_deadline(t, deadline) for t in df["tanggal"]]
    return df[df["stres"].notna()][["tanggal", *FITUR_PRAKIRAAN, "stres"]].reset_index(drop=True)


def latih_prakiraan(user_id=DEFAULT_USER_ID):
    df = data_prakiraan(user_id)
    if len(df) < MIN_HARI_REGRESI:
        return None
    model = LinearRegression().fit(df[FITUR_PRAKIRAAN], df["stres"])
    return {"model": model, "data": df, "rata_fitur": df[FITUR_PRAKIRAAN].mean()}


def kebiasaan_3_hari(user_id=DEFAULT_USER_ID):
    """Rata-rata tidur, olahraga, dan sentimen dari 3 catatan terakhir yang terisi."""
    catatan = CatatanHarian.query.filter_by(user_id=user_id).order_by(CatatanHarian.tanggal.desc()).limit(14).all()

    def rata(kolom, default):
        nilai = [getattr(c, kolom) for c in catatan if getattr(c, kolom) is not None][:3]
        return round(sum(nilai) / len(nilai), 2) if nilai else default

    return {"tidur_3hari": rata("tidur", 7.0), "olahraga_3hari": rata("olahraga", 0),
            "sentimen_3hari": rata("sentimen", 0.0)}


def _teks_faktor(faktor, nilai, tanggal, deadline_aktif, jam_pertama):
    """Teks alasan singkat untuk satu faktor yang menaikkan stres."""
    if faktor == "jam_kuliah":
        return f"kuliah {angka(nilai)} jam"
    if faktor == "kuliah_pagi":
        return f"kuliah pagi jam {jam_pertama.strftime('%H.%M')}" if jam_pertama else "kuliah pagi"
    if faktor == "beban_deadline":
        return deadline_terberat(tanggal, deadline_aktif) or "deadline mendekat"
    if faktor == "tidur_3hari":
        return f"tidur rata-rata cuma {angka(nilai)} jam"
    if faktor == "olahraga_3hari":
        return "jarang olahraga"
    if faktor == "sentimen_3hari":
        return "suasana hati lagi kurang baik"
    return faktor


# Satuan untuk insight koefisien prakiraan
SATUAN_PRAKIRAAN = {
    "kuliah_pagi": (1, "kuliah pagi"),
    "jam_kuliah": (1, "tiap +1 jam kuliah"),
    "beban_deadline": (3, "deadline berat H-1"),
    "tidur_3hari": (1, "tiap +1 jam tidur"),
    "olahraga_3hari": (30, "tiap +30 menit olahraga"),
    "sentimen_3hari": (0.5, "suasana hati yang lebih positif"),
}


def insight_prakiraan(koef):
    """Kalimat insight personal, misalnya 'Untukmu, kuliah pagi menaikkan stres 1,3 poin ...'."""
    efek = {f: koef[f] * SATUAN_PRAKIRAAN[f][0] for f in FITUR_PRAKIRAAN}
    kalimat, sudah = [], set()

    # Kalimat pembuka: bandingkan dua faktor akademik yang paling menaikkan stres
    akademik = sorted([f for f in ("kuliah_pagi", "jam_kuliah", "beban_deadline") if efek[f] > 0.05],
                      key=lambda f: -efek[f])
    if len(akademik) >= 2:
        a, b = akademik[:2]
        kalimat.append(f"Untukmu, {SATUAN_PRAKIRAAN[a][1]} menaikkan stres {angka(efek[a])} poin, "
                       f"lebih besar dari pengaruh {SATUAN_PRAKIRAAN[b][1]} ({angka(efek[b])} poin).")
        sudah.update((a, b))

    for f in sorted(efek, key=lambda f: -abs(efek[f])):
        if f in sudah or abs(efek[f]) < 0.05:
            continue
        arah = "menaikkan" if efek[f] > 0 else "menurunkan"
        frasa = SATUAN_PRAKIRAAN[f][1]
        kalimat.append(f"{frasa[0].upper() + frasa[1:]} {arah} stres {angka(abs(efek[f]))} poin.")
    return kalimat


def prakiraan_7_hari(user_id=DEFAULT_USER_ID, tidur=None, mulai=None, jumlah_hari=7):
    """Prakiraan stres 7 hari mulai hari ini.

    `tidur` (opsional) = what-if: tidur_3hari diganti nilai ini untuk semua hari.
    Mengembalikan {"cukup": False, ...} jika data latih kurang dari 10 hari.
    """
    hasil_latih = latih_prakiraan(user_id)
    if hasil_latih is None:
        return {"cukup": False, "minimal": MIN_HARI_REGRESI,
                "pesan": f"Data belum cukup: prakiraan butuh minimal {MIN_HARI_REGRESI} hari catatan."}

    model, rata_fitur = hasil_latih["model"], hasil_latih["rata_fitur"]
    koef = dict(zip(FITUR_PRAKIRAAN, (float(b) for b in model.coef_)))
    asumsi = kebiasaan_3_hari(user_id)
    if tidur is not None:
        asumsi["tidur_3hari"] = float(tidur)

    mulai = mulai or date.today()
    jadwal = layanan_jadwal.jadwal_semester(layanan_jadwal.semester_aktif(user_id), user_id)
    deadline_aktif = _semua_deadline(user_id, hanya_aktif=True)

    hari = []
    for i in range(jumlah_hari):
        tgl = mulai + timedelta(days=i)
        kuliah = layanan_jadwal.hitung_beban_kuliah(tgl, user_id, jadwal)
        fitur = {
            **asumsi,
            "jam_kuliah": kuliah["jam_kuliah"],
            "kuliah_pagi": kuliah["kuliah_pagi"],
            "beban_deadline": beban_deadline(tgl, deadline_aktif),
        }
        x = pd.DataFrame([[fitur[f] for f in FITUR_PRAKIRAAN]], columns=FITUR_PRAKIRAAN)
        skor = batasi_stres(model.predict(x)[0])

        # Kontribusi = pengaruh faktor dibanding hari rata-rata (poin stres)
        kontribusi = {f: round(koef[f] * (fitur[f] - float(rata_fitur[f])), 2) for f in FITUR_PRAKIRAAN}
        sesi = [j.jam_mulai for j in jadwal if j.hari == tgl.weekday()]
        jam_pertama = min(sesi) if sesi else None
        penaik = sorted((f for f in FITUR_PRAKIRAAN if kontribusi[f] >= AMBANG_ALASAN),
                        key=lambda f: -kontribusi[f])[:2]
        if penaik:
            alasan = " + ".join(_teks_faktor(f, fitur[f], tgl, deadline_aktif, jam_pertama) for f in penaik)
        elif kuliah["jam_kuliah"] == 0:
            alasan = "libur kuliah, tanpa deadline dekat" if fitur["beban_deadline"] < 0.5 else "libur kuliah"
        else:
            alasan = "jadwal cukup ringan"

        hari.append({
            "tanggal": tgl.isoformat(),
            "hari": layanan_jadwal.NAMA_HARI[tgl.weekday()],
            "skor": skor,
            **{f"cuaca_{k}": v for k, v in kategori_cuaca(skor).items()},
            "alasan": alasan,
            "fitur": {f: round(float(fitur[f]), 2) for f in FITUR_PRAKIRAAN},
            "kontribusi": kontribusi,
            "deadline": deadline_terberat(tgl, deadline_aktif),
        })

    terberat = max(hari, key=lambda h: h["skor"])
    return {
        "cukup": True,
        "whatif_tidur": tidur,
        "asumsi": asumsi,
        "hari": hari,
        "terberat": {k: terberat[k] for k in ("tanggal", "hari", "skor", "cuaca_ikon", "cuaca_nama", "alasan")},
        "insight": insight_prakiraan(koef),
        "koefisien": {f: round(v, 3) for f, v in koef.items()},
        "intercept": round(float(model.intercept_), 3),
        "evaluasi": evaluasi_waktu(hasil_latih["data"], FITUR_PRAKIRAAN),
        "jumlah_data": len(hasil_latih["data"]),
    }


def peringatan_dini(user_id=DEFAULT_USER_ID, prakiraan=None):
    """Hari ⛈️ Badai dalam 3 hari ke depan (hari ini sampai lusa), untuk pesan pagi bot."""
    prakiraan = prakiraan or prakiraan_7_hari(user_id)
    if not prakiraan.get("cukup"):
        return []
    return [h for h in prakiraan["hari"][:3] if h["cuaca_kunci"] == "badai"]
