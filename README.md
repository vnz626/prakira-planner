<div align="center">

# Prakira

**Lihat hari beratmu sebelum datang, lalu cicil dari sekarang.**

Sistem penjadwalan belajar adaptif untuk mahasiswa: memprakirakan beban akademik 7 hari ke depan,
lalu menyusun sesi persiapan supaya tugas dan ujian tidak menumpuk.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.x-000000?logo=flask&logoColor=white)
![OR-Tools](https://img.shields.io/badge/OR--Tools-CP--SAT-4285F4?logo=google&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-regresi-F7931E?logo=scikitlearn&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-database-003B57?logo=sqlite&logoColor=white)

[Fitur](#fitur) · [Tampilan](#tampilan) · [Cara kerja](#cara-kerja) · [Memulai](#memulai) · [API](#referensi-api) · [Batasan](#batasan)

<br>

<img src="docs/screenshots/rencana.png" alt="Halaman Rencana: kartu deadline, prakiraan per hari, dan grid jadwal berisi kuliah serta sesi persiapan" width="900">

</div>

---

## Tentang

Kuliah pagi, praktikum, presentasi, dan tenggat laporan sering menumpuk di minggu yang sama. Beratnya biasanya baru terasa saat hari itu tiba, padahal tandanya sudah ada di jadwal sejak jauh hari.

Prakira bekerja dalam tiga lapisan:

| Lapisan | Yang dilakukan |
| --- | --- |
| **Melihat** | Menghitung beban tiap hari dari jadwal dan deadline, lalu menampilkannya seperti prakiraan cuaca |
| **Mencicil** | Memecah setiap deadline menjadi sesi persiapan dan menaruhnya di hari yang lebih ringan |
| **Menyesuaikan** | Mempelajari pola tidur dan stres dari check-in, lalu mengurangi kapasitas di hari yang diprediksi berat |

Prakiraan dan rencana langsung muncul begitu jadwal dan deadline diisi. Data riwayat hanya dibutuhkan untuk lapisan ketiga.

## Fitur

### Prakiraan beban 7 hari

Skor beban dihitung berbasis aturan, sehingga setiap angka bisa ditelusuri asalnya:

```text
skor = 0,6 × jam_kuliah + 0,8 × jam_persiapan + 1,0 × kuliah_pagi + 1,0 × agenda_kelas + 0,5 × tekanan_deadline
       (dibatasi 0–10)
```

| Skor | Cuaca |
| :---: | --- |
| 0 sampai 4 | Tenang |
| di atas 4 sampai 6 | Berawan |
| di atas 6 sampai 8 | Hujan |
| di atas 8 | Badai |

Setiap hari dilengkapi penyebab bebannya. Hari **Badai** dalam tiga hari ke depan memunculkan peringatan.

### Rencana persiapan otomatis

- Penyusunan memakai **Constraint Programming (Google OR-Tools CP-SAT)**, dengan metode *greedy* sebagai cadangan dan pembanding.
- Agenda di kelas (presentasi, kuis, ujian) dipilih per pertemuan mata kuliah dan persiapannya selesai paling lambat H-1. Tugas yang dikumpulkan selesai paling lambat 1 jam sebelum tenggat.
- Saran jam persiapan berasal dari patokan jenis dan bobot, lalu dikoreksi dari waktu yang benar-benar dipakai. Saat deadline ditandai selesai, aplikasi menanyakan total jam pengerjaannya (boleh dilewati).
- Sesi bisa digeser (*drag and drop*), dikunci, dan dicentang selesai. Rencana disusun ulang saat jadwal, deadline, atau pengaturan belajar berubah dan setelah sesi digeser; centang dan progres hanya menyusun ulang kalau sisa kerja berubah 30 menit atau lebih.
- Setiap deadline diberi status **Aman**, **Mepet**, atau **Kurang waktu**.

<details>
<summary><b>Aturan penjadwalan lengkap</b></summary>

<br>

| Aturan | Ketentuan |
| --- | --- |
| Ukuran sesi | 60–120 menit; 30 menit hanya untuk sisa terakhir |
| Kapasitas harian | `maks_jam_belajar − 0,5 × jam_kuliah`, minimal 0,5 jam |
| Hari diprediksi berat | Stres prediksi 7 atau lebih: kapasitas dikurangi 30% |
| Slot waktu | Di dalam jendela jam belajar, tidak menabrak kuliah (jeda 30 menit sesudahnya) |
| Jeda antar sesi | Minimal 30 menit; hanya pemindahan manual yang boleh berdempetan |
| Hari libur | Hanya diisi kalau tidak ada cara lain |
| Sesi tetap | Sesi yang dikunci atau sudah selesai tidak pernah dipindah |
| Sesi terlewat | Waktunya dikembalikan ke sisa kerja lalu dijadwalkan ulang |
| Status Mepet | Tenggat tinggal 2 hari atau kurang, atau ada sesi di hari terakhir atau hari libur |

Fungsi tujuan CP-SAT memprioritaskan semua pekerjaan masuk, kemudian meratakan beban puncak, menghindari hari Badai, menjauhkan sesi dari tenggat, dan menghindari hari yang diprediksi berstres tinggi. Rincian bobotnya ada di [`services/cpsat.py`](services/cpsat.py).

</details>

### Check-in hibrida

Geser jam tidur, pilih tingkat stres, atau cukup bercerita:

> *"udah ngerjain laporan basdat 2 jam, agak capek"*

LLM mengubah cerita menjadi data terstruktur (tidur, stres, pemicu, dan progres), lalu backend memvalidasinya. Nama tugas dicocokkan ke deadline aktif, termasuk singkatan seperti *basdat* atau *jarkom*. Kalau tidak yakin, aplikasi bertanya dulu. Saat LLM tidak tersedia, cadangan berbasis regex tetap berjalan.

### Impor jadwal kuliah

- **Sumber:** foto atau PDF KRS, teks KRS yang ditempel, file `.ics`, CSV/Excel, atau input manual.
- **Pratinjau:** hasil baca foto dan teks tampil sebagai tabel yang bisa diedit. Baris yang meragukan ditandai kuning.
- **Banyak jadwal:** setiap jadwal diberi nama, misalnya per semester. Jadwal bisa dipilih, diganti nama, dipisah, diganti isinya, atau dihapus.

### Insight personal

Tren tidur dan stres, kebiasaan menyelesaikan sesi persiapan, perbandingan perkiraan dengan waktu nyata, pemicu stres, *sweet spot* tidur, dan riwayat check-in beserta hasil analisis ceritanya.

## Tampilan

Antarmuka memakai satu tema terang dan menyesuaikan layar laptop dan ponsel. Semua gambar memakai data contoh dari `seed.py`.

| Beranda | Insight |
| :---: | :---: |
| <img src="docs/screenshots/beranda.png" alt="Beranda: kartu prakiraan hari ini atau besok, check-in, strip 7 hari, dan kegiatan" width="440"> | <img src="docs/screenshots/insight.png" alt="Insight: tren, kebiasaan persiapan, pola stres, dan pemicu" width="440"> |

Tampilan ponsel (lebar 390 px):

| Beranda | Rencana | Insight |
| :---: | :---: | :---: |
| <img src="docs/screenshots/beranda-hp.png" alt="Beranda di ponsel" width="240"> | <img src="docs/screenshots/rencana-hp.png" alt="Rencana di ponsel" width="240"> | <img src="docs/screenshots/insight-hp.png" alt="Insight di ponsel" width="240"> |

## Cara kerja

```mermaid
flowchart LR
    U([Browser]) --> F["Flask<br/>halaman dan API JSON"]
    F --> B["Skor beban<br/>berbasis aturan"]
    F --> P["Penjadwal<br/>CP-SAT / greedy"]
    F --> E["Check-in dan<br/>impor KRS"]
    E -.-> G[("Groq API")]
    B --> P
    M["Model stres personal<br/>regresi linear"] --> P
    B --> D[("SQLite")]
    P --> D
    E --> D
    D --> M
```

Prinsip rancangannya:

- **Angka dihitung oleh kode sendiri.** LLM hanya membaca teks dan foto, serta menulis kalimat tanggapan.
- **Prakiraan dan model dipisah.** Prakiraan cuaca selalu berbasis aturan. Model personal bersifat tambahan dan baru aktif setelah 10 hari check-in.
- **Hasil disimpan.** Rencana dan koefisien model disusun saat data berubah, bukan dihitung ulang di setiap halaman.

### Model stres personal

Regresi linear dengan fitur rata-rata tidur 3 hari, jam akademik, kuliah pagi, tekanan deadline, dan sentimen 3 hari sebelumnya. Evaluasi memakai pembagian waktu 80:20 dengan metrik R² dan MAE, yang bisa dilihat di halaman Insight. Model ini menggambarkan pola, bukan hubungan sebab-akibat.

### Evaluasi penjadwal

Perintah `flask bandingkan-penjadwal` menjalankan kedua metode pada masalah yang sama tanpa mengubah rencana tersimpan. Contoh hasil pada data contoh (3 deadline, rentang 15 hari):

| Metrik | Tanpa rencana | Greedy | CP-SAT |
| --- | ---: | ---: | ---: |
| Skor hari terberat (tanpa batas atas) | 10,2 | 7,0 | 7,0 |
| Jumlah hari Badai | 3 | 0 | 0 |
| Jarak rata-rata sesi terakhir ke tenggat (hari) | 1,0 | 3,0 | 3,7 |
| Waktu komputasi | – | < 1 ms | 27 ms |

"Tanpa rencana" mengandaikan semua pekerjaan dikerjakan pada H-1. Pada kasus ini CP-SAT dan greedy menghasilkan beban puncak yang sama, sedangkan CP-SAT menyelesaikan persiapan lebih awal. Hasil bergantung pada data dan tanggal saat perintah dijalankan.

## Teknologi

| Lapisan | Teknologi |
| --- | --- |
| Backend | Python, Flask, Flask-SQLAlchemy, Flask-Migrate |
| Database | SQLite |
| Optimasi | Google OR-Tools (CP-SAT) |
| Analisis | scikit-learn, pandas, NumPy, leksikon sentimen bahasa Indonesia |
| LLM | Groq API: `openai/gpt-oss-20b` (teks) dan `qwen/qwen3.8-27b` (foto); cadangan teks lewat Ollama |
| Pemrosesan file | pypdf, PyMuPDF, Pillow, icalendar, openpyxl |
| Frontend | Jinja2, CSS dengan *design token*, JavaScript tanpa framework, Bootstrap 5, Chart.js, Tabler Icons |

## Memulai

### Prasyarat

- Python 3.10 atau lebih baru (dikembangkan dengan Python 3.13)
- API key [Groq](https://console.groq.com) untuk membaca cerita dan foto KRS. Tanpa API key, check-in memakai cadangan regex, tetapi impor foto tidak tersedia.
- Koneksi internet di browser, karena Bootstrap, Chart.js, font, dan ikon dimuat dari CDN

### Instalasi

```bash
git clone https://github.com/vnz626/sksehat-student-wellbeing.git
cd sksehat-student-wellbeing
python -m venv venv
```

Aktifkan *virtual environment* di Windows (PowerShell):

```powershell
venv\Scripts\Activate.ps1
```

Atau di Linux dan macOS:

```bash
source venv/bin/activate
```

Pasang dependensi dan salin berkas konfigurasi:

```bash
pip install -r requirements.txt
cp .env.example .env        # Windows: copy .env.example .env
```

### Konfigurasi

| Variabel | Wajib | Keterangan |
| --- | :---: | --- |
| `SECRET_KEY` | Disarankan | Kunci rahasia Flask; jika kosong, dibuat acak setiap aplikasi dijalankan |
| `GROQ_API_KEY` | Untuk fitur AI | Membaca cerita check-in, teks KRS, dan foto KRS |
| `GROQ_MODEL` | Tidak | Model teks, bawaan `openai/gpt-oss-20b` |
| `GROQ_VISION_MODEL` | Tidak | Model foto, bawaan `qwen/qwen3.8-27b` (daftar model Groq dapat berubah) |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | Tidak | Cadangan LLM lokal untuk teks |
| `DATABASE_URL` | Tidak | Bawaan: `sksehat.db` di folder proyek |

Buat nilai `SECRET_KEY` dengan:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

> [!IMPORTANT]
> Berkas `.env` berisi kredensial dan tidak boleh di-commit.

### Menjalankan

```bash
flask init-db     # membuat dan memutakhirkan database
flask run         # buka http://127.0.0.1:5000
```

Untuk mencoba dengan data contoh (jadwal, deadline, dan 60 hari check-in):

```bash
python seed.py
```

> [!WARNING]
> `seed.py` menghapus jadwal, deadline, dan riwayat check-in yang sudah ada. Jalankan hanya pada database percobaan.

### Perintah pengembangan

| Perintah | Fungsi |
| --- | --- |
| `flask init-db` | Menjalankan semua migrasi dan membuat profil bawaan |
| `flask db migrate -m "keterangan"` | Membuat berkas migrasi setelah `models.py` berubah |
| `flask db upgrade` | Menerapkan migrasi ke database |
| `flask bandingkan-penjadwal` | Mencetak perbandingan greedy dan CP-SAT |
| `flask sebaran-cuaca` | Mencetak sebaran kategori cuaca 28 hari ke depan |
| `flask hitung-sentimen` | Menghitung ulang skor sentimen semua cerita |
| `flask rapikan-jadwal` | Merapikan nama matkul berhuruf kapital dan spasi ruang; tampil pratinjau dulu, lalu minta konfirmasi |

### Pengujian

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Tes di folder `tests/` memakai database SQLite di memori dan tidak memanggil LLM, jadi tidak menyentuh `sksehat.db` dan tidak butuh koneksi internet. Yang diuji: penjadwal greedy dan CP-SAT, estimasi jam, skor beban, jadwal kuliah, serta endpoint API.

Dependensi bot Telegram dipisah di `requirements-bot.txt` karena belum dipakai aplikasi web.

## Struktur proyek

```text
.
├── app.py                 # application factory dan perintah CLI
├── config.py              # konfigurasi dari .env
├── models.py              # model database
├── seed.py                # data contoh
├── migrations/            # riwayat skema database (Alembic)
├── tests/                 # unit test pytest
├── routes/
│   ├── main.py            # Beranda, Insight, riwayat check-in
│   ├── rencana.py         # jadwal dan deadline
│   ├── profil.py          # pengaturan pengguna
│   └── api.py             # endpoint JSON
├── services/
│   ├── beban.py           # skor beban dan prakiraan
│   ├── penjadwal.py       # penyusunan rencana, greedy, dan evaluasi
│   ├── cpsat.py           # model Constraint Programming
│   ├── estimasi.py        # perkiraan jam persiapan dan sisa kerja
│   ├── prediksi.py        # model stres personal
│   ├── ekstraksi.py       # pengolahan check-in
│   ├── progres.py         # pencocokan nama tugas dan progres
│   ├── impor_krs.py       # impor teks, foto, dan PDF
│   ├── jadwal.py          # jadwal bernama dan parsing file
│   ├── rencana.py         # data tampilan halaman
│   ├── insight.py         # pemicu, kebiasaan, dan sweet spot
│   ├── sentimen.py        # skor sentimen
│   ├── llm.py             # klien LLM dan prompt
│   └── waktu.py           # waktu lokal (WIB)
├── templates/             # halaman Jinja2
├── static/                # CSS dan JavaScript
└── docs/screenshots/      # gambar untuk README
```

## Referensi API

| Method | Endpoint | Fungsi |
| --- | --- | --- |
| `GET` | `/api/prakiraan` | Prakiraan 7 hari beserta komponen skor dan peringatan |
| `GET` | `/api/data?range=7\|30` | Data tren tidur dan stres |
| `GET` | `/api/insight?bulan=YYYY-MM` | Pemicu stres dan *sweet spot* tidur (`bulan` opsional) |
| `GET` | `/api/pertemuan?jadwal_id=` | Tanggal pertemuan sebuah mata kuliah |
| `GET` | `/api/estimasi?jenis=&bobot=` | Saran jam persiapan beserta asal angkanya |
| `PATCH` | `/api/sesi/<id>` | Memindah, mengunci, atau mencentang sesi |
| `POST` | `/api/checkin` | Menyimpan check-in |
| `POST` | `/api/checkin/progres` | Mengonfirmasi progres yang namanya belum pasti |
| `POST` | `/api/jadwal/parse` | Mengubah teks, foto, atau PDF KRS menjadi pratinjau |

Contoh isi permintaan `POST /api/checkin` (minimal satu isian):

```json
{ "tidur": 6.5, "stres": 7, "sesi_selesai": [12], "cerita": "udah ngerjain laporan basdat 2 jam" }
```

## Privasi

- Data disimpan di berkas SQLite pada komputer sendiri.
- Cerita check-in, teks KRS, dan foto KRS dikirim ke penyedia LLM untuk dibaca. Potong bagian foto yang memuat data pribadi bila tidak diperlukan.
- File yang diunggah diproses di memori (maksimal 10 MB) dan tidak disimpan.

## Batasan

- Berjalan dalam **mode pribadi** untuk satu pengguna: belum ada login maupun perlindungan CSRF. Jangan dipasang di server publik sebelum keduanya ditambahkan.
- Antarmuka dan masukan berbahasa Indonesia, dengan zona waktu WIB.
- Data contoh bersifat sintetis, sehingga akurasi model pada data tersebut tidak mewakili pemakaian nyata.

### Rencana pengembangan

- [ ] Penyesuaian data contoh agar mencakup riwayat sesi persiapan
- [ ] Bot Telegram untuk check-in dan pengingat

## Disclaimer

Prakira **bukan alat diagnosis medis**. Prakiraan dan saran hanya membantu mengenali pola beban dan kebiasaan pribadi. Jika stres terasa berat atau berkepanjangan, hubungi konselor kampus atau tenaga profesional.
