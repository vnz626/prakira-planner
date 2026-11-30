<div align="center">

# <span style="color:#378ADD">Pra</span>kira

**Lihat hari beratmu sebelum datang, lalu cicil dari sekarang.**

Web app Flask untuk mahasiswa yang membaca jadwal kuliah dan deadline,
menampilkan beban 7 hari ke depan layaknya prakiraan cuaca, lalu menyusun sesi persiapan.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.x-000000?logo=flask&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-ML-F7931E?logo=scikitlearn&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-database-003B57?logo=sqlite&logoColor=white)

</div>

---

## Tentang

Kuliah pagi, praktikum, presentasi, dan tenggat laporan sering menumpuk di minggu yang sama. Biasanya beratnya baru terasa saat hari itu tiba, padahal tanda-tandanya sudah terlihat di jadwal sejak jauh hari.

**Prakira** melihat ke depan. Dari jadwal kuliah dan daftar deadline, Prakira menghitung beban setiap hari, menampilkannya sebagai cuaca, dan menjelaskan penyebabnya, supaya pekerjaan bisa dicicil sebelum hari berat datang. Check-in harian (tidur, stres, dan cerita singkat) melengkapi gambaran itu dengan pola pribadi.

## Fitur Utama

### ⛅ Prakiraan beban 7 hari
Skor beban harian dihitung **berbasis aturan**, sehingga prakiraan langsung muncul begitu jadwal dan deadline diisi, tanpa perlu data historis:

```
skor = jam_kuliah + jam_persiapan + 1,0 × kuliah_pagi + 1,0 × agenda_kelas + 0,5 × tekanan_deadline
       (dibatasi 0–10)
```

| Skor | Cuaca |
| --- | --- |
| ≤ 4 | ☀️ Tenang |
| ≤ 6 | ⛅ Berawan |
| ≤ 8 | 🌧️ Hujan |
| > 8 | ⛈️ Badai |

Setiap hari dilengkapi alasan singkat dari dua komponen terbesar, misalnya *"kuliah 7 jam + H-1 UTS Basis Data"*. Hari ⛈️ dalam tiga hari ke depan memunculkan peringatan di Beranda.

### 🗓️ Rencana persiapan
Setiap deadline dipecah menjadi sesi 60–120 menit dan ditaruh otomatis dengan **Constraint Programming (Google OR-Tools CP-SAT)**: semua kerja harus masuk, beban puncak diratakan, hari Badai dan hari yang menempel tenggat dihindari. Metode *greedy* menjadi cadangan dan pembanding (`flask bandingkan-penjadwal`).

Aturan yang berlaku:

- Agenda **di kelas** (presentasi, kuis, ujian) dipilih per pertemuan mata kuliah; persiapannya selesai paling lambat H-1. Tugas **dikumpulkan** selesai paling lambat 1 jam sebelum tenggat.
- Kapasitas harian = maksimal jam belajar − 0,5 × jam kuliah (minimal 0,5 jam). Sesi tidak menabrak kuliah (jeda 30 menit), tetap di jendela jam belajar, dan tidak mengisi hari libur kecuali terpaksa.
- Status deadline: **Aman**, **Mepet** (H-2 atau kurang, atau sesi menempel di hari terakhir/hari libur), **Kurang waktu**.
- Estimasi jam: patokan jenis × bobot, bisa disesuaikan, lalu dikoreksi dari waktu nyata (butuh minimal 2 deadline selesai sejenis).
- Sesi bisa digeser (drag & drop atau menu *Pindahkan ke…*), dikunci, dan dicentang selesai. Rencana disusun ulang saat data berubah dan sekali sehari untuk sesi yang terlewat.
- Kuliah yang sudah lewat ditandai arsir zebra.

### ✍️ Check-in hibrida
Geser jam tidur, pilih stres 1–10, dan/atau bercerita, misalnya *"udah ngerjain laporan basdat 2 jam"*. LLM mengekstrak tidur, stres, pemicu, dan progres deadline; backend memvalidasinya. Nama tugas dicocokkan ke deadline aktif (termasuk singkatan seperti *basdat*); kalau tidak yakin, aplikasi bertanya dulu. Saat LLM tidak tersedia, cadangan regex tetap berjalan.

### 📅 Impor jadwal kuliah
Jadwal disimpan dengan **nama** (misalnya per semester). Saat impor, pilih jadwal baru, tambah ke jadwal lama, atau ganti isinya; di Rencana, pilih jadwal yang dipakai, ganti namanya, pisahkan mata kuliah yang tercampur, atau hapus.

