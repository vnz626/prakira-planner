"""Ketik cepat kegiatan: ekstrak_kegiatan dengan LLM dimock."""

from datetime import date

from services import ekstraksi, llm

HARI_INI = date(2026, 12, 1)  # Selasa


def jawab_llm(monkeypatch, data):
    terkirim = []

    def palsu(messages, **kwargs):
        terkirim.append(messages)
        return data, "groq"

    monkeypatch.setattr(llm, "chat_json", palsu)
    return terkirim


def test_rapat_bem_sekali_jam_selesai_perlu_dicek(monkeypatch):
    terkirim = jawab_llm(monkeypatch, {"judul": "Rapat BEM", "kategori": "organisasi", "berulang": "sekali",
                                       "tanggal": None, "hari": "Kamis", "jam_mulai": "19:00", "jam_selesai": None,
                                       "tempat": "sekre", "tingkat": "normal"})
    hasil = ekstraksi.ekstrak_kegiatan("rapat BEM kamis jam 7 malam di sekre", HARI_INI)
    assert hasil["kategori"] == "organisasi"
    assert hasil["berulang"] == "sekali"
    assert hasil["tanggal"] == "2026-12-03"  # Kamis terdekat
    assert (hasil["jam_mulai"], hasil["jam_selesai"]) == ("19:00", "21:00")
    assert hasil["perlu_dicek"] == ["jam_selesai"]
    assert hasil["tempat"] == "sekre"
    # Hari ini ikut dikirim supaya LLM bisa menghitung tanggal
    assert "Selasa, 2026-12-01" in terkirim[0][1]["content"]


def test_rapat_bem_mingguan(monkeypatch):
    jawab_llm(monkeypatch, {"judul": "Rapat BEM", "kategori": "organisasi", "berulang": "mingguan",
                            "tanggal": None, "hari": "Kamis", "jam_mulai": "19:00", "jam_selesai": "21:00",
                            "tempat": "sekre", "tingkat": "normal"})
    hasil = ekstraksi.ekstrak_kegiatan("rapat BEM tiap kamis jam 7-9 malam di sekre", HARI_INI)
    assert (hasil["berulang"], hasil["hari"], hasil["tanggal"]) == ("mingguan", 3, None)
    assert hasil["perlu_dicek"] == []


def test_isian_tidak_dikenal_dikosongkan(monkeypatch):
    jawab_llm(monkeypatch, {"judul": "Kumpul", "kategori": "akademik", "berulang": "sekali",
                            "tanggal": "2026-11-20", "jam_mulai": "jam 7", "tingkat": "parah"})
    hasil = ekstraksi.ekstrak_kegiatan("kumpul kemarin", HARI_INI)
    assert hasil["kategori"] is None and hasil["tingkat"] == "normal"
    assert set(hasil["perlu_dicek"]) == {"kategori", "tanggal", "jam_mulai"}


def test_llm_gagal_mengembalikan_none():
    # conftest membuat semua panggilan LLM gagal
    assert ekstraksi.ekstrak_kegiatan("rapat BEM kamis jam 7 malam di sekre", HARI_INI) is None
    assert ekstraksi.ekstrak_kegiatan("   ", HARI_INI) is None
