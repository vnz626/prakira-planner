"""Endpoint API: perubahan sesi, validasi check-in, dan kegiatan non-akademik."""

from datetime import date, time, timedelta

import pytest

from models import DEFAULT_USER_ID, Deadline, SesiPersiapan
from services import penjadwal
from tests.conftest import senin_depan


@pytest.fixture
def sesi(db, jadwal_contoh):
    """Satu sesi persiapan Selasa minggu depan untuk tugas yang dikumpulkan Jumat minggu depan."""
    senin = senin_depan()
    d = Deadline(user_id=DEFAULT_USER_ID, judul="Laporan Basis Data", jenis="tugas", tempat="kumpul",
                 tanggal=senin + timedelta(days=4), jam=time(20, 0), bobot=2, estimasi_jam=2)
    db.session.add(d)
    db.session.flush()
    s = SesiPersiapan(user_id=DEFAULT_USER_ID, deadline_id=d.id, tanggal=senin + timedelta(days=1),
                      jam_mulai=time(14, 0), jam_selesai=time(16, 0))
    db.session.add(s)
    db.session.commit()
    return s


def test_pindah_ke_hari_yang_sudah_lewat_ditolak(client, sesi):
    kemarin = date.today() - timedelta(days=1)
    r = client.patch(f"/api/sesi/{sesi.id}", json={"tanggal": kemarin.isoformat(), "jam_mulai": "14:00"})
    assert r.status_code == 400
    assert "sudah lewat" in r.get_json()["error"]


def test_pindah_yang_bentrok_dengan_kuliah_ditolak(client, sesi):
    senin = senin_depan()  # Basis Data 08.00-10.00
    r = client.patch(f"/api/sesi/{sesi.id}", json={"tanggal": senin.isoformat(), "jam_mulai": "09:00"})
    assert r.status_code == 400
    assert "Bentrok dengan kuliah" in r.get_json()["error"]


def test_pindah_ke_slot_kosong_mengunci_sesi(client, db, sesi):
    senin = senin_depan()
    r = client.patch(f"/api/sesi/{sesi.id}", json={"tanggal": senin.isoformat(), "jam_mulai": "13:00"})
    assert r.status_code == 200
    s = db.session.get(SesiPersiapan, sesi.id)
    assert (s.tanggal, s.jam_mulai, s.dikunci) == (senin, time(13, 0), True)


def test_centang_tidak_menyusun_ulang(client, sesi, monkeypatch):
    dipanggil = []
    monkeypatch.setattr(penjadwal, "susun_rencana", lambda *a, **k: dipanggil.append(1))
    r = client.patch(f"/api/sesi/{sesi.id}", json={"catat": {"menit": 120, "persen": None}})
    assert r.status_code == 200
    assert r.get_json()["progres"] == 100
    assert not dipanggil


def test_sesi_tidak_ditemukan(client, app):
    assert client.patch("/api/sesi/9999", json={"catat": {"menit": 60, "persen": None}}).status_code == 404


@pytest.mark.parametrize("badan", [
    {},
    {"tidur": 30},
    {"stres": 0},
    {"stres": "tinggi"},
    {"sesi_selesai": "1"},
    {"sesi_selesai": ["1"]},
    {"cerita": "x" * 1001},
])
def test_checkin_menolak_isian_tidak_valid(client, badan):
    r = client.post("/api/checkin", json=badan)
    assert r.status_code == 400
    assert "error" in r.get_json()


def test_checkin_isian_cepat_tersimpan(client):
    r = client.post("/api/checkin", json={"tidur": 6.5, "stres": 7})
    assert r.status_code == 200
    data = r.get_json()
    assert data["mode"] == "isian"
    assert data["tersimpan"] == {"tidur": 6.5, "stres": 7}
    assert data["dipindah"] == 0
    assert len(data["prakiraan"]["hari"]) == 7


def test_checkin_cerita_memakai_cadangan_regex(client):
    data = client.post("/api/checkin", json={"cerita": "semalem cuma tidur 4 jam"}).get_json()
    assert data["mode"] == "regex"
    assert data["tersimpan"]["tidur"] == 4


# ---------------------------------------------------------------------------
# Bagian 10.4: Pratinjau sesi, kapasitas khusus, dan prioritas
# ---------------------------------------------------------------------------

def test_pratinjau_sesi_tidak_mengubah_database(client, db, sesi):
    d = db.session.get(Deadline, sesi.deadline_id)
    progres_awal = d.progres
    jumlah_sesi_awal = SesiPersiapan.query.count()

    r = client.post(
        f"/api/sesi/{sesi.id}/pratinjau",
        json={"catat": {"menit": 60, "persen": 25, "cara_sisa": "gabungan"}},
    )
    assert r.status_code == 200
    body = r.get_json()
    assert "perubahan" in body and "kurang" in body

    db.session.expire_all()
    assert db.session.get(Deadline, d.id).progres == progres_awal
    assert db.session.get(SesiPersiapan, sesi.id).status == "rencana"
    assert SesiPersiapan.query.count() == jumlah_sesi_awal


