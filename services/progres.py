"""Mencocokkan sebutan tugas dari cerita ke deadline aktif, lalu mencatat progresnya.

Contoh: "laporan basdat" -> "Laporan Praktikum Basis Data". Kalau tidak yakin, tidak disimpan
diam-diam: pengguna diminta mengonfirmasi.
"""

import difflib
import re

from models import DEFAULT_USER_ID, Deadline, SesiPersiapan, db
from services import estimasi, penjadwal, waktu

MIRIP = 0.8  # batas kemiripan difflib untuk salah ketik
_KATA_UMUM = {"buat", "untuk", "yang", "dan", "di", "ke", "si", "nya", "matkul", "mata", "kuliah", "dari", "soal"}
# Sebutan sehari-hari yang tidak bisa ditebak dari hurufnya
_SINONIM = {"ai": "kecerdasan buatan", "ppt": "presentasi", "presentasinya": "presentasi",
            "laporannya": "laporan", "tugasnya": "tugas", "lapres": "laporan"}
# Kata yang juga cocok dengan jenis deadline
_KATA_JENIS = {"tugas": "tugas", "kuis": "kuis", "quiz": "kuis", "presentasi": "presentasi", "ujian": "ujian",
               "uts": "ujian", "uas": "ujian", "praktikum": "praktikum", "belajar": None}


def _pecah(teks):
    return [k for k in re.findall(r"[a-z0-9]+", teks.lower()) if k not in _KATA_UMUM]


def singkatan(kata):
    """Singkatan yang lazim dari kata-kata judul -> {singkatan: indeks kata yang diwakili}.

    "basis data" -> basdat, "jaringan komputer" -> jarkom, "tugas besar" -> tubes,
    "rekayasa perangkat lunak" -> rpl.
    """
    hasil = {}
    for i in range(len(kata) - 1):
        a, b = kata[i], kata[i + 1]
        for x in (2, 3, 4, 5):
            for y in (2, 3, 4):
                if len(a) >= x and len(b) >= y:
                    hasil.setdefault(a[:x] + b[:y], {i, i + 1})
    for awal in range(len(kata)):
        for akhir in range(awal + 3, len(kata) + 1):
            hasil.setdefault("".join(k[0] for k in kata[awal:akhir]), set(range(awal, akhir)))
    return hasil


def nilai_cocok(sebutan, judul, jenis):
    """(porsi kata sebutan yang cocok, jumlah kata judul yang terwakili)."""
    kata = []
    for k in _pecah(sebutan):
        kata += _pecah(_SINONIM.get(k, k))
    if not kata:
        return 0.0, 0
    kata_judul = _pecah(judul)
    pendek = singkatan(kata_judul)
    cocok, terwakili = 0, set()
    for k in kata:
        if k in kata_judul:
            terwakili.add(kata_judul.index(k))
        elif k in pendek:
            terwakili |= pendek[k]
        else:
            mirip = difflib.get_close_matches(k, kata_judul, n=1, cutoff=MIRIP)
            if mirip:
                terwakili.add(kata_judul.index(mirip[0]))
            elif _KATA_JENIS.get(k) != jenis:
                continue
        cocok += 1
    return cocok / len(kata), len(terwakili)


def cocokkan(sebutan, daftar):
    """Mencari deadline yang dimaksud.

    Mengembalikan (deadline|None, yakin, kandidat). `yakin` hanya True kalau semua kata cocok,
    ada kata judul yang terwakili, dan tidak ada deadline lain yang sama kuatnya.
    """
    nilai = []
    for d in daftar:
        porsi, terwakili = nilai_cocok(sebutan, d.judul, d.jenis)
        if porsi > 0:
            nilai.append(((porsi, terwakili), d))
    if not nilai:
        return None, False, []
    nilai.sort(key=lambda x: (-x[0][0], -x[0][1], x[1].tanggal, x[1].id))
    (porsi, terwakili), terbaik = nilai[0]
    seri = len(nilai) > 1 and nilai[1][0] == (porsi, terwakili)
    yakin = porsi == 1.0 and terwakili > 0 and not seri
    return terbaik, yakin, [d for _, d in nilai[:3]]


# ---------------------------------------------------------------------------
# Mencatat progres
# ---------------------------------------------------------------------------

