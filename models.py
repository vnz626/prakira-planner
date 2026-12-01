"""Model database Prakira (SQLite lewat Flask-SQLAlchemy).

Versi ini untuk satu pengguna: tabel `profil` hanya berisi satu baris (id = 1).
Tabel lain tetap menyimpan `user_id` yang menunjuk ke `profil.id`,
supaya fitur login/multi-user mudah ditambahkan nanti.
"""

import sqlite3
from datetime import time

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event
from sqlalchemy.engine import Engine

from services.waktu import sekarang as sekarang_wib

db = SQLAlchemy()


@event.listens_for(Engine, "connect")
def _aktifkan_foreign_key_sqlite(dbapi_connection, connection_record):
    # SQLite mematikan pengecekan foreign key secara default, jadi diaktifkan di sini
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

# Id profil satu-satunya di mode pribadi
DEFAULT_USER_ID = 1


class Profil(db.Model):
    __tablename__ = "profil"

    id = db.Column(db.Integer, primary_key=True)
    nama = db.Column(db.String(100), nullable=False, default="Mahasiswa")
    # Bot Telegram: satu chat per akun
    telegram_chat_id = db.Column(db.BigInteger, unique=True)  # diisi setelah bot ditautkan
    kode_tautan = db.Column(db.String(6))  # kode 6 digit dari Profil, dikirim ke bot
    kode_tautan_kedaluwarsa = db.Column(db.DateTime)  # berlaku 10 menit, sekali pakai
    # Notifikasi bot. jam_prakiraan = jam ringkasan pagi, jam_checkin = jam rangkuman malam.
    jam_checkin = db.Column(db.Time, nullable=False, default=time(21, 0))
    jam_prakiraan = db.Column(db.Time, nullable=False, default=time(6, 30))
    notif_pagi = db.Column(db.Boolean, nullable=False, default=True, server_default="1")
    notif_malam = db.Column(db.Boolean, nullable=False, default=True, server_default="1")
    notif_mingguan = db.Column(db.Boolean, nullable=False, default=True, server_default="1")
    notif_pengingat = db.Column(db.Boolean, nullable=False, default=False, server_default="0")
    menit_pengingat = db.Column(db.Integer, nullable=False, default=10, server_default="10")
    jam_tenang_mulai = db.Column(db.Time, nullable=False, default=time(22, 0), server_default="22:00:00.000000")
    jam_tenang_selesai = db.Column(db.Time, nullable=False, default=time(6, 0), server_default="06:00:00.000000")
    # Pengaturan penjadwal sesi persiapan
    maks_jam_belajar = db.Column(db.Float, nullable=False, default=4.0, server_default="4.0")
    jam_darurat = db.Column(db.Float, nullable=False, default=2.0, server_default="2.0")
    jam_belajar_mulai = db.Column(db.Time, nullable=False, default=time(8, 0), server_default="08:00:00.000000")
    jam_belajar_selesai = db.Column(db.Time, nullable=False, default=time(22, 0), server_default="22:00:00.000000")
    hari_libur = db.Column(db.String(20), nullable=False, default="6", server_default="6")  # 0 = Senin
    rencana_disusun = db.Column(db.Date)  # penanda susun ulang sekali sehari
    jadwal_aktif = db.Column(db.String(60))  # nama jadwal kuliah yang dipakai ("" = tanpa nama)
    # Jam per hari untuk kuliah, kegiatan, dan belajar (di luar tidur, makan, perjalanan); penyebut persen beban
    jam_aktif = db.Column(db.Float, nullable=False, default=12.0, server_default="12.0")

    def daftar_libur(self):
        return {int(x) for x in (self.hari_libur or "").split(",") if x.strip().isdigit()}

    def __repr__(self):
        return f"<Profil {self.id} {self.nama}>"


