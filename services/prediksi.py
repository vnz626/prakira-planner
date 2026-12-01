"""Model stres personal (regresi linear), lapisan "menyesuaikan" Prakira.

    stres ~ b0 + b1*tidur_3hari + b2*jam_akademik + b3*jam_non_akademik + b4*kuliah_pagi
            + b5*tekanan_deadline + b6*sentimen_3hari

- jam_akademik     = jam kuliah + jam persiapan hari itu.
- jam_non_akademik = jam kegiatan (organisasi, kerja, UKM/hobi, pribadi) x faktor tingkat.
- Aktif setelah minimal 10 hari check-in berisi stres. Sebelum itu penjadwal memakai kapasitas biasa.
- Koefisien disimpan di tabel model_personal dan baru dilatih ulang kalau data berubah.
- Dipakai untuk "dari polamu, hari seperti ini biasanya stres X/10", what-if tidur, penalti stres
  CP-SAT, dan pengurangan kapasitas di hari yang diprediksi berat.
- Prakiraan beban (persen dan label) TIDAK memakai model ini (lihat services/beban.py).
"""

import json

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, r2_score

from models import DEFAULT_USER_ID, CatatanHarian, Deadline, Kegiatan, ModelPersonal, SesiPersiapan, db
from services import jadwal as layanan_jadwal
from services import kegiatan as layanan_kegiatan
from services import waktu
from services.beban import BATAS_PAGI, beban_deadline, ringkas

MIN_HARI_REGRESI = 10
PORSI_LATIH = 0.8  # split 80:20 berdasarkan urutan waktu
BATAS_STRES_BERAT = 7  # prediksi >= ini: kapasitas persiapan hari itu dikurangi
FITUR = ["tidur_3hari", "jam_akademik", "jam_non_akademik", "kuliah_pagi", "tekanan_deadline", "sentimen_3hari"]
VERSI_FITUR = "f2"  # dinaikkan setiap FITUR berubah, supaya model tersimpan dilatih ulang


def angka(x):
    """Format angka gaya Indonesia: 0.7 -> '0,7', 7.0 -> '7'."""
    x = round(float(x), 1)
    return str(int(x)) if x.is_integer() else str(x).replace(".", ",")


def batasi_stres(nilai):
    """Hasil prediksi dibatasi ke skala stres 1-10."""
    return round(min(10.0, max(1.0, float(nilai))), 1)


def evaluasi_waktu(df, fitur=FITUR, target="stres"):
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
    }


# ---------------------------------------------------------------------------
# Data latih
# ---------------------------------------------------------------------------

def data_latih(user_id=DEFAULT_USER_ID):
    """Fitur untuk setiap hari yang punya nilai stres."""
    catatan = CatatanHarian.query.filter_by(user_id=user_id).order_by(CatatanHarian.tanggal).all()
    if not catatan:
        return pd.DataFrame(columns=["tanggal", *FITUR, "stres"])
    df = pd.DataFrame([{"tanggal": c.tanggal, "tidur": c.tidur, "sentimen": c.sentimen, "stres": c.stres}
                       for c in catatan])
    seri = df.set_index(pd.to_datetime(df["tanggal"]))

    # Tidur: tidur semalam (sudah diketahui pagi itu), dirata-rata 3 hari. Sentimen diambil dari
    # 3 hari SEBELUMNYA, karena sentimen hari itu berasal dari cerita yang sama dengan nilai
    # stresnya (bocor).
    tidur_3 = seri["tidur"].astype(float).rolling("3D", min_periods=1).mean().to_numpy()
    df["tidur_3hari"] = df["tidur"].astype(float).fillna(pd.Series(tidur_3)).fillna(df["tidur"].mean()).fillna(7.0)
    sebelumnya = seri["sentimen"].astype(float).shift(freq="1D").rolling("3D", min_periods=1).mean()
    df["sentimen_3hari"] = pd.Series(sebelumnya.reindex(seri.index).to_numpy()).fillna(0.0)  # netral

    jadwal = layanan_jadwal.jadwal_semester(layanan_jadwal.semester_aktif(user_id), user_id)
    kuliah = [layanan_jadwal.hitung_beban_kuliah(t, user_id, jadwal) for t in df["tanggal"]]
    persiapan = {}
    for s in SesiPersiapan.query.filter_by(user_id=user_id, status="selesai"):
        persiapan[s.tanggal] = persiapan.get(s.tanggal, 0) + (s.menit_realisasi or s.menit) / 60
    # Deadline yang sudah selesai tetap dihitung: dulu ia pernah menekan
    deadline = [ringkas(d) for d in Deadline.query.filter_by(user_id=user_id)]
    kegiatan = layanan_kegiatan.per_tanggal(
        layanan_kegiatan.kemunculan_kegiatan(user_id, df["tanggal"].min(), df["tanggal"].max()))

    def non_akademik(t):
        return sum(x["menit"] / 60 * layanan_kegiatan.FAKTOR[x["tingkat"]] for x in kegiatan.get(t, []))

    def pagi(k, t):
        kegiatan_pagi = any(x["jam_mulai"] < BATAS_PAGI and x["tingkat"] != "memulihkan" for x in kegiatan.get(t, []))
        return int(bool(k["kuliah_pagi"]) or kegiatan_pagi)

    df["jam_akademik"] = [k["jam_kuliah"] + persiapan.get(t, 0) for k, t in zip(kuliah, df["tanggal"])]
    df["jam_non_akademik"] = [non_akademik(t) for t in df["tanggal"]]
    df["kuliah_pagi"] = [pagi(k, t) for k, t in zip(kuliah, df["tanggal"])]
    df["tekanan_deadline"] = [beban_deadline(t, deadline) for t in df["tanggal"]]
    return df[df["stres"].notna()][["tanggal", *FITUR, "stres"]].reset_index(drop=True)


