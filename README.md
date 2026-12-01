<div align="center">

# Prakira

**Lihat minggu beratmu sebelum datang.**

Manajemen beban kerja mahasiswa: kuliah, tugas, organisasi, kerja, dan kegiatan lain dalam satu rencana.
Prakira memprakirakan beban tiap hari dalam jam, lalu menyusun sesi persiapan otomatis di sela semuanya.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.x-000000?logo=flask&logoColor=white)
![OR-Tools](https://img.shields.io/badge/OR--Tools-CP--SAT-4285F4?logo=google&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-regresi-F7931E?logo=scikitlearn&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-database-003B57?logo=sqlite&logoColor=white)
![Telegram](https://img.shields.io/badge/Telegram-bot-26A5E4?logo=telegram&logoColor=white)

[Fitur](#fitur) · [Bot Telegram](#bot-telegram) · [Tampilan](#tampilan) · [Cara kerja](#cara-kerja) · [Memulai](#memulai) · [API](#referensi-api) · [Batasan](#batasan)

<br>

<img src="Screenshots/aplikasi-web/04-rencana-minggu.png" alt="Halaman Rencana: panel deadline, label beban dan batang jam per hari, serta grid berisi kuliah, kegiatan, dan sesi persiapan berwarna kategori" width="900">

</div>

---

## Tentang

Kuliah, praktikum, rapat organisasi, shift kerja, dan tenggat laporan sering menumpuk di minggu yang sama. Beratnya biasanya baru terasa saat hari itu tiba, padahal tandanya sudah ada di jadwal sejak jauh hari.

Prakira bukan kalender umum. Kegiatan dicatat sebagai **masukan** untuk dua hal yang menjadi pembedanya: **prakiraan beban** dan **penyusunan sesi persiapan otomatis**. Kerjanya dalam tiga lapisan:

| Lapisan | Yang dilakukan |
| --- | --- |
| **Melihat** | Menghitung jam terisi tiap hari per kategori (kuliah, organisasi, kerja, UKM/hobi, pribadi, persiapan) dan memberi label Longgar, Normal, Padat, atau Penuh |
| **Mencicil** | Memecah setiap deadline, akademik maupun non-akademik, menjadi sesi persiapan di sela kuliah dan kegiatan |
| **Menyesuaikan** | Mempelajari pola tidur, stres, dan jam kegiatan dari check-in, lalu mengurangi kapasitas di hari yang diprediksi berat |

Prakiraan dan rencana langsung muncul begitu jadwal, kegiatan, dan deadline diisi. Data riwayat hanya dibutuhkan untuk lapisan ketiga.

Selain lewat web, Prakira bisa dipakai dari **Telegram**: melihat beban hari ini, mencatat sesi persiapan dengan satu ketukan, check-in, menambah kegiatan atau deadline dari kalimat biasa, serta menerima ringkasan pagi dan rangkuman malam.

## Fitur

### Prakiraan beban dalam jam

Beban harian dihitung berbasis aturan, sehingga setiap angka bisa ditelusuri asalnya:

```text
jam_efektif = jam kuliah + Σ (jam kegiatan × faktor tingkat) + jam sesi persiapan
jam_setara  = kuliah/kegiatan pagi (+1) + agenda hari itu (+0,75 × bobot)
              + tenggat kumpul hari itu (+0,5 × bobot) + tekanan deadline 1–7 hari (maks. +1,5)
persen      = (jam_efektif + jam_setara) / jam aktif × 100        (jam aktif bawaan 12, diatur di Profil)
```

| Tingkat kegiatan | Faktor | | Persen | Label |
| --- | :---: | --- | :---: | --- |
| Berat (shift kerja, hari H acara) | 1,2 | | 0–40 | Longgar |
| Normal (rapat biasa) | 1,0 | | 41–65 | Normal |
| Ringan (kumpul singkat) | 0,6 | | 66–85 | Padat |
| Memulihkan (olahraga, hobi) | 0 | | di atas 85 | Penuh |

Beban tampil sebagai **batang bertumpuk per kategori** dengan urutan dan warna yang sama di Beranda, Rencana, dan Insight, lengkap dengan alasannya (*"kuliah 5 jam + rapat BEM 2 jam · + kuliah pagi"*). Hari **Penuh** dalam tiga hari ke depan memunculkan peringatan. Kalibrasinya bisa diperiksa dengan `flask sebaran-beban`.

### Kegiatan non-akademik

- Kategori tetap: **Organisasi**, **Kerja**, **UKM/hobi**, dan **Pribadi**, masing-masing dengan tingkat beban.
- Sekali atau **tiap minggu** (dengan tanggal berlaku). Satu kemunculan bisa diliburkan tanpa menghapus kegiatannya.
- Ditambah lewat form, **ketik cepat** (*"rapat BEM kamis jam 7 malam di sekre"* diisikan ke form oleh LLM, lalu diperiksa pengguna), atau impor `.ics`.
- Bentrok dengan kuliah atau kegiatan lain hanya diperingatkan. Sesi persiapan yang bertabrakan digeser otomatis.
- Deadline non-akademik (proposal, LPJ, presentasi di rapat pleno) disusun persis seperti deadline akademik.

### Rencana persiapan otomatis

- Penyusunan memakai **Constraint Programming (Google OR-Tools CP-SAT)**, dengan metode *greedy* sebagai cadangan dan pembanding.
- Agenda di kelas atau di kegiatan (presentasi, kuis, ujian) dipilih per pertemuan atau kemunculan kegiatan, dan persiapannya selesai paling lambat H-1. Tugas yang dikumpulkan selesai paling lambat 1 jam sebelum tenggat.
- Saran jam persiapan berasal dari patokan jenis dan bobot, lalu dikoreksi dari waktu yang benar-benar dipakai. Saat deadline ditandai selesai, aplikasi menanyakan total jam pengerjaannya (boleh dilewati).
- Sesi bisa digeser (*drag and drop*), dikunci, dan dicentang selesai. Rencana disusun ulang saat jadwal, deadline, atau pengaturan belajar berubah dan setelah sesi digeser; centang dan progres hanya menyusun ulang kalau sisa kerja berubah 30 menit atau lebih.
- Setiap deadline diberi status **Aman**, **Mepet**, atau **Kurang waktu**.

<details>
<summary><b>Aturan penjadwalan lengkap</b></summary>

<br>

| Aturan | Ketentuan |
| --- | --- |
| Ukuran sesi | 60–120 menit; 30 menit hanya untuk sisa terakhir |
| Kapasitas harian | `maks_jam_belajar − 0,5 × (jam_kuliah + jam kegiatan efektif)`, minimal 0,5 jam |
| Hari diprediksi berat | Stres prediksi 7 atau lebih: kapasitas dikurangi 30% |
| Slot waktu | Di dalam jendela jam belajar, tidak menabrak kuliah maupun kegiatan (jeda 30 menit sesudahnya, 15 menit untuk kegiatan memulihkan) |
| Jeda antar sesi | Minimal 30 menit; hanya pemindahan manual yang boleh berdempetan |
| Hari libur | Hanya diisi kalau tidak ada cara lain |
| Sesi tetap | Sesi yang dikunci atau sudah selesai tidak pernah dipindah |
| Sesi terlewat | Waktunya dikembalikan ke sisa kerja lalu dijadwalkan ulang |
| Status Mepet | Tenggat tinggal 2 hari atau kurang, atau ada sesi di hari terakhir atau hari libur |

Fungsi tujuan CP-SAT memprioritaskan semua pekerjaan masuk, kemudian meratakan beban puncak, menghindari hari Penuh (di atas 85%), menjauhkan sesi dari tenggat, dan menghindari hari yang diprediksi berstres tinggi. Rincian bobotnya ada di [`services/cpsat.py`](services/cpsat.py).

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

**Komposisi minggu** (jam terisi per kategori 4 minggu terakhir beserta perbandingan dengan minggu lalu), tren tidur dan stres, kebiasaan menyelesaikan sesi persiapan, perbandingan perkiraan dengan waktu nyata, pemicu stres, *sweet spot* tidur, dan riwayat check-in beserta hasil analisis ceritanya.

### Bot Telegram

Bot adalah pendamping web, bukan pengganti. Semua data dan perhitungan tetap di server Flask; bot hanya menampilkan hasil dan meneruskan aksi. Bot berjalan sebagai proses terpisah (`python -m bot`) dan memanggil API Flask dengan rahasia bersama.

| Kelompok | Yang bisa dilakukan |
| --- | --- |
| Melihat | Beban dan isi hari ini atau besok, 7 hari ke depan, deadline terdekat, dan waktu kosong |
| Mencatat | Sesi persiapan sekaligus (*Semua sesuai rencana*) atau satu per satu dengan durasi dan progres, check-in tidur dan stres, serta cerita |
| Menambah | Kegiatan atau deadline dari kalimat biasa. Teks selalu ditanya jenisnya, dibaca LLM, dan baru disimpan setelah tombol **Simpan** ditekan |
| Notifikasi | Ringkasan pagi, rangkuman malam, ringkasan mingguan (Minggu 19.00), dan pengingat sebelum sesi (opsional). Paling banyak 3 notifikasi di hari biasa, dan jam tenang dihormati |
| Pengaturan | Jam ringkasan pagi dan rangkuman malam, serta nyala/mati tiap jenis notifikasi |

<details>
<summary><b>Daftar perintah</b></summary>

<br>

| Perintah | Fungsi |
| --- | --- |
| `/start` | Mulai dan menautkan akun dengan kode 6 digit dari halaman Profil |
| `/hariini`, `/besok` | Label beban, batang jam, dan isi hari |
| `/minggu` | Beban 7 hari ke depan |
| `/deadline` | Deadline aktif terdekat beserta statusnya |
| `/luang` | Waktu kosong: `/luang`, `/luang besok`, `/luang kamis`, `/luang minggu` |
| `/catat` | Catat sesi persiapan yang belum dicatat |
| `/checkin` | Check-in tidur dan stres, lalu ajakan bercerita |
| `/tambah` | Tambah kegiatan atau deadline, misalnya `/tambah rapat BEM kamis jam 7 malam` |
| `/pengaturan` | Jam dan jenis notifikasi |
| `/bantuan` | Daftar perintah |
| `/berhenti` | Putuskan tautan akun |

Teks biasa tanpa perintah diperlakukan seperti `/tambah`.

</details>

Contoh percakapan (teks asli dari bot; tombol ditulis dalam kurung siku):

```text
Kamu   : rapat panitia dies natalis kamis jam 7 malam di sekre
Prakira: Mau dicatat sebagai apa?
         rapat panitia dies natalis kamis jam 7 malam di sekre
         [Kegiatan] [Deadline] [Cerita hari ini] [Batal]

Kamu   : (menekan Kegiatan)
Prakira: Kegiatan baru
         Rapat Panitia · Organisasi
         Kam, 3 Des · 19.00–21.00 (jam selesai perlu dicek)
         sekre · Tingkat normal
         Bentrok dengan Rapat Himpunan, Kamis 19.00–21.00
         [Simpan] [Ubah di web] [Batal]

Kamu   : (menekan Simpan)
Prakira: Tersimpan. 9 sesi persiapan digeser.
```

```text
Prakira: Rangkuman hari ini
         Ada 2 sesi persiapan yang belum dicatat:
         08.00  Presentasi Konsep Dies Natalis · 1,5 jam
         13.00  Tugas Besar Aplikasi Web · 2 jam
         [Semua sesuai rencana] [Catat satu per satu]

Kamu   : (menekan Semua sesuai rencana)
Prakira: Dicatat
         Presentasi Konsep Dies Natalis · 1,5 jam · 38%
         Tugas Besar Aplikasi Web · 2 jam · 56%
         Rencana diperbarui, 14 sesi digeser.
```

Semua pesan mengikuti satu aturan gaya: tanpa emoji, tanpa tanda seru, baris judul tebal, jam ditulis `19.00`, dan desimal memakai koma. Tombol lama tetap aman ditekan. Misalnya, sesi yang sudah dicatat menjawab *"Sesi ini sudah dicatat."*, dan draf yang lewat 15 menit menjawab *"Draf ini sudah kedaluwarsa. Kirim ulang teksnya."*

## Tampilan

Antarmuka web memakai satu tema terang (tampilan desktop di bawah). Semua gambar web memakai data contoh dari `seed.py`.
Tangkapan layar lengkap ada di folder [`Screenshots/`](Screenshots/README.md): 30 gambar aplikasi web di [`aplikasi-web/`](Screenshots/aplikasi-web/README.md) dan 13 gambar bot Telegram di [`scripting-languages/`](Screenshots/scripting-languages/README.md).

| Beranda | Insight |
| :---: | :---: |
| <img src="Screenshots/aplikasi-web/01-beranda.png" alt="Beranda: label beban hari ini, batang jam per kategori, isi hari, dan tujuh kartu minggu ini" width="440"> | <img src="Screenshots/aplikasi-web/24-insight-pola.png" alt="Insight: komposisi minggu per kategori, tren, kebiasaan persiapan, dan pola stres" width="440"> |
| **Menu Tambah di Rencana** | **Tambah kegiatan (ketik cepat dan peringatan bentrok)** |
| <img src="Screenshots/aplikasi-web/05-rencana-menu-tambah.png" alt="Menu Tambah berisi Deadline, Kegiatan, dan Jadwal kuliah" width="440"> | <img src="Screenshots/aplikasi-web/13-dialog-tambah-kegiatan-bentrok.png" alt="Dialog tambah kegiatan mingguan dengan peringatan bentrok" width="440"> |
| **Tambah deadline** | **Impor .ics sebagai kegiatan** |
| <img src="Screenshots/aplikasi-web/10-dialog-tambah-deadline.png" alt="Dialog tambah deadline dengan kategori, jenis, bobot, dan perkiraan waktu" width="440"> | <img src="Screenshots/aplikasi-web/20-dialog-impor-file-kegiatan.png" alt="Dialog impor file .ics sebagai kegiatan" width="440"> |
| **Profil** | **Tampilan Hari** |
| <img src="Screenshots/aplikasi-web/28-profil.png" alt="Profil: jam aktif per hari, jam belajar, dan kegiatan rutin" width="440"> | <img src="Screenshots/aplikasi-web/09-rencana-tampilan-hari.png" alt="Rencana tampilan Hari dengan rincian beban" width="440"> |

### Bot Telegram

| `/hariini` | `/catat` satu per satu | Teks bebas: pratinjau sebelum disimpan |
| :---: | :---: | :---: |
| <img src="Screenshots/scripting-languages/bot-01-hariini.png" alt="Bot: ringkasan hari ini dengan label beban, batang jam, dan isi hari" width="290"> | <img src="Screenshots/scripting-languages/bot-04-catat-progres.png" alt="Bot: pilihan progres setelah mencatat durasi sesi persiapan" width="290"> | <img src="Screenshots/scripting-languages/bot-09-tambah-pratinjau.png" alt="Bot: pratinjau kegiatan baru dengan isian yang perlu dicek dan peringatan bentrok" width="290"> |
| **`/minggu`** | **Check-in dan cerita** | **`/deadline`** |
| <img src="Screenshots/scripting-languages/bot-02-minggu.png" alt="Bot: beban 7 hari dan hari terberat" width="290"> | <img src="Screenshots/scripting-languages/bot-07-cerita.png" alt="Bot: balasan cerita check-in" width="290"> | <img src="Screenshots/scripting-languages/bot-11-deadline.png" alt="Bot: deadline aktif terdekat dengan status" width="290"> |

## Cara kerja

```mermaid
flowchart LR
    U([Browser]) --> F["Flask<br/>halaman dan API JSON"]
    T([Telegram]) <--> BOT["Bot<br/>python -m bot"]
    BOT -- "HTTP + rahasia bersama" --> F
    F --> B["Beban harian (jam)<br/>berbasis aturan"]
    F --> P["Penjadwal<br/>CP-SAT / greedy"]
    F --> E["Check-in, ketik cepat,<br/>dan impor KRS"]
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
- **Prakiraan dan model dipisah.** Prakiraan beban selalu berbasis aturan. Model personal bersifat tambahan dan baru aktif setelah 10 hari check-in.
- **Hasil disimpan.** Rencana dan koefisien model disusun saat data berubah, bukan dihitung ulang di setiap halaman.
- **Bot tanpa logika bisnis dan tanpa keadaan.** Setiap tombol membawa id di `callback_data` (maksimal 64 byte), draf teks disimpan di server, dan setiap aksi divalidasi ulang oleh Flask. Karena itu bot aman di-restart dan notifikasi tidak terkirim dua kali.

### Model stres personal

Regresi linear dengan fitur rata-rata tidur 3 hari, jam akademik, jam kegiatan non-akademik (dikali faktor tingkat), kuliah pagi, tekanan deadline, dan sentimen 3 hari sebelumnya. Evaluasi memakai pembagian waktu 80:20 dengan metrik R² dan MAE, yang bisa dilihat di halaman Insight. Model ini menggambarkan pola, bukan hubungan sebab-akibat.

### Evaluasi penjadwal

Perintah `flask bandingkan-penjadwal` menjalankan kedua metode pada masalah yang sama tanpa mengubah rencana tersimpan. Contoh hasil pada data contoh (5 deadline termasuk 2 non-akademik, rentang 21 hari):

| Metrik | Tanpa rencana | Greedy | CP-SAT |
| --- | ---: | ---: | ---: |
| Persen beban hari terberat | 127% | 115% | 115% |
| Jumlah hari Penuh (di atas 85%) | 3 | 1 | 1 |
| Deadline kurang waktu | – | 0 | 0 |
| Jarak rata-rata sesi terakhir ke tenggat (hari) | 1,0 | 1,0 | 2,0 |
| Waktu komputasi | – | 3 ms | 124 ms |

"Tanpa rencana" mengandaikan semua pekerjaan dikerjakan pada H-1. Hari terberat (115%) berisi kuliah 7 jam, rapat pleno berat di malam hari, dan dua presentasi, sehingga tetap Penuh walau tanpa sesi persiapan. CP-SAT menyelesaikan persiapan lebih awal daripada greedy. Hasil bergantung pada data dan tanggal saat perintah dijalankan.

## Teknologi

| Lapisan | Teknologi |
| --- | --- |
| Backend | Python, Flask, Flask-SQLAlchemy, Flask-Migrate |
| Database | SQLite |
| Optimasi | Google OR-Tools (CP-SAT) |
| Analisis | scikit-learn, pandas, NumPy, leksikon sentimen bahasa Indonesia |
| LLM | Groq API: `openai/gpt-oss-20b` (teks) dan `qwen/qwen3.8-27b` (foto); cadangan teks lewat Ollama |
| Bot | python-telegram-bot 22 (asinkron, JobQueue untuk notifikasi), httpx |
| Pemrosesan file | pypdf, PyMuPDF, Pillow, icalendar, openpyxl |
| Frontend | Jinja2, CSS dengan *design token*, JavaScript tanpa framework, Bootstrap 5, Chart.js, Tabler Icons |

## Memulai

### Prasyarat

- Python 3.10 atau lebih baru (dikembangkan dengan Python 3.13)
- API key [Groq](https://console.groq.com) untuk membaca cerita dan foto KRS. Tanpa API key, check-in memakai cadangan regex, tetapi impor foto tidak tersedia.
- Koneksi internet di browser, karena Bootstrap, Chart.js, font, dan ikon dimuat dari CDN
- Opsional: akun Telegram untuk memakai bot (lihat [Menyiapkan bot Telegram](#menyiapkan-bot-telegram))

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
| `TELEGRAM_BOT_TOKEN` | Untuk bot | Token dari @BotFather. Bagian Telegram di Profil hanya tampil jika diisi |
| `BOT_API_SECRET` | Untuk bot | Rahasia bersama bot dan Flask untuk endpoint `/api/bot/*` |
| `PRAKIRA_API_URL` | Tidak | Alamat Flask yang dipanggil bot, bawaan `http://127.0.0.1:5000` |
| `PRAKIRA_WEB_URL` | Tidak | Alamat web untuk tautan di pesan bot, bawaan sama dengan `PRAKIRA_API_URL` |
| `BOT_LOG_LEVEL` | Tidak | `DEBUG`, `INFO` (bawaan), atau `WARNING` |

Buat nilai `SECRET_KEY` dan `BOT_API_SECRET` (dua nilai yang berbeda) dengan:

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

### Menyiapkan bot Telegram

Bot bersifat opsional; aplikasi web tetap berjalan penuh tanpanya.

1. **Buat bot di BotFather.** Buka [@BotFather](https://t.me/BotFather) di Telegram, kirim `/newbot`, isi nama tampilan (misalnya *Prakira*), lalu username yang diakhiri `bot` (misalnya `prakira_kamu_bot`). Salin token yang diberikan.
2. **Isi `.env`.** Tempel token ke `TELEGRAM_BOT_TOKEN` dan isi `BOT_API_SECRET` dengan string acak. Biarkan `PRAKIRA_API_URL` dan `PRAKIRA_WEB_URL` bernilai bawaan jika Flask berjalan di komputer yang sama.
3. **Pasang dependensi bot dan perbarui database:**

   ```bash
   pip install -r requirements-bot.txt
   flask db upgrade
   ```

4. **Jalankan Flask dan bot berdampingan** di dua terminal, keduanya dengan *virtual environment* aktif:

   ```bash
   # Terminal 1
   flask run

   # Terminal 2
   python -m bot
   ```

   Bot memakai *long polling*, jadi tidak butuh alamat publik maupun webhook. Daftar perintah didaftarkan ke Telegram secara otomatis saat bot mulai. Jika ada variabel yang kosong atau masih berisi nilai contoh, bot berhenti dengan pesan yang menyebut variabel tersebut.
5. **Tautkan akun.** Buka halaman **Profil**, tekan **Hubungkan Telegram**, lalu kirim kode 6 digit ke bot (atau `/start <kode>`). Kode berlaku 10 menit, dan tebakan kode dibatasi 5 kali per 10 menit. Setelah tertaut, jam notifikasi bisa diatur di Profil atau lewat `/pengaturan`.

> [!NOTE]
> Telegram menolak tombol URL ke alamat lokal seperti `127.0.0.1`. Selama `PRAKIRA_WEB_URL` masih lokal, tautan ke web ditulis sebagai teks di dalam pesan, bukan sebagai tombol.

### Perintah pengembangan

| Perintah | Fungsi |
| --- | --- |
| `flask init-db` | Menjalankan semua migrasi dan membuat profil bawaan |
| `flask db migrate -m "keterangan"` | Membuat berkas migrasi setelah `models.py` berubah |
| `flask db upgrade` | Menerapkan migrasi ke database |
| `flask bandingkan-penjadwal` | Mencetak perbandingan greedy dan CP-SAT |
| `flask sebaran-beban` | Mencetak jumlah hari per label beban, rata-rata persen, dan 3 hari terberat untuk 28 hari ke depan |
| `flask hitung-sentimen` | Menghitung ulang skor sentimen semua cerita |
| `flask rapikan-jadwal` | Merapikan nama matkul berhuruf kapital dan spasi ruang; tampil pratinjau dulu, lalu minta konfirmasi |

### Pengujian

```bash
pip install -r requirements-dev.txt
python -m pytest
ruff format --check
ruff check
```

Tes di folder `tests/` memakai database SQLite di memori dan tidak memanggil LLM, jadi tidak menyentuh `sksehat.db` dan tidak butuh koneksi internet. Yang diuji: indikator beban (termasuk contoh kalibrasi), kegiatan dan kemunculannya, ketik cepat dengan LLM yang dimock, penjadwal greedy dan CP-SAT, estimasi jam, jadwal kuliah, serta endpoint API.

Tes bot ada di `tests/bot/` dan berjalan tanpa Telegram maupun server: pesan dan format, tombol (setiap `callback_data` dibaca ulang dan dipastikan tidak lebih dari 64 byte), klien HTTP dengan `respx`, dan handler dengan `Update` tiruan. Sisi server bot diuji di `tests/test_bot_*.py`: autentikasi, catat sesi, notifikasi beserta jam tenang, dan draf. Aturan `ruff` (lihat `pyproject.toml`) berlaku untuk kode bot dan endpoint-nya.

Dependensi dipisah per kebutuhan: `requirements.txt` untuk web, `requirements-bot.txt` untuk bot, dan `requirements-dev.txt` untuk pengujian (sudah mencakup keduanya).

## Struktur proyek

```text
.
├── app.py                 # application factory dan perintah CLI
├── config.py              # konfigurasi dari .env
├── models.py              # model database
├── seed.py                # data contoh
├── migrations/            # riwayat skema database (Alembic)
├── tests/                 # unit test pytest (tests/bot/ untuk bot)
├── bot/                   # bot Telegram (python -m bot)
│   ├── aplikasi.py        # Application, daftar handler, dan JobQueue notifikasi
│   ├── klien.py           # klien HTTP ke API Flask
│   ├── model.py           # dataclass untuk respons API
│   ├── pesan.py           # semua teks yang dikirim bot
│   ├── tombol.py          # papan tombol dan callback_data
│   ├── format.py          # batang beban, jam, tanggal, escape HTML
│   └── handlers/          # akun, lihat, catat, checkin, tambah, notifikasi, pengaturan, galat
├── routes/
│   ├── main.py            # Beranda, Insight, riwayat check-in
│   ├── rencana.py         # jadwal dan deadline
│   ├── profil.py          # pengaturan pengguna dan tautan Telegram
│   ├── api.py             # endpoint JSON
│   ├── bot_api.py         # endpoint khusus bot (/api/bot/*)
│   └── otentikasi_bot.py  # autentikasi bot dan bentuk respons standar
├── services/
│   ├── beban.py           # beban harian (jam, persen, label) dan prakiraan
│   ├── kegiatan.py        # kegiatan non-akademik, kemunculan, impor .ics
│   ├── penjadwal.py       # penyusunan rencana, greedy, dan evaluasi
│   ├── cpsat.py           # model Constraint Programming
│   ├── estimasi.py        # perkiraan jam persiapan dan sisa kerja
│   ├── prediksi.py        # model stres personal
│   ├── ekstraksi.py       # pengolahan check-in
│   ├── progres.py         # pencocokan nama tugas dan progres
│   ├── impor_krs.py       # impor teks, foto, dan PDF
│   ├── jadwal.py          # jadwal bernama dan parsing file
│   ├── rencana.py         # data tampilan halaman
│   ├── insight.py         # komposisi minggu, pemicu, kebiasaan, dan sweet spot
│   ├── sentimen.py        # skor sentimen
│   ├── llm.py             # klien LLM dan prompt
│   ├── bot.py             # tautan akun dan ringkasan siap tampil untuk bot
│   ├── notifikasi.py      # notifikasi bot yang jatuh tempo
│   ├── draf.py            # draf teks bebas dari bot
│   └── waktu.py           # waktu lokal (WIB)
├── templates/             # halaman Jinja2
├── static/                # CSS dan JavaScript
└── Screenshots/
    ├── aplikasi-web/      # semua halaman dan dialog web (desktop)
    └── scripting-languages/  # percakapan bot Telegram
```

## Referensi API

| Method | Endpoint | Fungsi |
| --- | --- | --- |
| `GET` | `/api/prakiraan` | Prakiraan beban 7 hari (segmen per kategori, persen, label) dan peringatan |
| `GET` | `/api/data?range=7\|30` | Data tren tidur dan stres |
| `GET` | `/api/insight?bulan=YYYY-MM` | Pemicu stres dan *sweet spot* tidur (`bulan` opsional) |
| `GET` | `/api/pertemuan?jadwal_id=` | Tanggal pertemuan sebuah mata kuliah |
| `GET` | `/api/estimasi?jenis=&bobot=` | Saran jam persiapan beserta asal angkanya |
| `PATCH` | `/api/sesi/<id>` | Memindah, mengunci, atau mencentang sesi |
| `POST` | `/api/checkin` | Menyimpan check-in |
| `POST` | `/api/checkin/progres` | Mengonfirmasi progres yang namanya belum pasti |
| `POST` | `/api/jadwal/parse` | Mengubah teks, foto, atau PDF KRS menjadi pratinjau |
| `GET`, `POST` | `/api/kegiatan` | Daftar kegiatan, atau menambah kegiatan (bentrok hanya diperingatkan) |
| `PATCH`, `DELETE` | `/api/kegiatan/<id>` | Mengubah atau menghapus kegiatan |
| `POST` | `/api/kegiatan/<id>/libur` | Meliburkan satu kemunculan kegiatan mingguan |
| `POST` | `/api/kegiatan/ekstrak` | Ketik cepat: kalimat menjadi isian form kegiatan |
| `POST` | `/api/kegiatan/ics`, `/api/kegiatan/massal` | Pratinjau dan simpan impor `.ics` sebagai kegiatan |

Endpoint web di atas juga melayani bot. Permintaan dari bot membawa header `X-Prakira-Bot-Token` dan `X-Telegram-Chat-Id`, lalu responsnya dikembalikan dalam bentuk standar bot. Tanpa kedua header itu, perilakunya tidak berubah.

<details>
<summary><b>Endpoint khusus bot (<code>/api/bot/*</code>)</b></summary>

<br>

Semua respons berbentuk `{"ok": true, "data": ...}` atau `{"ok": false, "kode": ..., "pesan": ...}`. Bot memilih kalimat berdasarkan `kode`, misalnya `belum_tertaut`, `sudah_dicatat`, `draf_kedaluwarsa`, `tidak_terbaca`, atau `slot_tidak_kosong`.

| Method | Endpoint | Fungsi |
| --- | --- | --- |
| `POST` | `/api/bot/tautkan`, `/api/bot/putuskan` | Menautkan chat dengan kode 6 digit, atau memutus tautan |
| `GET` | `/api/bot/hari?tanggal=`, `/api/bot/minggu?mulai=` | Ringkasan satu hari atau 7 hari, siap tampil |
| `GET` | `/api/bot/deadline?batas=`, `/api/bot/luang?tanggal=&hari=` | Deadline aktif terdekat, dan slot kosong |
| `GET`, `PATCH` | `/api/bot/pengaturan` | Jam dan jenis notifikasi |
| `GET` | `/api/bot/sesi-belum-dicatat` | Sesi kemarin dan hari ini yang belum dicatat |
| `POST` | `/api/bot/catat-semua` | Mencatat semua sesi suatu tanggal sesuai rencana, lalu menyusun ulang sekali |
| `POST` | `/api/bot/sesi/<id>/pindah-hari` | Mengembalikan sesi ke penjadwal dan menaruhnya di hari lain |
| `POST` | `/api/bot/draf` | Menyimpan teks bebas sebagai draf (berlaku 15 menit) |
| `PATCH` | `/api/bot/draf/<id>` | Membaca draf sebagai kegiatan atau deadline, lalu mengembalikan pratinjau |
| `POST` | `/api/bot/draf/<id>/simpan` | Menyimpan draf (atau mengirimnya sebagai cerita check-in) |
| `DELETE` | `/api/bot/draf/<id>` | Membatalkan draf |
| `GET` | `/api/bot/notifikasi` | Notifikasi yang jatuh tempo untuk semua chat tertaut |
| `POST` | `/api/bot/notifikasi/terkirim` | Menandai notifikasi terkirim supaya tidak dikirim ulang |

Halaman `/rencana?draf=<id>` (tombol **Ubah di web**) membuka dialog kegiatan atau deadline yang sudah terisi dari draf.

</details>

Contoh isi permintaan `POST /api/checkin` (minimal satu isian):

```json
{ "tidur": 6.5, "stres": 7, "sesi_selesai": [12], "cerita": "udah ngerjain laporan basdat 2 jam" }
```

## Privasi

- Data disimpan di berkas SQLite pada komputer sendiri.
- Cerita check-in, kalimat ketik cepat kegiatan, teks KRS, dan foto KRS dikirim ke penyedia LLM untuk dibaca. Potong bagian foto yang memuat data pribadi bila tidak diperlukan.
- File yang diunggah diproses di memori (maksimal 10 MB) dan tidak disimpan.
- Pesan bot melewati server Telegram. Teks yang dikirim ke bot untuk ditambahkan atau diceritakan juga dibaca LLM, sama seperti di web. Draf teks dihapus setelah kedaluwarsa. Log bot hanya mencatat jenis aksi dan id, tidak pernah isi pesan, token, atau rahasia.

## Batasan

- Berjalan dalam **mode pribadi** untuk satu pengguna: belum ada login maupun perlindungan CSRF. Jangan dipasang di server publik sebelum keduanya ditambahkan.
- Antarmuka dan masukan berbahasa Indonesia, dengan zona waktu WIB.
- Data contoh bersifat sintetis, sehingga akurasi model pada data tersebut tidak mewakili pemakaian nyata.
- Bot melayani satu chat untuk satu akun dan harus berjalan di mesin yang bisa menjangkau Flask. Notifikasi hanya terkirim selama proses bot hidup; ringkasan pagi yang terlambat lebih dari 2 jam dilewati, bukan dikirim belakangan.
- Lewat bot, pertemuan untuk deadline yang berlangsung di kelas atau di sebuah kegiatan belum bisa dipilih. Bot mengarahkannya ke web dengan isian yang sudah terisi.

### Rencana pengembangan

- [ ] Penyesuaian data contoh agar mencakup riwayat sesi persiapan
- [x] Bot Telegram untuk melihat beban, mencatat, check-in, menambah, dan notifikasi
- [ ] Mode webhook untuk bot ketika aplikasi dipasang di server
    
## Disclaimer

Prakira **bukan alat diagnosis medis**. Prakiraan dan saran hanya membantu mengenali pola beban dan kebiasaan pribadi. Jika stres terasa berat atau berkepanjangan, hubungi konselor kampus atau tenaga profesional.