Dari foto atau PDF KRS, teks KRS yang ditempel, file `.ics`, CSV/Excel, atau input manual. Hasil baca foto dan teks tampil sebagai tabel yang bisa diedit; baris meragukan ditandai kuning. File diproses di memori (maksimal 10 MB) dan tidak disimpan. Foto dan teks dikirim ke Groq untuk dibaca.

### 🔍 Insight personal
- **Tren, riwayat check-in, dan kebiasaan persiapan:** grafik tidur dan stres, hasil analisis cerita per hari, persentase sesi selesai, perkiraan vs waktu nyata.
- **Model stres personal:** regresi linear dari check-in (aktif setelah 10 hari, evaluasi 80:20 dengan R² dan MAE). Dipakai untuk menurunkan kapasitas 30% dan memberi penalti pada hari yang diprediksi berat. Koefisien disimpan dan dilatih ulang hanya saat data berubah.
- **Pemicu stres:** kategori pemicu akademik dari cerita check-in beserta porsi dan rata-rata stresnya.
- **Sweet Spot tidur:** regresi kuadrat untuk menemukan lama tidur dengan stres terendah bagi masing-masing pengguna.

## Cara Kerja

```
 Browser ──► Flask (routes) ──┬── services/  beban, penjadwal, ekstraksi,
                              │              jadwal, insight, llm, ...
                              └── SQLite via SQLAlchemy (skema dikelola Flask-Migrate)
                                             │
                                             └── Groq API (gpt-oss-20b)
```

- **Semua angka dihitung oleh kode sendiri.** LLM hanya dipakai untuk membaca teks (cerita check-in, teks KRS) dan menyusun kalimat.
- Hasil prakiraan dan insight dihitung ulang dari data terbaru setiap kali halaman dibuka.

## Tech Stack

| Lapisan | Teknologi |
| --- | --- |
| Backend | Python 3, Flask, Flask-SQLAlchemy, Flask-Migrate |
| Database | SQLite |
| Optimasi | Google OR-Tools (CP-SAT) |
| Analisis | scikit-learn (LinearRegression), pandas, NumPy |
| Sentimen | Leksikon bahasa Indonesia |
| LLM | Groq API, `openai/gpt-oss-20b` (OpenAI-compatible, dapat diganti via `GROQ_MODEL`); cadangan lokal Ollama |
| Frontend | Jinja2, Bootstrap 5, JavaScript (fetch), Tabler Icons |
| Visualisasi | Chart.js |

## Memulai

### Prasyarat

