"""Semua teks yang dikirim bot ke pengguna (fungsi murni: data -> str, parse_mode HTML).

Aturan: tanpa emoji, tanpa tanda seru, kalimat pendek. Teks dari pengguna atau database
selalu lewat `fmt.escape`. Handler tidak boleh menyusun kalimat sendiri.
"""

from __future__ import annotations

from bot import format as fmt
from bot.model import (
    DaftarDeadline,
    HasilTautan,
    Pengaturan,
    RingkasanHari,
    RingkasanMinggu,
    WaktuLuang,
)

LEBAR_NAMA_HARI = 8
LEBAR_LEVEL = 9
LEBAR_PERSEN = 3
LEBAR_LABEL_PENGATURAN = 22

PERINTAH = (
    ("hariini", "Beban dan jadwal hari ini"),
    ("besok", "Beban dan jadwal besok"),
    ("minggu", "Beban minggu ini"),
    ("deadline", "Deadline aktif terdekat"),
    ("luang", "Waktu kosong: /luang, /luang besok, /luang kamis, /luang minggu"),
    ("pengaturan", "Jam notifikasi dan jenis notifikasi"),
    ("bantuan", "Daftar perintah"),
    ("berhenti", "Putuskan tautan akun"),
)


def dengan_tautan(teks: str, label: str, url: str) -> str:
    """Menambahkan tautan teks ke web kalau alamatnya lokal (Telegram menolak tombol URL lokal)."""
    return teks if fmt.url_publik(url) else f"{teks}\n\n{fmt.tautan(label, url)}"


# ---------------------------------------------------------------------------
# Akun
# ---------------------------------------------------------------------------


def sambutan() -> str:
    return (
        "<b>Prakira</b>\n"
        "Bot ini mengirim ringkasan harian dan membantu mencatat sesi belajarmu.\n\n"
        'Untuk mulai, buka Prakira di web, masuk ke Profil, pilih "Hubungkan Telegram", '
        "lalu kirim kode 6 digit yang muncul ke chat ini."
    )


def sudah_tertaut() -> str:
    return "Akun Prakira sudah tertaut ke chat ini. Kirim /hariini atau /bantuan."


def tertaut(hasil: HasilTautan) -> str:
    return (
        f"Akun tertaut. Ringkasan pagi dikirim pukul {hasil.jam_pagi.replace(':', '.')} "
        f"dan rangkuman malam pukul {hasil.jam_malam.replace(':', '.')}. "
        "Ubah jamnya lewat /pengaturan."
    )


def kode_salah() -> str:
    return "Kode tidak cocok atau sudah kedaluwarsa. Buat kode baru di Profil."


def terlalu_banyak_percobaan() -> str:
    return "Terlalu banyak kode yang salah. Coba lagi 10 menit lagi dengan kode baru dari Profil."


def dipindahkan_ke_chat_lain() -> str:
    return "Akun Prakira dipindahkan ke chat lain."


def perlu_tautan() -> str:
    return "Chat ini belum tertaut ke akun Prakira. Kirim /start untuk caranya."


def konfirmasi_berhenti() -> str:
    return "Putuskan tautan akun Prakira dari chat ini? Ringkasan dan pengingat tidak dikirim lagi."


def sudah_diputus() -> str:
    return "Tautan diputus. Hubungkan lagi kapan saja lewat Profil di web."


def dibatalkan() -> str:
    return "Dibatalkan."


def bantuan() -> str:
    baris = [f"/{nama} · {keterangan}" for nama, keterangan in PERINTAH]
    return "<b>Perintah</b>\n" + "\n".join(baris)


# ---------------------------------------------------------------------------
# Lihat
# ---------------------------------------------------------------------------


def _baris_beban(persen: int, terisi: float, aktif: float) -> str:
    return (
        f"{fmt.batang_beban(persen)}  {persen}% · {fmt.angka(terisi)} dari {fmt.angka(aktif)} jam"
    )


def ringkasan_hari(r: RingkasanHari) -> str:
    """/hariini dan /besok: judul, batang beban, segmen, isi hari, dan catatan."""
    judul = f"<b>{fmt.escape(r.judul)} · {fmt.escape(r.level_nama)}</b>"
    if r.kosong:
        return f"{judul}\nTidak ada kuliah, kegiatan, atau sesi persiapan."
    bagian = [judul, _baris_beban(r.persen, r.jam_terisi, r.jam_aktif)]
    if r.segmen:
        bagian.append(" · ".join(f"{fmt.escape(s.nama)} {fmt.angka(s.jam)} jam" for s in r.segmen))
    bagian.append("")
    bagian += [f"{x.jam}  {fmt.escape(x.teks)}{' · selesai' if x.selesai else ''}" for x in r.isi]
    if r.catatan:
        bagian += ["", "Catatan: " + "; ".join(fmt.escape(c) for c in r.catatan)]
    return fmt.potong("\n".join(bagian))