@pytest.mark.parametrize("badan", [
    {"tanggal": (date.today() - timedelta(days=1)).isoformat(), "tambah_menit": 60},
    {"tanggal": date.today().isoformat(), "tambah_menit": 15},
    {"tanggal": date.today().isoformat(), "tambah_menit": 300},
    {"tanggal": date.today().isoformat(), "tambah_menit": True},
    {"tanggal": date.today().isoformat()},
])
def test_kapasitas_khusus_menolak_isian_tidak_valid(client, badan):
    r = client.post("/api/rencana/kapasitas", json=badan)
    assert r.status_code == 400
    assert "error" in r.get_json()


def test_prioritas_hanya_untuk_deadline_aktif(client, db, sesi):
    d = db.session.get(Deadline, sesi.deadline_id)
    r_ok = client.post(f"/api/deadline/{d.id}/prioritas", json={"prioritas": True})
    assert r_ok.status_code == 200
    assert r_ok.get_json()["prioritas"] is True

    d.selesai = True
    db.session.commit()
    r_err = client.post(f"/api/deadline/{d.id}/prioritas", json={"prioritas": False})
    assert r_err.status_code == 400
    assert "selesai" in r_err.get_json()["error"]



# ---------------------------------------------------------------------------
# Kegiatan non-akademik
# ---------------------------------------------------------------------------

import io  # noqa: E402

from models import Kegiatan, KegiatanBatal  # noqa: E402
from services import kegiatan as layanan_kegiatan  # noqa: E402
from tests.test_kegiatan import ICS  # noqa: E402


def _isian_rapat(**ubah):
    data = {"judul": "Rapat BEM", "kategori": "organisasi", "tingkat": "normal", "berulang": "mingguan",
            "hari": 0, "jam_mulai": "09:00", "jam_selesai": "11:00", "tempat": "Sekre"}
    data.update(ubah)
    return data


def test_crud_kegiatan(client, db, jadwal_contoh):
    # Tambah: bentrok dengan Basis Data Senin 08.00-10.00 hanya diperingatkan, tetap disimpan
    r = client.post("/api/kegiatan", json=_isian_rapat())
    assert r.status_code == 201
    data = r.get_json()
    assert data["bentrok"] == ["Bentrok dengan Basis Data, Senin 08.00–10.00"]
    assert data["pesan"].startswith("Rapat BEM ditambahkan.")
    id = data["kegiatan"]["id"]
    assert client.get("/api/kegiatan").get_json()["rutin"][0]["judul"] == "Rapat BEM"

    # Edit: jam dipindah ke malam, tidak bentrok lagi
    r = client.patch(f"/api/kegiatan/{id}", json={"jam_mulai": "19:00", "jam_selesai": "21:00"})
    assert r.status_code == 200
    assert r.get_json()["bentrok"] == []
    k = db.session.get(Kegiatan, id)
    assert (k.jam_mulai, k.judul) == (time(19, 0), "Rapat BEM")

    # Isian tidak valid ditolak
    assert client.patch(f"/api/kegiatan/{id}", json={"jam_selesai": "18:00"}).status_code == 400
    assert client.post("/api/kegiatan", json=_isian_rapat(kategori="akademik")).status_code == 400

    # Hapus
    assert client.delete(f"/api/kegiatan/{id}").status_code == 200
    assert db.session.get(Kegiatan, id) is None
    assert client.delete(f"/api/kegiatan/{id}").status_code == 404


def test_liburkan_satu_kemunculan(client, db):
    senin = senin_depan()
    id = client.post("/api/kegiatan", json=_isian_rapat()).get_json()["kegiatan"]["id"]
    r = client.post(f"/api/kegiatan/{id}/libur", json={"tanggal": senin.isoformat()})
    assert r.status_code == 200
    assert "diliburkan" in r.get_json()["pesan"]
    assert KegiatanBatal.query.filter_by(kegiatan_id=id, tanggal=senin).count() == 1
    muncul = layanan_kegiatan.kemunculan_kegiatan(DEFAULT_USER_ID, senin, senin + timedelta(days=7))
    assert [x["tanggal"] for x in muncul] == [senin + timedelta(days=7)]
    # Kegiatannya sendiri tetap ada
    assert db.session.get(Kegiatan, id) is not None

    # Bukan hari kegiatan, tanggal lewat, atau kegiatan sekali: ditolak
    assert client.post(f"/api/kegiatan/{id}/libur", json={"tanggal": (senin + timedelta(days=1)).isoformat()}).status_code == 400
    kemarin = date.today() - timedelta(days=1)
    assert client.post(f"/api/kegiatan/{id}/libur", json={"tanggal": kemarin.isoformat()}).status_code == 400
    sekali = client.post("/api/kegiatan", json=_isian_rapat(berulang="sekali", hari=None,
                                                            tanggal=senin.isoformat())).get_json()["kegiatan"]["id"]
    assert client.post(f"/api/kegiatan/{sekali}/libur", json={"tanggal": senin.isoformat()}).status_code == 400


