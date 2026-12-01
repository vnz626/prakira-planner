"""bot.pesan: setiap contoh pesan di rancangan bagian 5 (tahap 1)."""

from __future__ import annotations

from datetime import date

from bot import pesan
from bot.model import (
    BarisIsi,
    DaftarDeadline,
    DeadlineRingkas,
    HariLuang,
    HariMinggu,
    HasilTautan,
    Pengaturan,
    RingkasanHari,
    RingkasanMinggu,
    Segmen,
    SlotLuang,
    Terberat,
    WaktuLuang,
)


def hari(**ubah) -> RingkasanHari:
    data = dict(
        tanggal=date(2026, 12, 1),
        judul="Selasa, 1 Des",
        level="padat",
        level_nama="Padat",
        persen=71,
        jam_terisi=8.5,
        jam_aktif=12,
        segmen=(Segmen("Kuliah", 5), Segmen("Organisasi", 2), Segmen("Persiapan", 1.5)),
        isi=(
            BarisIsi("07.00", "Algoritma dan Struktur Data · R. 204", "kuliah", False),
            BarisIsi("10.00", "Jaringan Komputer · Lab 1", "kuliah", False),
            BarisIsi("13.30", "Persiapan: Presentasi AI · 1,5 jam", "sesi", True),
            BarisIsi("19.00", "Rapat BEM · Sekre", "kegiatan", False),
        ),
        catatan=("kuliah pagi",),
        kosong=False,
    )
    data.update(ubah)
    return RingkasanHari(**data)


def test_ringkasan_hari_sesuai_contoh():
    assert pesan.ringkasan_hari(hari()) == (
        "<b>Selasa, 1 Des · Padat</b>\n"
        "■■■■■■■□□□  71% · 8,5 dari 12 jam\n"
        "Kuliah 5 jam · Organisasi 2 jam · Persiapan 1,5 jam\n"
        "\n"
        "07.00  Algoritma dan Struktur Data · R. 204\n"
        "10.00  Jaringan Komputer · Lab 1\n"
        "13.30  Persiapan: Presentasi AI · 1,5 jam · selesai\n"
        "19.00  Rapat BEM · Sekre\n"
        "\n"
        "Catatan: kuliah pagi"
    )


def test_ringkasan_hari_kosong_dan_escape():
    kosong = hari(judul="Kamis, 3 Des", level_nama="Longgar", isi=(), kosong=True)
    assert pesan.ringkasan_hari(kosong) == (
        "<b>Kamis, 3 Des · Longgar</b>\nTidak ada kuliah, kegiatan, atau sesi persiapan."
    )
    berbahaya = hari(isi=(BarisIsi("19.00", "Rapat <b>panitia</b> & co", "kegiatan", False),))
    assert "Rapat &lt;b&gt;panitia&lt;/b&gt; &amp; co" in pesan.ringkasan_hari(berbahaya)


def test_ringkasan_minggu_kolom_sejajar():
    data = [("Sen 30", "Normal", 58), ("Rab 2", "Penuh", 99), ("Min 6", "Longgar", 0)]
    m = RingkasanMinggu(
        "Minggu ini",
        tuple(HariMinggu(date(2026, 11, 30), n, lv.lower(), lv, p) for n, lv, p in data),
        Terberat("Rabu", "Penuh", 99, "kuliah 7 jam + rapat panitia"),
    )
    assert pesan.ringkasan_minggu(m) == (
        "<b>Minggu ini</b>\n<code>"
        "Sen 30  Normal   ■■■■■■□□□□  58%\n"
        "Rab 2   Penuh    ■■■■■■■■■■  99%\n"
        "Min 6   Longgar  □□□□□□□□□□   0%</code>\n\n"
        "Terberat: Rabu (kuliah 7 jam + rapat panitia)"
    )