def kebiasaan_3_hari(user_id=DEFAULT_USER_ID):
    """Asumsi untuk hari ke depan: rata-rata tidur dan sentimen 3 catatan terakhir yang terisi."""
    catatan = (CatatanHarian.query.filter_by(user_id=user_id)
               .order_by(CatatanHarian.tanggal.desc()).limit(14).all())

    def rata(kolom, default):
        nilai = [getattr(c, kolom) for c in catatan if getattr(c, kolom) is not None][:3]
        return round(sum(nilai) / len(nilai), 2) if nilai else default

    return {"tidur_3hari": rata("tidur", 7.0), "sentimen_3hari": rata("sentimen", 0.0)}


# ---------------------------------------------------------------------------
# Latih, simpan, dan pakai
# ---------------------------------------------------------------------------

# (pengali, kalimat) untuk menjelaskan koefisien dengan bahasa sehari-hari
SATUAN = {
    "tidur_3hari": (1, "tiap +1 jam tidur"),
    "jam_akademik": (1, "tiap +1 jam kuliah atau persiapan"),
    "jam_non_akademik": (1, "tiap +1 jam kegiatan non-akademik"),
    "kuliah_pagi": (1, "kuliah pagi"),
    "tekanan_deadline": (3, "deadline berat H-1"),
    "sentimen_3hari": (0.5, "suasana hati yang lebih positif"),
}


def poin_insight(koef, maks=3):
    """Pengaruh terbesar sebagai poin {"frasa", "arah" ("naik"/"turun"), "angka"} untuk tampilan berikon."""
    efek = {f: koef[f] * SATUAN[f][0] for f in FITUR}
    hasil = []
    for f in sorted(efek, key=lambda f: -abs(efek[f])):
        if abs(efek[f]) < 0.05:
            continue
        frasa = SATUAN[f][1]
        hasil.append({"frasa": frasa[0].upper() + frasa[1:], "arah": "naik" if efek[f] > 0 else "turun",
                      "angka": angka(abs(efek[f]))})
    return hasil[:maks]


def kalimat_insight(koef):
    efek = {f: koef[f] * SATUAN[f][0] for f in FITUR}
    hasil = []
    for f in sorted(efek, key=lambda f: -abs(efek[f])):
        if abs(efek[f]) < 0.05:
            continue
        frasa = SATUAN[f][1]
        arah = "menaikkan" if efek[f] > 0 else "menurunkan"
        hasil.append(f"{frasa[0].upper() + frasa[1:]} {arah} stres {angka(abs(efek[f]))} poin.")
    return hasil


