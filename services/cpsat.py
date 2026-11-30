"""Penyusunan sesi persiapan dengan Constraint Programming (Google OR-Tools CP-SAT).

Waktu didiskretkan per 30 menit. Solver menentukan JUMLAH blok per deadline per hari;
penempatan jamnya memakai langkah slot yang sama dengan metode greedy.

Variabel   x[d,t]  = jumlah blok 30 menit deadline d di hari t (0, atau 2-4; 1 hanya jika
                     sisa kerjanya memang tinggal 1 blok)
           kurang[d] >= 0 supaya model tetap punya solusi saat waktunya tidak cukup
Batasan    sum_t x[d,t] + kurang[d] = sisa_blok[d]
           x[d,t] = 0 di luar rentang deadline, dan tidak melebihi slot kosong terpanjang
           sum_d x[d,t] <= kapasitas_blok[t]
Tujuan     (diminimalkan)
           1000 x kurang                       semua kerja harus masuk dulu
           + 20 x beban_puncak (poin skor)     ratakan beban
           + 10 x kelebihan di atas skor 8     jangan membuat hari menjadi Badai
           + penalti_mepet x blok              makin dekat tenggat, makin mahal
           + penalti_stres x blok              dari model stres personal (0 jika belum cukup data)
           + penalti_libur x blok              hari libur hanya kalau tidak ada cara lain
           + penalti di luar horizon x blok    cicil dari sekarang
           + sedikit penalti per sesi (lebih suka sedikit sesi panjang)

Hasilnya tidak bergantung pada rencana sebelumnya: masukan yang sama selalu menghasilkan
rencana yang sama, sehingga menyusun ulang tanpa perubahan tidak memindahkan apa pun.
(Dulu ada bonus untuk pasangan deadline-hari lama, tetapi karena penempatan jam bisa berbeda
dari jawaban solver, bonus itu membuat rencana bolak-balik di antara dua susunan.)
"""

import copy
import math

from services import beban, penjadwal

BATAS_DETIK = 2.0
SKALA = 10  # semua bobot dikalikan ini supaya penalti per sesi bisa lebih kecil dari 1
BOBOT_KURANG = 1000
BOBOT_PUNCAK = 2  # per 0,1 poin skor
BOBOT_BADAI = 1  # per 0,1 poin skor di atas ambang Badai
BOBOT_LIBUR = 300
BOBOT_LUAR_HORIZON = 2
AMBANG_BADAI = 80  # skor 8, dalam persepuluh poin
# Satu blok 30 menit menambah skor hari sebesar ini (persepuluh poin)
SKOR_PER_BLOK = round(beban.BOBOT["jam_persiapan"] * penjadwal.SLOT / 60 * 10)
PENALTI_SESI = 4  # sebelum diskalakan: 0,4 poin per sesi