def test_daftar_deadline_dan_lainnya():
    d = DaftarDeadline(
        (
            DeadlineRingkas(
                1,
                "UAS Basis Data",
                "Rab, 2 Des",
                "H-1",
                40,
                "tertinggal",
                "Tertinggal dari target 60%",
            ),
            DeadlineRingkas(
                2, "Laporan Praktikum Jarkom", "Jum, 4 Des 20.00", "H-3", 30, "aman", "Aman"
            ),
        ),
        lainnya=3,
    )
    assert pesan.daftar_deadline(d) == (
        "<b>Deadline terdekat</b>\n"
        "UAS Basis Data · Rab, 2 Des · H-1\n"
        "  40% · Tertinggal dari target 60%\n"
        "Laporan Praktikum Jarkom · Jum, 4 Des 20.00 · H-3\n"
        "  30% · Aman\n"
        "dan 3 lainnya di web"
    )
    assert pesan.daftar_deadline(DaftarDeadline((), 0)).endswith("Tidak ada deadline aktif.")


def test_waktu_luang_satu_hari_sesuai_contoh():
    w = WaktuLuang(
        "08.00–22.00",
        (
            HariLuang(
                date(2026, 12, 2),
                (
                    SlotLuang("13.00", "14.00", 60),
                    SlotLuang("16.30", "19.00", 150),
                    SlotLuang("21.00", "22.00", 60),
                ),
            ),
        ),
    )
    assert pesan.waktu_luang(w, "besok") == (
        "<b>Waktu kosong besok · Rab, 2 Des</b>\n"
        "13.00–14.00  1 jam\n"
        "16.30–19.00  2,5 jam\n"
        "21.00–22.00  1 jam\n"
        "Dihitung dari jam belajar 08.00–22.00, setelah kuliah, kegiatan, dan sesi persiapan."
    )


def test_waktu_luang_seminggu_dan_hari_penuh():
    w = WaktuLuang(
        "08.00–22.00",
        (
            HariLuang(date(2026, 11, 30), (SlotLuang("19.00", "22.00", 180),)),
            HariLuang(date(2026, 12, 1), ()),
        ),
    )
    teks = pesan.waktu_luang(w, "7 hari")
    assert "Sen, 30 Nov: 19.00–22.00 (3 jam)" in teks and "Sel, 1 Des: penuh" in teks


def test_akun_dan_pengaturan():
    assert pesan.tertaut(HasilTautan(None, "06:30", "21:00")) == (
        "Akun tertaut. Ringkasan pagi dikirim pukul 06.30 dan rangkuman malam pukul 21.00. "
        "Ubah jamnya lewat /pengaturan."
    )
    p = Pengaturan(True, "06:30", True, "21:00", True, False, 10, "22:00", "06:00")
    teks = pesan.pengaturan(p)
    assert teks.startswith("<b>Pengaturan notifikasi</b>\n<code>")
    assert "Ringkasan pagi        06.30   Nyala" in teks
    assert "Pengingat sesi        10 menit sebelum   Mati" in teks
    assert "Jam tenang            22.00–06.00" in teks


def test_tautan_web_lokal_ditulis_di_pesan():
    assert pesan.dengan_tautan("isi", "Buka Rencana", "https://prakira.id/rencana") == "isi"
    assert pesan.dengan_tautan("isi", "Buka Rencana", "http://127.0.0.1:5000/rencana") == (
        'isi\n\n<a href="http://127.0.0.1:5000/rencana">Buka Rencana</a>'
    )


def test_tanpa_emoji_dan_tanda_seru():
    teks = [
        pesan.sambutan(),
        pesan.bantuan(),
        pesan.kode_salah(),
        pesan.tidak_tersedia(),
        pesan.perintah_tidak_dikenal(),
        pesan.bukan_teks(),
        pesan.contoh_luang(),
        pesan.ringkasan_hari(hari()),
    ]
    for t in teks:
        assert "!" not in t
        assert all(ord(c) < 0x1F000 for c in t)
