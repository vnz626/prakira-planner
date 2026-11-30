<div align="center">

# <span style="color:#378ADD">Pra</span>kira

**Lihat hari beratmu sebelum datang, lalu cicil dari sekarang.**

Web app Flask untuk mahasiswa yang membaca jadwal kuliah dan deadline,
lalu menyajikan prakiraan beban 7 hari ke depan layaknya prakiraan cuaca.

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

### ✍️ Check-in harian
Isi jam tidur dan tingkat stres, atau cukup bercerita dengan bahasa sehari-hari, misalnya *"semalem cuma tidur 4 jam, laporan numpuk"*. LLM mengekstrak tidur, olahraga, stres, dan pemicu menjadi data terstruktur, lalu backend memvalidasinya. Saat LLM tidak tersedia, cadangan berbasis regex tetap berjalan.

### 📅 Jadwal kuliah dan deadline
Impor jadwal sekali per semester dari teks KRS/SIAKAD (diparsing LLM dengan pratinjau), file `.ics`, CSV/Excel, atau input manual. Deadline dicatat dengan bobot ringan/sedang/berat.

### 🔍 Insight personal
- **Pemicu stres:** kategori pemicu dari cerita check-in beserta porsi dan rata-rata stresnya.
- **Sweet Spot tidur:** regresi kuadrat untuk menemukan lama tidur dengan stres terendah bagi masing-masing pengguna.

## Cara Kerja

```
 Browser ──► Flask (routes) ──┬── services/  beban, chatbot, jadwal,
                              │              insight, prediksi, sentimen, llm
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

> `.env` berisi kredensial dan tidak boleh di-commit.

### Menjalankan

```bash
flask init-db        # menjalankan migrasi dan membuat profil default
python seed.py       # opsional: jadwal contoh, 60 hari catatan, dan 6 deadline
flask run            # http://127.0.0.1:5000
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
| Beranda | `/` | Peringatan, prakiraan 7 hari, check-in, ringkasan hari ini, tren tidur dan stres |
| Rencana | `/rencana` | Jadwal kuliah mingguan, impor jadwal, deadline |
| Insight | `/insight` | Pemicu stres dan Sweet Spot tidur |
| Profil | `/profil` | Nama, jam pengingat, dan tema tampilan |

## Struktur Project

```
prakira/
├── app.py                 # inisialisasi Flask, Flask-Migrate, perintah CLI
├── config.py              # baca .env
├── models.py              # Profil, CatatanHarian, JadwalKuliah, Deadline, ChatHistory
├── seed.py                # jadwal contoh + data dummy 60 hari + deadline
├── migrations/            # riwayat skema database (Alembic)
├── routes/
│   ├── main.py            # beranda, rencana (jadwal + deadline), insight, riwayat
│   ├── profil.py          # profil
│   └── api.py             # endpoint JSON /api/*
├── services/
│   ├── beban.py           # skor beban harian dan prakiraan cuaca
│   ├── chatbot.py         # check-in: ekstraksi cerita, validasi, cadangan regex
│   ├── llm.py             # klien Groq (OpenAI-compatible) dan prompt
│   ├── jadwal.py          # parsing KRS/.ics/CSV, hitung jam kuliah per tanggal
│   ├── sentimen.py        # skor sentimen cerita
│   ├── prediksi.py        # model personal stres (regresi linear)
│   └── insight.py         # pemicu, Sweet Spot tidur, rekomendasi, data Beranda
├── templates/
└── static/
    ├── css/style.css
    └── js/ (dashboard.js, jadwal.js, insight.js, tema.js, ui.js)
```

## Referensi API

| Endpoint | Method | Deskripsi |
| --- | --- | --- |
| `/api/checkin` | POST | Check-in: `{"tidur": 6, "stres": 7, "cerita": "..."}` (semua opsional, minimal satu) |
| `/api/prakiraan` | GET | Prakiraan beban 7 hari beserta komponen skor dan peringatan |
| `/api/data?range=7\|30` | GET | Ringkasan hari ini dan tren |
| `/api/insight` | GET | Statistik pemicu (`?bulan=YYYY-MM` opsional) dan Sweet Spot tidur |
| `/api/jadwal/parse` | POST | Parsing teks KRS menjadi pratinjau jadwal |

## Catatan

- Versi ini berjalan dalam **mode pribadi** untuk satu pengguna, tanpa login. Skema database tetap menyimpan `user_id` sehingga dukungan multi-pengguna dapat ditambahkan.
- Antarmuka dan input menggunakan bahasa Indonesia; skala stres 1–10.

## Disclaimer

Prakira **bukan alat diagnosis medis**. Prakiraan dan saran hanya membantu mengenali pola beban dan kebiasaan pribadi. Jika stres terasa berat atau berkepanjangan, hubungi konselor kampus atau tenaga profesional.
