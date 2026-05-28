# OTA Data Crawler

Project ini adalah scraper harga hotel otomatis yang berfokus pada properti hotel dari berbagai Online Travel Agent (OTA).

## Fitur Utama

- Scraping dinamis menggunakan Selenium (mengklik kalender, bukan URL statis).
- Modular: Scraper per-OTA (Agoda, Tiket, dll) dipisah.
- Logging: Semua aktivitas scraping dicatat ke database SQLite (`data/scraper_logs.db`).
- Fleksibel: Bisa dijalankan untuk OTA, tanggal, dan mode headless tertentu via CLI.

---

## Setup & Instalasi

### 1. Prasyarat (macOS & Windows)

Pastikan kamu sudah menginstal Python (minimal 3.10) dan Poetry sebagai _dependency manager_. Ikuti instruksi sesuai sistem operasi yang kamu gunakan:

#### Untuk macOS

**A. Instal Homebrew**
Jika kamu belum punya, buka Terminal dan jalankan:

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

```

**B. Instal Python 3.10+**

```bash
# Instal Python versi terbaru
brew install python

# Verifikasi instalasi
python3 --version

```

**C. Instal Poetry**

```bash
# Cara instalasi Poetry yang direkomendasikan
curl -sSL https://install.python-poetry.org | python3 -

# Verifikasi instalasi (mungkin perlu buka ulang terminal)
poetry --version

```

#### Untuk Windows

**A. Instal Python 3.10+**

1. Unduh installer Python versi 3.10 atau yang lebih baru dari situs resmi [python.org](https://www.python.org/downloads/windows/).
2. Buka installer, dan **pastikan kamu mencentang opsi "Add Python to PATH"** di bagian bawah sebelum menekan tombol _Install Now_.
3. Verifikasi instalasi dengan membuka Command Prompt (CMD) / PowerShell:

```cmd
python --version

```

**B. Instal Poetry**
Buka PowerShell dan jalankan perintah berikut:

```powershell
(Invoke-WebRequest -Uri https://install.python-poetry.org -UseBasicParsing).Content | py -

```

_(Catatan: Jika perintah `poetry` tidak dikenali setelah instalasi, kamu mungkin perlu menambahkan path Poetry secara manual ke Environment Variables Windows, biasanya terletak di `%APPDATA%\Python\Scripts`)_

Verifikasi instalasi:

```cmd
poetry --version

```

---

### 2. Instalasi Project

Setelah semua prasyarat di atas terpenuhi:

1. Clone repository ini:

```bash
git clone https://github.com/ghifarullah19/ota-data-crawler.git
cd ota-data-crawler

```

2. Instal semua dependencies menggunakan Poetry:

```bash
poetry install

```

_(Perintah ini akan otomatis membuat virtual environment dan menginstal semua library yang ada di `pyproject.toml` dan `poetry.lock`)_

3. Aktifkan virtual environment:

```bash
# Untuk macOS / Linux
eval $(poetry env activate)

# Untuk Windows (Command Prompt / PowerShell)
poetry shell

```

---

### 3. Cara Menjalankan Scraper

Semua perintah dijalankan dari root folder project.

**Perintah Dasar**
Gunakan `main.py` sebagai entry point. Perintah `poetry run` berlaku sama baik di macOS maupun Windows.

```bash
poetry run python -m src.hotel_scraper.main [ARGUMEN]

```

**Contoh Argumen CLI**

- Menjalankan semua OTA, untuk tanggal 1-5 Des, mode headless (default):

```bash
poetry run python -m src.hotel_scraper.main --start-date 01-12-2025 --end-date 05-12-2025

```

- Menjalankan AGODA saja, untuk tanggal 10 Des, dan menampilkan browser (headless=false):

```bash
poetry run python -m src.hotel_scraper.main --ota agoda --start-date 01-12-2025 --end-date 31-12-2025 --headless false --occupancy-room 1 --occupancy-adult 1

```

**Daftar Argumen**

- `--ota [agoda|tiket|trip|traveloka|all]`: (Default: `all`) Memilih OTA yang akan di-scrape.
- `--start-date [TANGGAL]`: (Default: `01-12-2025`) Tanggal mulai (inklusif).
- `--end-date [TANGGAL]`: (Default: `02-12-2025`) Tanggal akhir (inklusif).
- `--headless [true|false]`: (Default: true) Menjalankan browser di background. Set ke `false` untuk debugging visual.
- `--occupancy-room [ANGKA]`: (Default: `1`) Jumlah kamar yang dipesan.
- `--occupancy-adult [ANGKA]`: (Default: `1`) Jumlah orang dewasa yang memesan.
- `--children-ages [ANGKA]`: (Default: `[]`) Umur anak jika ada, contohnya `8 10` maka anak otomatis terinput 2 orang dengan umur 8 dan 10.

---

### 4. Struktur Folder

```text
ota-data-crawler/
├── chrome_bot_profile/   # Folder chrome bot
│   └── (diabaikan .gitignore)
├── data/                 # Output scraper (.json) dan logs (.db)
│   └── (diabaikan .gitignore)
├── src/
│   └── hotel_scraper/
│       ├── scrapers/     # Logic scraper per OTA
│       │   └── agoda_scraper.py
│       ├── __init__.py
│       ├── logger.py     # Modul logging (ke SQLite)
│       └── main.py       # Entry point utama (argparse, looping)
├── .gitignore            # File yang diabaikan Git
├── .pre-commit-config.yaml        # File untuk menjalankan linter otomatis saat push kode ke repo (git add)
├── pyproject.toml        # Konfigurasi project & dependencies (Poetry)
└── README.md             # Dokumentasi ini

```