class CatatanHarian(db.Model):
    __tablename__ = "catatan_harian"
    # Satu user hanya punya satu baris per tanggal
    __table_args__ = (
        db.UniqueConstraint("user_id", "tanggal", name="uq_catatan_user_tanggal"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("profil.id"), nullable=False, index=True)
    tanggal = db.Column(db.Date, nullable=False)
    tidur = db.Column(db.Float)  # jam, boleh kosong
    olahraga = db.Column(db.Integer, nullable=False, default=0)  # tidak dipakai lagi; data lama disimpan
    stres = db.Column(db.Integer)  # skala 1-10, boleh kosong
    cerita = db.Column(db.Text)  # gabungan cerita hari itu
    sentimen = db.Column(db.Float)  # skor -1 sampai 1
    pemicu = db.Column(db.String(200))  # daftar pemicu, dipisah koma
    updated_at = db.Column(
        db.DateTime, nullable=False, default=sekarang_wib, onupdate=sekarang_wib
    )

    def __repr__(self):
        return f"<CatatanHarian {self.tanggal} stres={self.stres}>"


class ChatHistory(db.Model):
    __tablename__ = "chat_history"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("profil.id"), nullable=False, index=True)
    pesan = db.Column(db.Text, nullable=False)  # kalimat dari user
    balasan = db.Column(db.Text)  # balasan bot
    jenis = db.Column(db.String(20))  # catat, tanya, saran, atau ngobrol
    sumber = db.Column(db.String(10), nullable=False, default="web")  # web atau telegram
    waktu = db.Column(db.DateTime, nullable=False, default=sekarang_wib)

    def __repr__(self):
        return f"<ChatHistory {self.id} {self.sumber}/{self.jenis}>"


class Deadline(db.Model):
    __tablename__ = "deadline"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("profil.id"), nullable=False, index=True)
    judul = db.Column(db.String(150), nullable=False)  # misalnya "UTS Basis Data"
    singkatan = db.Column(db.String(30))  # nama singkat opsional, misalnya "Presentasi AI"
    tanggal = db.Column(db.Date, nullable=False)
    bobot = db.Column(db.Integer, nullable=False, default=2)  # 1 ringan, 2 sedang, 3 berat
    selesai = db.Column(db.Boolean, nullable=False, default=False)
    jenis = db.Column(db.String(20), nullable=False, default="tugas", server_default="tugas")
    tempat = db.Column(db.String(10), nullable=False, default="kumpul", server_default="kumpul")  # kelas/kumpul/kegiatan
    # akademik, atau kategori kegiatan (organisasi/kerja/ukm/pribadi) untuk deadline non-akademik
    kategori = db.Column(db.String(20), nullable=False, default="akademik", server_default="akademik")
    kegiatan_id = db.Column(db.Integer, db.ForeignKey("kegiatan.id", ondelete="SET NULL",
                                                      name="fk_deadline_kegiatan"))
    jadwal_id = db.Column(db.Integer, db.ForeignKey("jadwal_kuliah.id", ondelete="SET NULL",
                                                    name="fk_deadline_jadwal"))
    jam = db.Column(db.Time)  # jam tenggat (kelas: jam mulai kuliah)
    estimasi_jam = db.Column(db.Float, nullable=False, default=6.0, server_default="6.0")
    progres = db.Column(db.Integer, nullable=False, default=0, server_default="0")  # 0-100
    jam_nyata = db.Column(db.Float)  # total jam pengerjaan menurut pengguna saat ditandai selesai
    cara_sisa = db.Column(db.String(10), nullable=False, default="gabungan", server_default="gabungan")
    prioritas = db.Column(db.Boolean, nullable=False, default=False, server_default="0")

    jadwal = db.relationship("JadwalKuliah")
    kegiatan = db.relationship("Kegiatan")
    sesi = db.relationship("SesiPersiapan", back_populates="deadline",
                           cascade="all, delete-orphan", passive_deletes=True)

    def __repr__(self):
        return f"<Deadline {self.judul} {self.tanggal}>"