def slot_terpanjang(hari, selesai_maks=None):
    """Jumlah blok 30 menit (maksimal 4) dari celah kosong terpanjang di hari itu."""
    for blok in range(penjadwal.BLOK_MAKS // penjadwal.SLOT, 0, -1):
        if penjadwal.cari_slot(hari, blok * penjadwal.SLOT, selesai_maks) is not None:
            return blok
    return 0


def penalti_mepet(jarak_hari):
    """Hari terakhir 6, dua hari sebelum batas 3, ... jauh dari batas 1."""
    return math.ceil(6 / max(jarak_hari, 1))


def penalti_stres(stres):
    return 0 if stres is None else max(0, round(stres - 5))


def susun_cpsat(tugas, hari):
    """Format masukan dan keluaran sama dengan penjadwal.susun_greedy. Mengubah `hari` di tempat.

    Melempar RuntimeError kalau solver tidak menemukan solusi.
    """
    if not tugas:
        return [], {}
    semula = copy.deepcopy(hari)
    from ortools.sat.python import cp_model

    model = cp_model.CpModel()
    x, kurang, tujuan = {}, {}, []
    per_hari = {}
    for t in tugas:
        d, sisa_blok = t["id"], t["sisa"] // penjadwal.SLOT
        pilihan_hari = []
        for tgl, h in hari.items():
            if tgl > t["akhir"]:
                continue
            maks = min(sisa_blok, slot_terpanjang(h, t["jam_akhir"] if tgl == t["akhir"] else None),
                       int(h["kapasitas"] // penjadwal.SLOT))
            nilai = [0] + [k for k in range(2, maks + 1)] + ([1] if sisa_blok == 1 and maks >= 1 else [])
            if len(nilai) == 1:
                continue
            var = model.NewIntVarFromDomain(cp_model.Domain.FromValues(nilai), f"x_{d}_{tgl}")
            ada = model.NewBoolVar(f"y_{d}_{tgl}")
            model.Add(var >= 1).OnlyEnforceIf(ada)
            model.Add(var == 0).OnlyEnforceIf(ada.Not())
            x[d, tgl] = var
            pilihan_hari.append(var)
            per_hari.setdefault(tgl, []).append(var)

            biaya = (penalti_mepet((t["akhir"] - tgl).days + 1) + penalti_stres(h.get("stres"))
                     + (BOBOT_LIBUR if h["libur"] else 0) + (0 if h["awal"] else BOBOT_LUAR_HORIZON))
            tujuan.append(SKALA * biaya * var)
            tujuan.append(PENALTI_SESI * ada)
        kurang[d] = model.NewIntVar(0, sisa_blok, f"kurang_{d}")
        model.Add(sum(pilihan_hari) + kurang[d] == sisa_blok)
        # Kalau memang harus ada yang tidak muat, deadline berbobot besar didahulukan
        tujuan.append(SKALA * (BOBOT_KURANG + t.get("bobot", 0)) * kurang[d])

    dasar = {tgl: int(round(h.get("skor", 0) * 10)) for tgl, h in hari.items()}
    batas_atas = max(dasar.values(), default=0) + 48 * SKOR_PER_BLOK
    puncak = model.NewIntVar(max(dasar.values(), default=0), batas_atas, "puncak")
    for tgl, daftar in per_hari.items():
        model.Add(sum(daftar) <= int(hari[tgl]["kapasitas"] // penjadwal.SLOT))
        model.Add(puncak >= dasar[tgl] + SKOR_PER_BLOK * sum(daftar))
        lebih = model.NewIntVar(0, batas_atas, f"lebih_{tgl}")
        model.Add(lebih >= dasar[tgl] + SKOR_PER_BLOK * sum(daftar) - AMBANG_BADAI)
        tujuan.append(SKALA * BOBOT_BADAI * lebih)
    tujuan.append(SKALA * BOBOT_PUNCAK * puncak)
    model.Minimize(sum(tujuan))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = BATAS_DETIK
    # Batas dalam satuan kerja solver (bukan jam dinding) supaya hasilnya tetap sama di komputer sibuk
    solver.parameters.max_deterministic_time = BATAS_DETIK
    # Satu pekerja + seed tetap: masukan yang sama menghasilkan rencana yang sama
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = 7
    if solver.Solve(model) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError("CP-SAT tidak menemukan solusi dalam batas waktu")

    # Tempatkan jamnya. Yang dibatasi jam tenggat didahulukan karena celahnya paling sempit.
    hasil, sisa_ulang = [], {}
    for tgl in sorted(per_hari):
        h = hari[tgl]
        isi = [(t, solver.Value(x[t["id"], tgl])) for t in tugas if (t["id"], tgl) in x]
        isi = sorted((p for p in isi if p[1] > 0),
                     key=lambda p: (not (tgl == p[0]["akhir"] and p[0]["jam_akhir"] is not None),
                                    p[0]["urutan"]))
        for t, blok in isi:
            durasi = blok * penjadwal.SLOT
            selesai_maks = t["jam_akhir"] if tgl == t["akhir"] else None
            mulai = penjadwal.cari_slot(h, durasi, selesai_maks)
            if mulai is None:  # celah terpecah oleh sesi lain: kerjanya ditaruh ulang oleh greedy
                sisa_ulang[t["id"]] = sisa_ulang.get(t["id"], 0) + durasi
                continue
            h["kapasitas"] -= durasi
            h["sibuk"].append(penjadwal.sibuk_sesi(mulai, mulai + durasi))
            hasil.append({"deadline_id": t["id"], "tanggal": tgl, "mulai": mulai, "selesai": mulai + durasi,
                          "pelonggaran": h["libur"]})

    # Sisa (tidak muat dengan aturan 1 sesi per hari, atau gagal ditempatkan) dicoba lagi dengan
    # pelonggaran bertahap milik greedy
    for d, var in kurang.items():
        menit = solver.Value(var) * penjadwal.SLOT
        if menit:
            sisa_ulang[d] = sisa_ulang.get(d, 0) + menit
    ulang = [{**t, "sisa": sisa_ulang[t["id"]]} for t in tugas if t["id"] in sisa_ulang]
    tambahan, masih_kurang = penjadwal.susun_greedy(ulang, hari)
    if masih_kurang:
        # Waktu sangat sempit: potongan sisa bisa tidak muat di celah yang tersisa. Kalau greedy
        # dari awal bisa memuat lebih banyak kerja, hasilnya yang dipakai.
        hari_greedy = copy.deepcopy(semula)
        sesi_greedy, kurang_greedy = penjadwal.susun_greedy(tugas, hari_greedy)
        if sum(kurang_greedy.values()) < sum(masih_kurang.values()):
            hari.update(hari_greedy)
            return sesi_greedy, kurang_greedy
    return hasil + tambahan, masih_kurang
