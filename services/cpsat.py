"""Penyusunan sesi persiapan dengan Constraint Programming (Google OR-Tools CP-SAT).

Waktu didiskretkan per 30 menit. Solver menentukan JUMLAH blok per deadline per hari;
penempatan jamnya memakai langkah slot yang sama dengan metode greedy.

Variabel   x[d,t]          = jumlah blok 30 menit deadline d di hari t
                             - non-kejar: 0, atau 2-4 (1 hanya jika sisa == 1 blok)
                             - kejar    : 0, atau 2-8 (dua sesi seimbang jika > 4 blok)
           kurang[d] >= 0  supaya model tetap punya solusi saat waktunya tidak cukup
           darurat_dipakai[t] >= 0  jam darurat dipakai di hari t (hanya untuk deadline kejar)
Batasan    sum_t x[d,t] + kurang[d] = sisa_blok[d]
           sum_d x[d,t] <= kapasitas_blok[t] + darurat_dipakai[t]
           sum_{non-kejar} x[d,t] <= kapasitas_blok[t]
Tujuan     (diminimalkan)
           penalti_kurang[d] x kurang[d]       urgensi & prioritas
           + BOBOT_DARURAT x darurat_dipakai[t]
           + BOBOT_LIBUR_KEJAR x blok kejar di hari libur
           + BOBOT_LIBUR x blok non-kejar di hari libur
           + PENALTI_UBAH x |x[d,t] - sebelumnya[d,t]|
           + beban puncak (persen), hari Penuh (> 85%), mepet, stres, luar horizon, jumlah sesi

Beban tetap tiap hari (`hari[t]["persen"]`) adalah persen beban tanpa sesi persiapan yang sedang
disusun; tiap blok 30 menit menambah `persen_per_blok` (0,5 jam / jam aktif x 100).
"""

import copy
import math

from services import beban, penjadwal

BATAS_DETIK = 2.0
SKALA = 10
BOBOT_KURANG = 1000
BOBOT_DARURAT = 60
BOBOT_LIBUR_KEJAR = 90
PENALTI_UBAH = 4
BOBOT_PUNCAK = 2
BOBOT_PENUH = 1
BOBOT_LIBUR = 300
BOBOT_LUAR_HORIZON = 2
AMBANG_PENUH = beban.BATAS_PENUH  # persen
PERSEN_PER_BLOK_DEFAULT = penjadwal.SLOT / 60 / beban.JAM_AKTIF_DEFAULT * 100
PENALTI_SESI = 4