class SesiPersiapan(db.Model):
    """Satu blok waktu untuk mencicil sebuah deadline."""

    __tablename__ = "sesi_persiapan"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("profil.id"), nullable=False, index=True)
    deadline_id = db.Column(db.Integer, db.ForeignKey("deadline.id", ondelete="CASCADE"),
                            nullable=False, index=True)
    tanggal = db.Column(db.Date, nullable=False, index=True)
    jam_mulai = db.Column(db.Time, nullable=False)
    jam_selesai = db.Column(db.Time, nullable=False)
    status = db.Column(db.String(10), nullable=False, default="rencana")  # rencana/selesai/terlewat
    dikunci = db.Column(db.Boolean, nullable=False, default=False)  # tidak dipindah penjadwal
    menit_realisasi = db.Column(db.Integer)  # diisi saat dicatat selesai
    progres_sebelum = db.Column(db.Integer)  # progres deadline sebelum sesi dicatat
    progres_sesudah = db.Column(db.Integer)  # progres deadline sesudah sesi dicatat
    menyelesaikan = db.Column(db.Boolean, nullable=False, default=False, server_default="0")
    dicatat_pada = db.Column(db.DateTime)  # waktu pencatatan (WIB)
    target_progres = db.Column(db.Integer)  # target progres kumulatif saat sesi ini selesai

    deadline = db.relationship("Deadline", back_populates="sesi")

    @property
    def menit(self):
        """Durasi rencana dalam menit."""
        return (self.jam_selesai.hour * 60 + self.jam_selesai.minute
                - self.jam_mulai.hour * 60 - self.jam_mulai.minute)

    def __repr__(self):
        return f"<SesiPersiapan {self.deadline_id} {self.tanggal} {self.jam_mulai} {self.status}>"


class JadwalKuliah(db.Model):
    __tablename__ = "jadwal_kuliah"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("profil.id"), nullable=False, index=True)
    matkul = db.Column(db.String(150), nullable=False)
    hari = db.Column(db.Integer, nullable=False)  # 0 = Senin sampai 5 = Sabtu
    jam_mulai = db.Column(db.Time, nullable=False)
    jam_selesai = db.Column(db.Time, nullable=False)
    ruang = db.Column(db.String(50))  # opsional
    # Nama jadwal, misalnya "Ganjil 2026/2027". Baris dengan nama sama membentuk satu jadwal.
    semester = db.Column(db.String(20))

    def __repr__(self):
        return f"<JadwalKuliah {self.matkul} hari={self.hari}>"


class ModelPersonal(db.Model):
    """Koefisien model stres personal, supaya tidak dilatih ulang di setiap request."""

    __tablename__ = "model_personal"

    user_id = db.Column(db.Integer, db.ForeignKey("profil.id"), primary_key=True)
    versi = db.Column(db.String(120), nullable=False)  # penanda versi data latih
    data = db.Column(db.Text, nullable=False)  # JSON: koefisien, rata-rata fitur, evaluasi
    dilatih_pada = db.Column(db.DateTime, nullable=False, default=sekarang_wib)


class KapasitasKhusus(db.Model):
    """Penambahan jam belajar atau pembukaan hari libur untuk satu tanggal tertentu."""

    __tablename__ = "kapasitas_khusus"
    __table_args__ = (
        db.UniqueConstraint("user_id", "tanggal", name="uq_kapasitas_user_tanggal"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("profil.id"), nullable=False, index=True)
    tanggal = db.Column(db.Date, nullable=False)
    tambah_menit = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    buka_libur = db.Column(db.Boolean, nullable=False, default=False, server_default="0")

    def __repr__(self):
        return f"<KapasitasKhusus {self.tanggal} +{self.tambah_menit}m libur={self.buka_libur}>"


class Kegiatan(db.Model):
    """Kegiatan non-akademik (organisasi, kerja, UKM/hobi, pribadi), sekali atau mingguan.

    Dicatat sebagai masukan prakiraan beban dan penyusunan sesi persiapan, bukan kalender umum.
    """

    __tablename__ = "kegiatan"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("profil.id"), nullable=False, index=True)
    judul = db.Column(db.String(120), nullable=False)
    kategori = db.Column(db.String(20), nullable=False)  # organisasi/kerja/ukm/pribadi
    tingkat = db.Column(db.String(12), nullable=False, default="normal", server_default="normal")
    tempat = db.Column(db.String(120))
    berulang = db.Column(db.String(10), nullable=False, default="sekali", server_default="sekali")  # sekali/mingguan
    tanggal = db.Column(db.Date)  # wajib untuk "sekali"
    hari = db.Column(db.Integer)  # 0 = Senin ... 6 = Minggu, wajib untuk "mingguan"
    berlaku_mulai = db.Column(db.Date)
    berlaku_sampai = db.Column(db.Date)  # kosong = tanpa batas
    jam_mulai = db.Column(db.Time, nullable=False)
    jam_selesai = db.Column(db.Time, nullable=False)
    catatan = db.Column(db.Text)
    dibuat = db.Column(db.DateTime, nullable=False, default=sekarang_wib)
    diubah = db.Column(db.DateTime, nullable=False, default=sekarang_wib, onupdate=sekarang_wib)

    batal = db.relationship("KegiatanBatal", back_populates="kegiatan",
                            cascade="all, delete-orphan", passive_deletes=True)

    def __repr__(self):
        return f"<Kegiatan {self.judul} {self.berulang}>"