def kalimat_kegiatan(model, kategori_dominan=None):
    """'Setiap 1 jam kegiatan non-akademik (paling banyak: organisasi) menaikkan stresmu 0,6 poin.'

    Model memakai satu fitur gabungan jam_non_akademik, jadi kategori hanya disebut sebagai
    yang paling banyak mengisi waktumu, bukan efek terpisah per kategori."""
    if not model:
        return None
    koef = model["koefisien"].get("jam_non_akademik")
    if koef is None or abs(koef) < 0.05:
        return None
    arah = "menaikkan" if koef > 0 else "menurunkan"
    kategori = f" (paling banyak: {kategori_dominan})" if kategori_dominan else ""
    return f"Setiap 1 jam kegiatan non-akademik{kategori} {arah} stresmu {angka(abs(koef))} poin."


def latih(user_id=DEFAULT_USER_ID):
    """Melatih model. Mengembalikan dict yang bisa disimpan sebagai JSON, atau None."""
    df = data_latih(user_id)
    if len(df) < MIN_HARI_REGRESI:
        return None
    model = LinearRegression().fit(df[FITUR], df["stres"])
    koef = {f: float(b) for f, b in zip(FITUR, model.coef_)}
    return {"koefisien": koef, "intercept": float(model.intercept_), "jumlah_data": len(df),
            "evaluasi": evaluasi_waktu(df), "insight": kalimat_insight(koef)}


def versi_data(user_id=DEFAULT_USER_ID):
    """Penanda yang berubah saat check-in ditambah, diedit, atau dihapus, atau jadwal diganti."""
    jumlah, terbaru = (db.session.query(db.func.count(CatatanHarian.id), db.func.max(CatatanHarian.updated_at))
                       .filter(CatatanHarian.user_id == user_id, CatatanHarian.stres.isnot(None)).one())
    kegiatan = (db.session.query(db.func.count(Kegiatan.id), db.func.max(Kegiatan.diubah))
                .filter(Kegiatan.user_id == user_id).one())
    return (f"{jumlah}|{terbaru}|{layanan_jadwal.semester_aktif(user_id)}|{VERSI_FITUR}"
            f"|{kegiatan[0]}|{kegiatan[1]}")[:120]


def ambil_model(user_id=DEFAULT_USER_ID):
    """Model tersimpan; dilatih ulang hanya kalau penanda versi datanya berubah."""
    versi = versi_data(user_id)
    if int(versi.split("|")[0]) < MIN_HARI_REGRESI:
        return None
    baris = db.session.get(ModelPersonal, user_id)
    if baris is not None and baris.versi == versi:
        data = json.loads(baris.data)
        if all(f in data.get("koefisien", {}) for f in FITUR):
            return data
    hasil = latih(user_id)
    if hasil is None:
        return None
    if baris is None:
        baris = ModelPersonal(user_id=user_id)
        db.session.add(baris)
    baris.versi, baris.data, baris.dilatih_pada = versi, json.dumps(hasil), waktu.sekarang()
    db.session.commit()
    return hasil


def prediksi(model, fitur):
    nilai = model["intercept"] + sum(model["koefisien"][f] * fitur[f] for f in FITUR)
    return batasi_stres(nilai)


def fitur_hari(asumsi, komponen, jam_persiapan=None):
    """Fitur satu hari ke depan dari komponen beban_hari (services/beban.py)."""
    persiapan = komponen["jam_persiapan"] if jam_persiapan is None else jam_persiapan
    return {**asumsi, "jam_akademik": komponen["jam_kuliah"] + persiapan,
            "jam_non_akademik": komponen.get("jam_kegiatan_efektif", 0.0),
            "kuliah_pagi": komponen["kuliah_pagi"], "tekanan_deadline": komponen["tekanan"]}


def tambahkan_stres(daftar_hari, user_id=DEFAULT_USER_ID, tidur_whatif=8.0):
    """Menambahkan "stres" dan "stres_whatif" (kalau tidur cukup) ke setiap hari prakiraan.

    Nilainya None selama model belum aktif. what-if hanya diisi kalau bedanya terasa.
    """
    model = ambil_model(user_id)
    asumsi = kebiasaan_3_hari(user_id) if model else None
    for h in daftar_hari:
        h["stres"] = h["stres_whatif"] = None
        if model is None:
            continue
        h["stres"] = prediksi(model, fitur_hari(asumsi, h["komponen"]))
        if asumsi["tidur_3hari"] < tidur_whatif - 0.25:
            nanti = prediksi(model, fitur_hari({**asumsi, "tidur_3hari": tidur_whatif}, h["komponen"]))
            if h["stres"] - nanti >= 0.3:
                h["stres_whatif"] = nanti
    return daftar_hari
