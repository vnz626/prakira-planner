"""Tampilan beban (Workload Tahap 2): batang beban, Beranda, Rencana, Insight, dan Profil."""

import re
from datetime import date, time, timedelta

from models import DEFAULT_USER_ID, Kegiatan, Profil
from services import insight, rencana
from tests.conftest import senin_depan
from tests.test_beban import hitung, kegiatan, kuliah


def _rapat(db, **ubah):
    data = dict(user_id=DEFAULT_USER_ID, judul="Rapat BEM", kategori="organisasi", tingkat="normal",
                berulang="mingguan", hari=0, jam_mulai=time(9, 0), jam_selesai=time(11, 0),
                berlaku_mulai=date.today() - timedelta(days=30))
    data.update(ubah)
    k = Kegiatan(**data)
    db.session.add(k)
    db.session.commit()
    return k


# ---------------------------------------------------------------------------
# Data batang beban
# ---------------------------------------------------------------------------

def test_aria_label_batang_lengkap():
    h = hitung([kuliah((7, 0), (12, 0))], [kegiatan("Rapat BEM", (19, 0), (21, 0)),
                                           kegiatan("Futsal", (16, 0), (17, 0), "memulihkan", "ukm")], persiapan=1.5)
    assert h["aria"] == ("Selasa 8 Desember: padat, 8,5 dari 12 jam terisi. Kuliah 5 jam, organisasi 2 jam, "
                         "persiapan 1,5 jam, ditambah kuliah pagi 07.00. Kegiatan memulihkan 1 jam tidak dihitung.")


def test_lebar_segmen_dan_tooltip():
    h = hitung([kuliah((8, 0), (14, 0))], [kegiatan("Rapat BEM", (19, 0), (21, 0))])
    lebar = {s["kategori"]: s["lebar"] for s in h["segmen"]}
    assert lebar == {"akademik": 50.0, "organisasi": 16.67}
    assert h["segmen"][1]["tip"] == "Rapat BEM · 2 jam (normal)"
    assert not h["lebih"]


def test_batang_di_atas_100_persen_diskalakan_penuh():
    h = hitung([kuliah((7, 0), (17, 0))], [kegiatan("Shift", (18, 0), (22, 0), "berat", "kerja")])
    assert h["lebih"] and h["lebih_teks"] == "+3,8 jam di atas jam aktif"
    assert round(sum(s["lebar"] for s in h["segmen"]), 1) == 100.0


# ---------------------------------------------------------------------------
# Halaman
# ---------------------------------------------------------------------------

def test_beranda_menampilkan_label_batang_dan_minggu_ini(client, db, jadwal_contoh):
    _rapat(db, hari=date.today().weekday())
    html = client.get("/").get_data(as_text=True)
    assert 'id="kartu-utama"' in html and 'class="label-level' in html
    assert "dari 12 jam terisi" in html
    assert html.count('class="kartu-hari ') == 7
    assert 'role="img" aria-label="' in html
    assert "seg-organisasi" in html  # rapat hari ini ikut di batang
    assert "Rapat BEM" in html
    assert "cuaca" not in html.lower()


def test_rencana_blok_kegiatan_warna_kategori_dan_filter(client, db, jadwal_contoh):
    k = _rapat(db, hari=1)
    senin = senin_depan()
    html = client.get(f"/rencana?minggu={senin.isoformat()}&pilih={(senin + timedelta(days=2)).isoformat()}").get_data(as_text=True)
    assert 'data-dipilih="2"' in html
    blok = re.search(r'<button type="button" class="blok blok-kegiatan kat-organisasi[^>]*data-kegiatan-id="%d"' % k.id, html)
    assert blok, "blok kegiatan dengan warna kategori tidak ada"
    assert 'data-filter-kat="organisasi"' in html and 'data-filter-kat="akademik"' in html
    assert "cuaca" not in html.lower()


def test_blok_bentrok_dibagi_lajur(client, db, jadwal_contoh):
    # Senin: Basis Data 08.00-10.00 bertabrakan dengan rapat 09.00-11.00
    _rapat(db)
    data = rencana.data_minggu(senin_depan(), jadwal_contoh)
    senin = data["hari"][0]["kegiatan"]
    lajur = sorted((b["label"], b["lajur"], b["jumlah_lajur"]) for b in senin if b["tipe"] in ("kuliah", "kegiatan"))
    assert lajur == [("Basis Data", 0, 2), ("Rapat BEM", 1, 2)]


def test_profil_menyimpan_jam_aktif_dan_menampilkan_rutin(client, db):
    _rapat(db)
    html = client.get("/profil").get_data(as_text=True)
    assert 'name="jam_aktif"' in html and "Rapat BEM" in html and 'id="kegiatan-rutin"' in html
    form = {"nama": "Uji", "jam_checkin": "21:00", "jam_prakiraan": "06:30", "maks_jam_belajar": "4",
            "jam_darurat": "2", "jam_aktif": "14", "jam_belajar_mulai": "08:00", "jam_belajar_selesai": "22:00"}
    assert client.post("/profil", data=form).status_code == 302
    assert db.session.get(Profil, DEFAULT_USER_ID).jam_aktif == 14
    assert client.post("/profil", data=dict(form, jam_aktif="17")).status_code == 400
    assert client.post("/profil", data=dict(form, jam_aktif="7.3")).status_code == 400


def test_bentrok_endpoint_untuk_dialog(client, jadwal_contoh):
    isian = {"judul": "Rapat", "kategori": "organisasi", "berulang": "mingguan", "hari": 0,
             "jam_mulai": "09:00", "jam_selesai": "10:00"}
    assert client.post("/api/kegiatan/bentrok", json=isian).get_json()["bentrok"] == [
        "Bentrok dengan Basis Data, Senin 08.00–10.00"]
    assert client.post("/api/kegiatan/bentrok", json={"judul": ""}).get_json()["bentrok"] == []


# ---------------------------------------------------------------------------
# Komposisi minggu (Insight)
# ---------------------------------------------------------------------------

def _minggu(**jam):
    per = {k: 0.0 for k in ("akademik", "organisasi", "kerja", "ukm", "pribadi", "persiapan")}
    per.update(jam)
    return {"label": "x", "per_kategori": per, "hari_penuh": 0}


def test_ringkas_komposisi_temuan_dan_selisih():
    lalu = _minggu(akademik=20, persiapan=5, organisasi=4.4, kerja=0)
    ini = _minggu(akademik=20, persiapan=6, organisasi=10, kerja=3)
    hasil = insight.ringkas_komposisi([lalu, ini])
    assert (hasil["ini"]["total"], hasil["ini"]["akademik"], hasil["ini"]["non_akademik"]) == (39, 26, 13)
    assert hasil["selisih"]["total"] == "+9,6 jam dari minggu lalu"
    assert hasil["temuan"] == "Organisasi memakai 26% waktumu minggu ini, naik dari 15%."
    assert hasil["dominan"] == "organisasi"


def test_ringkas_komposisi_tanpa_kegiatan():
    hasil = insight.ringkas_komposisi([_minggu(akademik=10), _minggu(akademik=12)])
    assert hasil["dominan"] is None
    assert hasil["temuan"].startswith("Minggu ini isinya kuliah dan persiapan")


def test_halaman_insight_menampilkan_komposisi(client, db, jadwal_contoh):
    _rapat(db)
    html = client.get("/insight").get_data(as_text=True)
    assert "Komposisi minggu" in html and 'id="grafik-komposisi"' in html
    assert "Total jam terisi" in html and "Hari Penuh" in html