def slot_terpanjang(hari, selesai_maks=None):
    """Jumlah blok 30 menit (maksimal 4) dari celah kosong terpanjang di hari itu."""
    for blok in range(penjadwal.BLOK_MAKS // penjadwal.SLOT, 0, -1):
        if penjadwal.cari_slot(hari, blok * penjadwal.SLOT, selesai_maks) is not None:
            return blok
    return 0


def slot_kejar_terpanjang(hari, selesai_maks=None):
    """Jumlah blok maksimal (hingga 8 dalam dua sesi seimbang) yang bisa ditempatkan di `hari`."""
    maks_satu = slot_terpanjang(hari, selesai_maks)
    for total in range(8, 4, -1):
        a = (total + 1) // 2
        b = total - a
        salin = {"buka": hari["buka"], "tutup": hari["tutup"], "sibuk": list(hari["sibuk"])}
        m1 = penjadwal.cari_slot(salin, a * penjadwal.SLOT, selesai_maks)
        if m1 is None:
            continue
        salin["sibuk"].append(penjadwal.sibuk_sesi(m1, m1 + a * penjadwal.SLOT))
        m2 = penjadwal.cari_slot(salin, b * penjadwal.SLOT, selesai_maks)
        if m2 is not None:
            return total
    return maks_satu


def penalti_mepet(jarak_hari):
    """Hari terakhir 6, dua hari sebelum batas 3, ... jauh dari batas 1."""
    return math.ceil(6 / max(jarak_hari, 1))


def penalti_stres(stres):
    return 0 if stres is None else max(0, round(stres - 5))


def _penalti_kurang_tugas(t, tgl_awal):
    hari_ke_batas = t.get("hari_ke_batas")
    if hari_ke_batas is None:
        hari_ke_batas = max(1, (t["akhir"] - tgl_awal).days)
    urgensi = 1 + 6 / max(hari_ke_batas, 1)
    pengali = 3 if t.get("prioritas", False) else 1
    return int(round(BOBOT_KURANG * t.get("bobot", 2) * urgensi * pengali))


def _tempatkan_sesi_hari(h, tgl, t, blok):
    """Menempatkan `blok` (bisa > 4 untuk deadline kejar -> 2 sesi seimbang). Mengembalikan (hasil, sisa_menit)."""
    pasangan = [(blok + 1) // 2, blok // 2] if blok > 4 else [blok]
    selesai_maks = t["jam_akhir"] if tgl == t["akhir"] else None
    hasil = []
    gagal = 0
    for b in pasangan:
        durasi = b * penjadwal.SLOT
        mulai = penjadwal.cari_slot(h, durasi, selesai_maks)
        if mulai is None:
            gagal += durasi
            continue
        pakai_normal = min(max(0, h["kapasitas"]), durasi)
        sisa_darurat = durasi - pakai_normal
        h["kapasitas"] -= pakai_normal
        if sisa_darurat > 0:
            h["darurat"] = max(0, h.get("darurat", 0) - sisa_darurat)
        h["sibuk"].append(penjadwal.sibuk_sesi(mulai, mulai + durasi))
        hasil.append({
            "deadline_id": t["id"],
            "tanggal": tgl,
            "mulai": mulai,
            "selesai": mulai + durasi,
            "pelonggaran": h["libur"],
            "darurat": sisa_darurat > 0,
        })
    return hasil, gagal


def susun_cpsat(tugas, hari):
    """Format masukan dan keluaran sama dengan penjadwal.susun_greedy. Mengubah `hari` di tempat.

    Melempar RuntimeError kalau solver tidak menemukan solusi.
    """
    if not tugas:
        return [], {}
    semula = copy.deepcopy(hari)
    from ortools.sat.python import cp_model

    tgl_awal = min(hari) if hari else tugas[0]["akhir"]
    ada_sebelumnya = any(h.get("sebelumnya") for h in hari.values())

    model = cp_model.CpModel()
    x, kurang, tujuan = {}, {}, []
    per_hari_semua = {}
    per_hari_non_kejar = {}

    for t in tugas:
        d, sisa_blok = t["id"], t["sisa"] // penjadwal.SLOT
        kejar = bool(t.get("kejar", False))
        pilihan_hari = []
        for tgl, h in hari.items():
            if tgl > t["akhir"] or tgl in t.get("hindari", ()):
                continue
            selesai_maks = t["jam_akhir"] if tgl == t["akhir"] else None
            kap_blok = int(h["kapasitas"] // penjadwal.SLOT)
            dar_blok = int(h.get("darurat", 0) // penjadwal.SLOT) if kejar else 0
            maks_slot = slot_kejar_terpanjang(h, selesai_maks) if kejar else slot_terpanjang(h, selesai_maks)
            maks = min(sisa_blok, maks_slot, kap_blok + dar_blok)
            nilai = [0] + [k for k in range(2, maks + 1)] + ([1] if sisa_blok == 1 and maks >= 1 else [])
            if len(nilai) == 1:
                continue
            var = model.NewIntVarFromDomain(cp_model.Domain.FromValues(nilai), f"x_{d}_{tgl}")
            ada = model.NewBoolVar(f"y_{d}_{tgl}")
            model.Add(var >= 1).OnlyEnforceIf(ada)
            model.Add(var == 0).OnlyEnforceIf(ada.Not())
            x[d, tgl] = var
            pilihan_hari.append(var)
            per_hari_semua.setdefault(tgl, []).append(var)
            if not kejar:
                per_hari_non_kejar.setdefault(tgl, []).append(var)

            libur_penalti = (BOBOT_LIBUR_KEJAR if kejar else BOBOT_LIBUR) if h["libur"] else 0
            biaya = (
                penalti_mepet((t["akhir"] - tgl).days + 1)
                + penalti_stres(h.get("stres"))
                + libur_penalti
                + (0 if h["awal"] else BOBOT_LUAR_HORIZON)
            )
            tujuan.append(SKALA * biaya * var)
            tujuan.append(PENALTI_SESI * ada)

            if ada_sebelumnya:
                lama = h.get("sebelumnya", {}).get(d, 0)
                if lama > 0:
                    diff = model.NewIntVar(-8, 8, f"diff_{d}_{tgl}")
                    ubah = model.NewIntVar(0, 8, f"ubah_{d}_{tgl}")
                    model.Add(diff == var - lama)
                    model.AddAbsEquality(ubah, diff)
                    tujuan.append(SKALA * PENALTI_UBAH * ubah)
                else:
                    tujuan.append(SKALA * PENALTI_UBAH * var)

        # Jika ada sesi lama pada hari yang tidak memiliki var (mis. hari sudah terlewat/penuh), penaltinya konstan
        kurang[d] = model.NewIntVar(0, sisa_blok, f"kurang_{d}")
        model.Add(sum(pilihan_hari) + kurang[d] == sisa_blok)
        tujuan.append(SKALA * _penalti_kurang_tugas(t, tgl_awal) * kurang[d])

    dasar = {tgl: int(round(h.get("persen", 0))) for tgl, h in hari.items()}
    per_blok = {tgl: max(1, int(round(h.get("persen_per_blok", PERSEN_PER_BLOK_DEFAULT)))) for tgl, h in hari.items()}
    batas_atas = max(dasar.values(), default=0) + 96 * max(per_blok.values(), default=1)
    puncak = model.NewIntVar(max(dasar.values(), default=0), batas_atas, "puncak")
    for tgl, daftar in per_hari_semua.items():
        kap_blok = int(hari[tgl]["kapasitas"] // penjadwal.SLOT)
        dar_blok = int(hari[tgl].get("darurat", 0) // penjadwal.SLOT)
        darurat_dipakai = model.NewIntVar(0, dar_blok, f"darurat_{tgl}")
        model.Add(sum(daftar) <= kap_blok + darurat_dipakai)
        if tgl in per_hari_non_kejar:
            model.Add(sum(per_hari_non_kejar[tgl]) <= kap_blok)
        tujuan.append(SKALA * BOBOT_DARURAT * darurat_dipakai)
        model.Add(puncak >= dasar[tgl] + per_blok[tgl] * sum(daftar))
        lebih = model.NewIntVar(0, batas_atas, f"lebih_{tgl}")
        model.Add(lebih >= dasar[tgl] + per_blok[tgl] * sum(daftar) - AMBANG_PENUH)
        tujuan.append(SKALA * BOBOT_PENUH * lebih)
    tujuan.append(SKALA * BOBOT_PUNCAK * puncak)
    model.Minimize(sum(tujuan))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = BATAS_DETIK
    solver.parameters.max_deterministic_time = BATAS_DETIK
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = 7
    if solver.Solve(model) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError("CP-SAT tidak menemukan solusi dalam batas waktu")

    # Tempatkan jamnya. Yang dibatasi jam tenggat didahulukan karena celahnya paling sempit.
    hasil, sisa_ulang = [], {}
    for tgl in sorted(per_hari_semua):
        h = hari[tgl]
        isi = [(t, solver.Value(x[t["id"], tgl])) for t in tugas if (t["id"], tgl) in x]
        isi = sorted(
            (p for p in isi if p[1] > 0),
            key=lambda p: (
                not (tgl == p[0]["akhir"] and p[0]["jam_akhir"] is not None),
                bool(p[0].get("kejar", False)),
                p[0]["urutan"],
            ),
        )
        for t, blok in isi:
            ditempatkan, gagal = _tempatkan_sesi_hari(h, tgl, t, blok)
            hasil.extend(ditempatkan)
            if gagal:
                sisa_ulang[t["id"]] = sisa_ulang.get(t["id"], 0) + gagal

    for d, var in kurang.items():
        menit = solver.Value(var) * penjadwal.SLOT
        if menit:
            sisa_ulang[d] = sisa_ulang.get(d, 0) + menit
    ulang = [{**t, "sisa": sisa_ulang[t["id"]]} for t in tugas if t["id"] in sisa_ulang]
    tambahan, masih_kurang = penjadwal.susun_greedy(ulang, hari)
    if masih_kurang:
        hari_greedy = copy.deepcopy(semula)
        sesi_greedy, kurang_greedy = penjadwal.susun_greedy(tugas, hari_greedy)
        tugas_map = {t["id"]: t for t in tugas}
        penalti_cpsat = sum(
            _penalti_kurang_tugas(tugas_map[did], tgl_awal) * m_ for did, m_ in masih_kurang.items()
        )
        penalti_greedy = sum(
            _penalti_kurang_tugas(tugas_map[did], tgl_awal) * m_ for did, m_ in kurang_greedy.items()
        )
        if penalti_greedy < penalti_cpsat:
            hari.update(hari_greedy)
            return sesi_greedy, kurang_greedy
    return hasil + tambahan, masih_kurang