class KegiatanBatal(db.Model):
    """Satu kemunculan kegiatan mingguan yang diliburkan ("rapat minggu ini libur")."""

    __tablename__ = "kegiatan_batal"
    __table_args__ = (
        db.UniqueConstraint("kegiatan_id", "tanggal", name="uq_kegiatan_batal"),
    )

    id = db.Column(db.Integer, primary_key=True)
    kegiatan_id = db.Column(db.Integer, db.ForeignKey("kegiatan.id", ondelete="CASCADE"),
                            nullable=False, index=True)
    tanggal = db.Column(db.Date, nullable=False)

    kegiatan = db.relationship("Kegiatan", back_populates="batal")


class PercobaanTautan(db.Model):
    """Jumlah kode tautan yang salah per chat Telegram, untuk membatasi tebakan kode."""

    __tablename__ = "percobaan_tautan"

    chat_id = db.Column(db.BigInteger, primary_key=True)
    jumlah = db.Column(db.Integer, nullable=False, default=0)
    sejak = db.Column(db.DateTime, nullable=False, default=sekarang_wib)


class NotifikasiTerkirim(db.Model):
    """Penanda notifikasi bot yang sudah dikirim, supaya tidak dobel walau bot di-restart.

    Kunci: "pagi:2026-12-02", "malam:2026-12-02", "mingguan:2026-12-06", "pengingat:sesi-42".
    """

    __tablename__ = "notifikasi_terkirim"
    __table_args__ = (db.UniqueConstraint("user_id", "kunci", name="uq_notifikasi_user_kunci"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("profil.id"), nullable=False, index=True)
    kunci = db.Column(db.String(80), nullable=False)
    jenis = db.Column(db.String(20), nullable=False)
    dikirim_pada = db.Column(db.DateTime, nullable=False, default=sekarang_wib)


class DrafBot(db.Model):
    """Teks bebas dari bot yang menunggu konfirmasi pengguna (kedaluwarsa 15 menit).

    status: menunggu -> tersimpan | batal. Bot tidak menyimpan teksnya; tombol hanya membawa id draf.
    """

    __tablename__ = "draf_bot"
    # Id tidak boleh dipakai ulang setelah draf kedaluwarsa dihapus: tombol lama membawa id draf
    __table_args__ = {"sqlite_autoincrement": True}

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("profil.id"), nullable=False, index=True)
    jenis = db.Column(db.String(10))  # kegiatan / deadline / cerita; kosong sampai pengguna memilih
    teks = db.Column(db.Text, nullable=False)
    data = db.Column(db.JSON)  # isian hasil ekstraksi
    status = db.Column(db.String(10), nullable=False, default="menunggu", server_default="menunggu")
    dibuat = db.Column(db.DateTime, nullable=False, default=sekarang_wib)
    kedaluwarsa = db.Column(db.DateTime, nullable=False)

    def __repr__(self):
        return f"<DrafBot {self.id} {self.jenis} {self.status}>"