def test_sesi_digeser_saat_kegiatan_ditambah(client, db, sesi):
    # Sesi Selasa 14.00-16.00; kegiatan baru di jam yang sama memaksa sesi pindah
    selasa = senin_depan() + timedelta(days=1)
    r = client.post("/api/kegiatan", json=_isian_rapat(berulang="sekali", hari=None, tanggal=selasa.isoformat(),
                                                       jam_mulai="13:00", jam_selesai="17:00", tingkat="berat"))
    assert r.status_code == 201
    assert r.get_json()["dipindah"] >= 1
    assert "digeser supaya tidak bentrok" in r.get_json()["pesan"]
    for s in SesiPersiapan.query.filter_by(status="rencana", tanggal=selasa):
        assert penjadwal.menit(s.jam_selesai) <= 13 * 60 or penjadwal.menit(s.jam_mulai) >= 17 * 60 + 30


def test_impor_ics_sebagai_kegiatan(client, db):
    r = client.post("/api/kegiatan/ics", data={"berkas": (io.BytesIO(ICS), "acara.ics"), "kategori": "organisasi",
                                               "tingkat": "ringan"}, content_type="multipart/form-data")
    assert r.status_code == 200
    baris = r.get_json()["kegiatan"]
    assert [b["judul"] for b in baris] == ["Rapat Himpunan", "Kontrol gigi"]
    baris[1]["kategori"] = "pribadi"  # bisa diubah per baris di pratinjau
    r = client.post("/api/kegiatan/massal", json={"kegiatan": baris})
    assert r.status_code == 201
    assert r.get_json()["jumlah"] == 2
    assert {(k.judul, k.kategori, k.tingkat, k.berulang) for k in Kegiatan.query} == {
        ("Rapat Himpunan", "organisasi", "ringan", "mingguan"), ("Kontrol gigi", "pribadi", "ringan", "sekali")}


def test_impor_ics_menolak_isian_salah(client):
    r = client.post("/api/kegiatan/ics", data={"berkas": (io.BytesIO(ICS), "acara.ics"), "kategori": "kuliah"},
                    content_type="multipart/form-data")
    assert r.status_code == 400
    assert client.post("/api/kegiatan/massal", json={"kegiatan": [{"judul": "x"}]}).status_code == 400


def test_ekstrak_kegiatan_llm_gagal(client):
    r = client.post("/api/kegiatan/ekstrak", json={"teks": "rapat BEM kamis jam 7 malam di sekre"})
    assert r.status_code == 422
    assert r.get_json()["error"] == "Belum bisa membaca teksnya, isi form di bawah ya."


def test_deadline_di_kegiatan_lewat_form(client, db):
    rabu = senin_depan() + timedelta(days=2)
    pleno = Kegiatan(user_id=DEFAULT_USER_ID, judul="Rapat pleno", kategori="organisasi", tingkat="berat",
                     berulang="sekali", tanggal=rabu, jam_mulai=time(19, 0), jam_selesai=time(22, 0))
    db.session.add(pleno)
    db.session.commit()
    form = {"judul": "Presentasi konsep acara", "jenis": "presentasi", "bobot": "2", "kategori": "organisasi",
            "tempat": "kegiatan", "kegiatan_id": str(pleno.id), "kemunculan": rabu.isoformat(), "estimasi_jam": "3"}
    # Tanggal yang bukan kemunculan kegiatan ditolak
    salah = dict(form, kemunculan=(rabu + timedelta(days=1)).isoformat())
    assert client.post("/rencana/deadline", data=salah).status_code == 400
    assert client.post("/rencana/deadline", data=form).status_code == 302
    d = Deadline.query.filter_by(judul="Presentasi konsep acara").one()
    assert (d.kategori, d.tempat, d.kegiatan_id, d.jam) == ("organisasi", "kegiatan", pleno.id, time(19, 0))

    # Agenda di kelas untuk deadline non-akademik ditolak
    kelas = dict(form, tempat="kelas", judul="Lain")
    assert client.post("/rencana/deadline", data=kelas).status_code == 400

    # Kegiatan dihapus: agendanya tetap ada sebagai tugas dikumpulkan
    client.delete(f"/api/kegiatan/{pleno.id}")
    db.session.expire_all()
    d = Deadline.query.filter_by(judul="Presentasi konsep acara").one()
    assert (d.tempat, d.kegiatan_id) == ("kumpul", None)


def test_checkin_menyarankan_kegiatan_yang_belum_tercatat(client):
    data = client.post("/api/checkin", json={"cerita": "capek banget habis rapat panitia sampai malam"}).get_json()
    assert data["saran_kegiatan"]["teks"] == "Mau tambahkan 'rapat panitia' sebagai kegiatan?"
    assert Kegiatan.query.count() == 0  # tidak dibuat diam-diam