- Python 3.10+
- API key [Groq](https://console.groq.com)

### Instalasi

```bash
git clone <url-repo> prakira
cd prakira

python -m venv venv
# Windows (PowerShell)
venv\Scripts\Activate.ps1
# Linux / macOS
source venv/bin/activate

pip install -r requirements.txt
```

### Konfigurasi

Salin `.env.example` menjadi `.env`, lalu isi nilainya:

```bash
cp .env.example .env        # Windows: copy .env.example .env
```

| Variabel | Keterangan |
| --- | --- |
| `SECRET_KEY` | Kunci rahasia Flask. Buat dengan `python -c "import secrets; print(secrets.token_hex(32))"` |
| `GROQ_API_KEY` | API key Groq untuk membaca cerita check-in dan teks KRS |
| `GROQ_MODEL` | Opsional, default `openai/gpt-oss-20b` |
| `GROQ_VISION_MODEL` | Opsional, model pembaca foto KRS, default `qwen/qwen3.8-27b` (daftar model Groq sering berganti) |

> `.env` berisi kredensial dan tidak boleh di-commit.

### Menjalankan

```bash
flask init-db        # menjalankan migrasi dan membuat profil default
python seed.py       # opsional, MENGHAPUS data lama: jadwal contoh, 60 hari catatan, 7 deadline
flask run            # http://127.0.0.1:5000
flask bandingkan-penjadwal   # tabel greedy vs CP-SAT dari data saat ini (tidak mengubah rencana)
```

### Migrasi database

Skema database dikelola dengan Flask-Migrate (Alembic). Setelah mengubah `models.py`:

```bash
flask db migrate -m "keterangan perubahan"   # membuat file migrasi baru
flask db upgrade                             # menerapkan migrasi ke database
```

## Halaman

| Menu | URL | Isi |
| --- | --- | --- |
| Beranda | `/` | Check-in, peringatan, prakiraan 7 hari, kuliah dan checklist sesi hari ini |
| Rencana | `/rencana` | Deadline, jadwal, dan sesi persiapan dalam grid Minggu/Hari; impor jadwal |
| Insight | `/insight` | Tren, kebiasaan persiapan, pola stres, pemicu, Sweet Spot tidur, riwayat check-in |
| Profil | `/profil` | Nama, jam belajar (maksimal per hari, jendela, hari libur), jam pengingat, tema |

## Struktur Project

```
prakira/
├── app.py                 # inisialisasi Flask, Flask-Migrate, perintah CLI
├── config.py              # baca .env
├── models.py              # Profil, CatatanHarian, JadwalKuliah, Deadline, SesiPersiapan, ChatHistory, ModelPersonal
├── seed.py                # jadwal contoh + data dummy 60 hari + deadline + sesi
├── migrations/            # riwayat skema database (Alembic)
├── routes/
│   ├── main.py            # beranda, insight, riwayat check-in
│   ├── rencana.py         # jadwal dan deadline
│   ├── profil.py          # profil
│   └── api.py             # endpoint JSON /api/*
├── services/
│   ├── beban.py           # skor beban harian dan prakiraan cuaca
│   ├── penjadwal.py       # penyusun sesi persiapan, greedy, perbandingan, pindah dan centang sesi
│   ├── cpsat.py           # model CP-SAT
│   ├── estimasi.py        # perkiraan jam persiapan dan sisa kerja
│   ├── rencana.py         # data tampilan Rencana
│   ├── ekstraksi.py       # check-in: ekstraksi cerita, validasi, cadangan regex
│   ├── progres.py         # pencocokan nama tugas dan pencatatan progres
│   ├── impor_krs.py       # impor teks, foto, dan PDF KRS
│   ├── waktu.py           # waktu lokal (WIB)
│   ├── llm.py             # klien Groq (OpenAI-compatible) dan prompt
│   ├── jadwal.py          # parsing KRS/.ics/CSV, hitung jam kuliah per tanggal
│   ├── sentimen.py        # skor sentimen cerita
│   ├── prediksi.py        # model stres personal (regresi linear, koefisien tersimpan)
│   └── insight.py         # pemicu, Sweet Spot tidur, rekomendasi, data Beranda
├── templates/
└── static/
    ├── css/style.css
    └── js/ (dashboard.js, rencana.js, impor.js, insight.js, tema.js, ui.js)
```

## Referensi API

| Endpoint | Method | Deskripsi |
| --- | --- | --- |
| `/api/checkin` | POST | Check-in: `{"tidur": 6, "stres": 7, "sesi_selesai": [12], "cerita": "..."}` (minimal satu) |
| `/api/checkin/progres` | POST | Konfirmasi progres yang ragu: `{"deadline_id": 3, "menit": 120}` |
| `/api/sesi/<id>` | PATCH | Pindah (`tanggal`, `jam_mulai`), kunci (`dikunci`), atau centang (`selesai`) sesi |
| `/api/pertemuan?jadwal_id=` | GET | Daftar tanggal pertemuan sebuah mata kuliah |
| `/api/estimasi?jenis=&bobot=` | GET | Saran jam persiapan beserta asal angkanya |
| `/api/prakiraan` | GET | Prakiraan beban 7 hari beserta komponen skor dan peringatan |
| `/api/data?range=7\|30` | GET | Data tren |
| `/api/insight` | GET | Statistik pemicu (`?bulan=YYYY-MM` opsional) dan Sweet Spot tidur |
| `/api/jadwal/parse` | POST | Teks (JSON) atau foto/PDF (`multipart`, field `berkas`) menjadi pratinjau jadwal |

## Catatan

- Versi ini berjalan dalam **mode pribadi** untuk satu pengguna, tanpa login. Skema database tetap menyimpan `user_id` sehingga dukungan multi-pengguna dapat ditambahkan.
- Antarmuka dan input menggunakan bahasa Indonesia; skala stres 1–10.

## Disclaimer

Prakira **bukan alat diagnosis medis**. Prakiraan dan saran hanya membantu mengenali pola beban dan kebiasaan pribadi. Jika stres terasa berat atau berkepanjangan, hubungi konselor kampus atau tenaga profesional.
