"""Clustering K-Means: mengelompokkan hari menjadi Hari Sehat, Kurang Istirahat, dan Kurang Aktif.

Langkah (sesuai rancangan):
1. Ambil catatan lengkap (tidur, air, olahraga, stres terisi), minimal 14 hari.
2. Fitur [tidur, air, olahraga, stres] dinormalisasi dengan StandardScaler.
3. KMeans(n_clusters=3, random_state=42).
4. Label dari centroid (dikembalikan ke skala asli):
   stres rata-rata terendah -> Hari Sehat,
   tidur rata-rata terendah dari sisanya -> Kurang Istirahat,
   cluster terakhir -> Kurang Aktif.
"""

from datetime import date

import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from models import DEFAULT_USER_ID, CatatanHarian

FITUR = ["tidur", "air", "olahraga", "stres"]
MIN_HARI_CLUSTER = 14
JUMLAH_CLUSTER = 3
LABEL_SEHAT, LABEL_ISTIRAHAT, LABEL_AKTIF = "Hari Sehat", "Kurang Istirahat", "Kurang Aktif"


def data_lengkap(user_id=DEFAULT_USER_ID):
    """Catatan yang keempat kolomnya terisi, urut tanggal."""
    baris = (
        CatatanHarian.query.filter(
            CatatanHarian.user_id == user_id,
            CatatanHarian.tidur.isnot(None),
            CatatanHarian.stres.isnot(None),
            CatatanHarian.air.isnot(None),
            CatatanHarian.olahraga.isnot(None),
        )
        .order_by(CatatanHarian.tanggal)
        .all()
    )
    return pd.DataFrame(
        [{"tanggal": c.tanggal, "tidur": c.tidur, "air": c.air, "olahraga": c.olahraga, "stres": c.stres}
         for c in baris],
        columns=["tanggal", *FITUR],
    )


def beri_label(centroid):
    """Memberi nama cluster dari centroid berskala asli (DataFrame, index = nomor cluster)."""
    sisa = list(centroid.index)
    sehat = centroid.loc[sisa, "stres"].idxmin()
    sisa.remove(sehat)
    istirahat = centroid.loc[sisa, "tidur"].idxmin()
    sisa.remove(istirahat)
    return {sehat: LABEL_SEHAT, istirahat: LABEL_ISTIRAHAT, sisa[0]: LABEL_AKTIF}


def evaluasi_k(x, k_min=2, k_max=8):
    """Inertia (elbow method) dan silhouette untuk K = 2..8, bahan laporan pemilihan K=3."""
    hasil = []
    for k in range(k_min, min(k_max, len(x) - 1) + 1):
        model = KMeans(n_clusters=k, random_state=42, n_init=10).fit(x)
        hasil.append({
            "k": k,
            "inertia": round(float(model.inertia_), 2),
            "silhouette": round(float(silhouette_score(x, model.labels_)), 3),
        })
    return hasil


def analisis_cluster(user_id=DEFAULT_USER_ID, dengan_evaluasi=True):
    """Hasil clustering lengkap untuk /api/analisis.

    Mengembalikan {"cukup": False, ...} jika data kurang dari 14 hari.
    """
    df = data_lengkap(user_id)
    if len(df) < MIN_HARI_CLUSTER:
        return {"cukup": False, "jumlah_data": len(df), "minimal": MIN_HARI_CLUSTER,
                "pesan": f"Data belum cukup: clustering butuh minimal {MIN_HARI_CLUSTER} hari catatan lengkap."}

    scaler = StandardScaler()
    x = scaler.fit_transform(df[FITUR])
    model = KMeans(n_clusters=JUMLAH_CLUSTER, random_state=42, n_init=10).fit(x)

    # Centroid dikembalikan ke skala asli supaya bisa dibaca dan diberi label
    centroid = pd.DataFrame(scaler.inverse_transform(model.cluster_centers_), columns=FITUR)
    nama = beri_label(centroid)
    df["label"] = [nama[i] for i in model.labels_]

    urutan = [LABEL_SEHAT, LABEL_ISTIRAHAT, LABEL_AKTIF]
    distribusi = {label: int((df["label"] == label).sum()) for label in urutan}
    rata_cluster = {
        nama[i]: {k: round(float(centroid.loc[i, k]), 1) for k in FITUR} for i in centroid.index
    }

    hari_ini = df[df["tanggal"] == date.today()]
    hasil = {
        "cukup": True,
        "jumlah_data": len(df),
        "distribusi": distribusi,
        "centroid": {label: rata_cluster[label] for label in urutan},
        "titik": [  # untuk scatter tidur vs stres yang diwarnai per cluster
            {"tanggal": r.tanggal.isoformat(), "tidur": r.tidur, "stres": int(r.stres), "label": r.label}
            for r in df.itertuples()
        ],
        "label_hari_ini": hari_ini["label"].iloc[0] if not hari_ini.empty else None,
        "label_terbanyak": max(distribusi, key=distribusi.get),
    }
    if dengan_evaluasi:
        hasil["evaluasi"] = {
            "silhouette_k3": round(float(silhouette_score(x, model.labels_)), 3),
            "elbow": evaluasi_k(x),
        }
    return hasil