def _sesi_baru(d, menit, sekarang):
    """Sesi baru bertanggal hari ini untuk pekerjaan di luar rencana."""
    akhir = max(penjadwal.menit(sekarang.time()), 1)
    mulai = max(0, akhir - menit)
    s = SesiPersiapan(user_id=d.user_id, deadline_id=d.id, tanggal=sekarang.date(),
                      jam_mulai=penjadwal.jam(mulai), jam_selesai=penjadwal.jam(max(akhir, mulai + 1)))
    s.deadline = d
    db.session.add(s)
    return s


def catat_progres(d, menit=None, persen=None, sesi_dicentang=(), sekarang=None):
    """Menambahkan waktu pengerjaan dan/atau menetapkan persen progres sebuah deadline.

    Memakai jalur `penjadwal.catat_sesi` supaya hasilnya sama dengan dialog Catat sesi.
    Belum commit dan belum menyusun ulang rencana.
    """
    sekarang = sekarang or waktu.sekarang()
    persen_bersih = max(d.progres, int(persen)) if persen is not None else None
    hari_ini = (SesiPersiapan.query.filter_by(deadline_id=d.id, tanggal=sekarang.date())
                .order_by(SesiPersiapan.jam_mulai).all())
    baru_dicentang = next((s for s in hari_ini if s.id in sesi_dicentang and s.status == "selesai"), None)
    rencana = next((s for s in hari_ini if s.status == "rencana"), None)

    if menit:
        durasi = max(5, min(12 * 60, int(menit)))
        if baru_dicentang:
            penjadwal.batalkan_catatan(baru_dicentang)
            penjadwal.catat_sesi(baru_dicentang, durasi, persen=persen_bersih, sekarang=sekarang)
        elif rencana:
            penjadwal.catat_sesi(rencana, durasi, persen=persen_bersih, sekarang=sekarang)
        else:
            s = _sesi_baru(d, durasi, sekarang)
            penjadwal.catat_sesi(s, durasi, persen=persen_bersih, sekarang=sekarang)
    elif persen_bersih is not None:
        if rencana:
            penjadwal.catat_sesi(rencana, rencana.menit, persen=persen_bersih, sekarang=sekarang)
        else:
            d.progres = persen_bersih
            if persen_bersih == 100:
                d.selesai = True
                d.prioritas = False
                for lain in SesiPersiapan.query.filter_by(deadline_id=d.id, status="rencana").all():
                    db.session.delete(lain)
                db.session.flush()
                db.session.expire(d, ["sesi"])
    db.session.flush()


def validasi_item(item):
    """Satu item progres hasil ekstraksi -> {"deadline": str, "menit": int|None, "persen": int|None}."""
    if not isinstance(item, dict):
        return None
    sebutan = str(item.get("deadline") or "").strip()[:100]
    angka = {}
    for kunci, bawah, atas in (("menit", 1, 12 * 60), ("persen", 0, 100)):
        try:
            nilai = float(str(item.get(kunci)).replace(",", "."))
            angka[kunci] = int(round(nilai)) if bawah <= nilai <= atas else None
        except (ValueError, OverflowError):
            angka[kunci] = None
    if not sebutan or (angka["menit"] is None and angka["persen"] is None):
        return None
    return {"deadline": sebutan, **angka}


def kalimat_tambahan(menit, persen):
    bagian = []
    if menit:
        bagian.append(f"+{estimasi.angka(menit / 60)} jam" if menit >= 60 else f"+{menit} menit")
    if persen is not None:
        bagian.append(f"{persen}%")
    return ", ".join(bagian)


def proses_progres(items, sesi_dicentang=(), user_id=DEFAULT_USER_ID):
    """Menerapkan item progres yang pasti, dan mengumpulkan yang perlu dikonfirmasi.

    Mengembalikan (diterapkan, konfirmasi, tidak_ketemu).
    """
    aktif = Deadline.query.filter_by(user_id=user_id, selesai=False).all()
    diterapkan, konfirmasi, tidak_ketemu = [], [], []
    for item in filter(None, map(validasi_item, items or [])):
        d, yakin, kandidat = cocokkan(item["deadline"], aktif)
        if d is None:
            tidak_ketemu.append(item["deadline"])
        elif yakin:
            catat_progres(d, item["menit"], item["persen"], sesi_dicentang)
            diterapkan.append({"deadline_id": d.id, "judul": d.judul, "menit": item["menit"],
                               "persen": item["persen"], "progres": d.progres})
        else:
            konfirmasi.append({"sebutan": item["deadline"], "menit": item["menit"], "persen": item["persen"],
                               "kandidat": [{"deadline_id": k.id, "judul": k.judul} for k in kandidat]})
    return diterapkan, konfirmasi, tidak_ketemu