def ringkasan_minggu(m: RingkasanMinggu) -> str:
    """/minggu: tabel 7 hari (dibungkus <code> supaya kolomnya sejajar) dan hari terberat."""
    baris = [
        f"{h.nama:<{LEBAR_NAMA_HARI}}{h.level_nama:<{LEBAR_LEVEL}}{fmt.batang_beban(h.persen)} "
        f"{h.persen:>{LEBAR_PERSEN}}%"
        for h in m.hari
    ]
    teks = f"<b>{fmt.escape(m.judul)}</b>\n<code>{fmt.escape(chr(10).join(baris))}</code>"
    if m.terberat:
        teks += f"\n\nTerberat: {fmt.escape(m.terberat.hari)} ({fmt.escape(m.terberat.alasan)})"
    return teks


def daftar_deadline(d: DaftarDeadline) -> str:
    if not d.deadline:
        return "<b>Deadline terdekat</b>\nTidak ada deadline aktif."
    baris = ["<b>Deadline terdekat</b>"]
    for x in d.deadline:
        baris.append(f"{fmt.escape(x.judul)} · {fmt.escape(x.tenggat)} · {fmt.escape(x.h)}")
        baris.append(f"  {x.progres}% · {fmt.escape(x.status)}")
    if d.lainnya:
        baris.append(f"dan {d.lainnya} lainnya di web")
    return fmt.potong("\n".join(baris))


def waktu_luang(w: WaktuLuang, sebutan: str) -> str:
    """/luang untuk satu hari atau tujuh hari."""
    if len(w.hari) == 1:
        h = w.hari[0]
        judul = f"<b>Waktu kosong {fmt.escape(sebutan)} · {fmt.tanggal_pendek(h.tanggal)}</b>"
        isi = [f"{s.mulai}–{s.selesai}  {fmt.durasi(s.menit)}" for s in h.slot] or [
            "Tidak ada waktu kosong."
        ]
        catatan = "setelah kuliah, kegiatan, dan sesi persiapan."
        return "\n".join(
            [judul, *isi, f"Dihitung dari jam belajar {fmt.escape(w.jendela)}, {catatan}"]
        )
    baris = ["<b>Waktu kosong 7 hari</b>"]
    for h in w.hari:
        slot = (
            " · ".join(f"{s.mulai}–{s.selesai} ({fmt.durasi(s.menit)})" for s in h.slot) or "penuh"
        )
        baris.append(f"{fmt.tanggal_pendek(h.tanggal)}: {slot}")
    baris.append(f"Hanya slot 1 jam atau lebih, dari jam belajar {fmt.escape(w.jendela)}.")
    return "\n".join(baris)


def contoh_luang() -> str:
    return "Contoh: /luang, /luang besok, /luang kamis, /luang minggu."


# ---------------------------------------------------------------------------
# Pengaturan
# ---------------------------------------------------------------------------


def _nyala(nilai: bool) -> str:
    return "Nyala" if nilai else "Mati"


def pengaturan(p: Pengaturan) -> str:
    baris = [
        ("Ringkasan pagi", f"{p.jam_pagi.replace(':', '.')}   {_nyala(p.notif_pagi)}"),
        ("Rangkuman malam", f"{p.jam_malam.replace(':', '.')}   {_nyala(p.notif_malam)}"),
        ("Ringkasan mingguan", f"Minggu 19.00   {_nyala(p.notif_mingguan)}"),
        ("Pengingat sesi", f"{p.menit_pengingat} menit sebelum   {_nyala(p.notif_pengingat)}"),
        (
            "Jam tenang",
            f"{p.jam_tenang_mulai.replace(':', '.')}–{p.jam_tenang_selesai.replace(':', '.')}",
        ),
    ]
    tabel = "\n".join(f"{label:<{LEBAR_LABEL_PENGATURAN}}{isi}" for label, isi in baris)
    return f"<b>Pengaturan notifikasi</b>\n<code>{fmt.escape(tabel)}</code>"


def pilih_jam(jenis: str) -> str:
    nama = "ringkasan pagi" if jenis == "pagi" else "rangkuman malam"
    return f"Pilih jam {nama}."


# ---------------------------------------------------------------------------
# Galat dan kasus tepi
# ---------------------------------------------------------------------------


def tidak_tersedia() -> str:
    return "Prakira sedang tidak bisa dihubungi. Coba lagi sebentar."


def data_berubah() -> str:
    return "Data ini sudah berubah. Kirim /hariini untuk versi terbaru."


def galat_umum() -> str:
    return "Ada yang tidak beres. Coba lagi sebentar."


def perintah_tidak_dikenal() -> str:
    return "Perintah tidak dikenal. Kirim /bantuan untuk daftar perintah."


def bukan_teks() -> str:
    return "Untuk sekarang, kirim teks atau gunakan perintah. Kirim /bantuan."


def teks_belum_didukung() -> str:
    return "Untuk sekarang, gunakan perintah. Kirim /bantuan untuk daftarnya."
