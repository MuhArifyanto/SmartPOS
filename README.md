# SmartPOS — Sistem Kasir & Inventori (Emerald Edition)

**SmartPOS** adalah aplikasi Point of Sale (POS) berbasis web berbahasa Indonesia yang dikembangkan untuk mata kuliah **Automation System**. Aplikasi ini dibangun menggunakan **Python**, **Flask**, **`sqlite3`** murni (tanpa ORM), **Jinja2**, **Bootstrap 5 (lokal / offline-ready)**, **JavaScript Vanilla**, **OpenPyXL**, dan **Waitress** sebagai server WSGI lokal.

Seluruh aset frontend (Bootstrap `5.3.3`, Bootstrap Icons `1.11.3`, dan font ikon) disimpan secara lokal di `static/vendor/` sehingga aplikasi **100% dapat berjalan tanpa koneksi internet**.

---

## Anggota Kelompok

| No | Nama Lengkap | NIM |
|---:|---|---|
| 1 | Carlos Louis Fernando | 312310458 |
| 2 | Afryan Dhinar Restu Panggih | 312310467 |
| 3 | Muhammad Arif Mulyanto | 312310359 |
| 4 | Bayu Aji Yuwono | 312310492 |

### Pembagian Tugas Kelompok

| Anggota | Tanggung Jawab Utama |
|---|---|
| **Carlos Louis Fernando (312310458)** | Perancangan & pembaruan skema database (`schema.sql`), skrip inisialisasi idempotent (`init_db.py`), penambahan kolom `supplier`, serta CRUD Produk & Kategori. |
| **Afryan Dhinar Restu Panggih (312310467)** | Implementasi filter rentang harga (`harga_min` & `harga_max`), query 5 Produk Terlaris pada Dashboard (`/`), serta optimalisasi query parameterized (`?`). |
| **Muhammad Arif Mulyanto (312310359)** | **Lead Developer — Arsitektur Inti & Keamanan:** Pengembangan backend utama (`app.py`), sistem autentikasi & RBAC (**Admin** vs **Kasir**), penguatan keamanan (CSRF, CSP ketat, anti-XSS, anti *brute-force*, security headers, validasi batas input), checkout atomik (`BEGIN IMMEDIATE`, `commit`, `rollback`) dengan Diskon & **Void Transaksi**, Audit Log & Mutasi Stok/Restock, Backup & Restore tervalidasi (retensi otomatis), *rotating log file*, aset lokal offline-ready, serta konfigurasi server **Waitress** (`run_server.py`). |
| **Bayu Aji Yuwono (312310492)** | Pengembangan Export Excel 3 worksheet (`Rekap per Produk`), pembaruan tema visual UI Emerald Slate (desktop & mobile), pengujian skenario wajib, dan penyusunan dokumentasi `README.md`. |

---

## Fitur Lengkap

### 1. Autentikasi, Role-Based Access Control (RBAC) & Akun
- **Login & Logout Aman (`/login`, `POST /logout`)**: Password di-hash menggunakan `werkzeug.security.generate_password_hash()`, anti *session fixation* (`session.clear()` + regenerasi token CSRF saat login), anti *open redirect*, dan proteksi *brute-force* (5 gagal dalam 5 menit → terkunci 60 detik dengan HTTP `429`).
- **Role Admin vs Kasir**:
  - **Admin**: akses penuh termasuk menu **Administrasi** (Kategori, CRUD & Restock Produk, Export Excel, Void Transaksi, Mutasi Stok, Audit Log, Manajemen Pengguna, Backup & Restore Database).
  - **Kasir**: Dashboard, Kasir/Checkout, lihat daftar Produk, Riwayat & Cetak Struk, dan Ganti Password sendiri.
- **Manajemen Pengguna (`/pengguna`, Admin)**: tambah akun baru, aktif/nonaktifkan akun (tidak dapat menonaktifkan akun sendiri), dan reset password.
- **Ganti Password (`/akun/password`)**: setiap pengguna dapat memperbarui password sendiri.

### 2. Inventori & Manajemen Produk
- **Dashboard (`/`)**: total jenis produk, total stok, jumlah transaksi valid hari ini, pendapatan hari ini, **5 Produk Terlaris**, daftar stok rendah (`<= 5`, dibatasi agar rapi), dan 5 transaksi terakhir (mengecualikan transaksi `VOID`).
- **Manajemen Kategori (`/kategori`, Admin)**: CRUD kategori dengan proteksi hapus bila masih dipakai produk, kartu **Ringkasan** global, dan **pagination 6 baris/halaman**.
- **Manajemen Produk (`/produk`)**: CRUD produk lengkap dengan kolom `supplier`, pencarian teks, filter kategori, filter rentang harga (`harga_min` & `harga_max`), filter stok rendah, pengurutan aman (whitelist), **pagination 6 baris/halaman**, serta **modal penyesuaian stok (Restock / Stok Keluar)** untuk Admin.
- **Mutasi Stok (`/stok-log`, Admin)**: mencatat seluruh riwayat perubahan stok (`MASUK`, `KELUAR`, `KOREKSI`, `PENJUALAN`, `VOID`) beserta stok sebelum/sesudah, referensi, catatan, pelaku, filter, dan **pagination 10 baris/halaman**.

### 3. Kasir, Transaksi, Void & Laporan Excel
- **Kasir / Point of Sale (`/kasir`)**:
  - Keranjang interaktif aman (DOM API `createElement` + `textContent`, bebas XSS).
  - **Client-side pagination 8 produk/halaman (4×2)** sehingga keranjang tidak hilang saat berpindah halaman dan pencarian cepat tetap menyaring seluruh produk.
  - Diskon nominal Rupiah dengan perhitungan subtotal, total bayar, dan estimasi kembalian real-time.
  - Checkout atomik (`BEGIN IMMEDIATE`, `commit`, `rollback`), validasi stok & harga ulang langsung dari SQLite, pencatatan `user_id` & `kasir_nama`, serta logging otomatis ke `stock_logs` dan `audit_logs`.
- **Riwayat Transaksi (`/transaksi`)**:
  - 4 kartu statistik global (`Transaksi Selesai`, `Total Subtotal`, `Total Diskon`, `Total Pendapatan`).
  - Filter kode transaksi, rentang tanggal (dengan validasi tanggal), filter cepat (**Hari Ini**, **7 Hari Terakhir**, **Bulan Ini**, **Semua Tanggal**), dan filter status (**Semua**, **Selesai**, **Void**).
  - Kolom kode transaksi & tanggal digabung rapi sehingga tidak menyebabkan *horizontal overflow* di laptop.
  - **Pagination 6 transaksi/halaman**.
- **Struk & Void Transaksi (`/transaksi/<id>`)**:
  - Tata letak 2 kolom (Struk Pembayaran Resmi + Panel Ringkasan & Aksi Cepat) dengan badge **`LUNAS`** / **`DIBATALKAN (VOID)`**.
  - Siap cetak A4 (`@page { size: A4 portrait; margin: 12mm; }`, sudut header utuh, panel samping otomatis tersembunyi).
  - **Void Transaksi (Admin)**: membatalkan transaksi `SELESAI` dengan alasan wajib, mengembalikan stok secara atomik, dan mengecualikan transaksi `VOID` dari Dashboard, ringkasan finansial, dan Export Excel.
- **Export Excel 3 Sheet (`/transaksi/export`, Admin)**:
  - Dibuat langsung di memori (`io.BytesIO` + `send_file`) sehingga tidak menumpuk file di disk.
  - Berisi 3 worksheet: **`Ringkasan Transaksi`**, **`Detail Penjualan`**, dan **`Rekap per Produk`** (konsisten memakai `p.nama_produk`).
  - Proteksi *formula injection* (`=`, `+`, `-`, `@`, tab, CR) dan `auto_filter` tepat pada area data.

### 4. Audit, Backup/Restore & Operasional
- **Audit Log (`/audit-log`, Admin)**: jejak keamanan & perubahan data (`LOGIN`, `LOGOUT`, `LOGIN_FAILED`, `CHANGE_PASSWORD`, CRUD kategori/produk, `RESTOCK_PRODUK`, `CHECKOUT`, `VOID_TRANSAKSI`, `EXPORT_EXCEL`, `BACKUP_CREATE`, `BACKUP_RESTORE`, `BACKUP_DELETE`, manajemen user) dengan filter & **pagination 10 baris/halaman**.
- **Backup & Restore Database (`/backup`, Admin)**:
  - Backup konsisten memakai API resmi SQLite `Connection.backup()` dengan pembersihan file parsial bila gagal.
  - **Retensi otomatis**: menjaga maksimal **15 file backup terbaru**.
  - **Restore tervalidasi**: memeriksa `PRAGMA integrity_check` & kelengkapan tabel wajib, otomatis membuat cadangan pengaman **`Pre-Restore`**, lalu memulihkan DB secara aman pada mode `WAL`.
  - Fitur **Download** & **Hapus** file backup dengan validasi path ketat.
- **Rotating Log File**: seluruh log operasional & error dicatat ke `logs/smartpos.log` (`maxBytes=1 MB`, `backupCount=5`).
- **Tampilan Responsif (Desktop & Mobile)**:
  - Sidebar berubah menjadi **drawer geser (Bootstrap Offcanvas)** pada layar `< 992px`.
  - Navbar atas modern dengan tanggal berbahasa Indonesia, avatar inisial berbeda untuk **Admin** & **Kasir**, badge role sebaris, dan dropdown profil.
  - Seluruh 14 halaman Admin & Kasir dioptimalkan untuk layar handphone (`360px`–`430px`).

---

## Ringkasan Keamanan

| Lapisan | Implementasi |
|---|---|
| **SQL Injection** | Seluruh input user memakai parameterized query (`?`) dan whitelist kolom `ORDER BY`. |
| **XSS** | Jinja auto-escaping + rendering keranjang berbasis `createElement`/`textContent` (tanpa `innerHTML` dinamis) + `data-confirm` (tanpa inline `onsubmit`). |
| **CSRF** | Token CSRF unik per sesi (`secrets.token_urlsafe(32)`) divalidasi `hmac.compare_digest` pada seluruh `POST`/`PUT`/`PATCH`/`DELETE`. |
| **CSP & HTTP Headers** | `Content-Security-Policy` self-hosted ketat (`script-src 'self'`, tanpa inline JS), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`. |
| **Session & Secret Key** | Cookie `HttpOnly`, `SameSite=Lax`, `Secure` opsional via env; secret key dari env `SMARTPOS_SECRET_KEY` atau `.secret_key` lokal persisten. |
| **Input Bounds** | Validasi panjang teks & batas atas angka (`read_text()`, `read_int()`) untuk mencegah DoS & overflow SQLite 64-bit. |
| **Excel & Backup Safety** | Sanitasi *formula injection* di Excel, validasi path `resolve().is_relative_to(BACKUP_DIR)` & prefix `smartpos_backup_`, serta `PRAGMA integrity_check` sebelum restore. |
| **Database Concurrency** | `PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`, `PRAGMA busy_timeout = 10000`, `closing()` pada seluruh koneksi. |

---

## Struktur Proyek

```text
SmartPOS/
├── app.py                 # Backend Flask, routing, RBAC, CSRF, security headers, Excel, backup
├── database.py            # Koneksi SQLite (WAL, foreign_keys, busy_timeout)
├── init_db.py             # Inisialisasi schema & seed idempotent + migrasi kolom lama
├── run_server.py          # Runner produksi menggunakan Waitress WSGI
├── schema.sql             # Definisi tabel & index SQLite
├── requirements.txt       # Dependensi terkunci (Flask, openpyxl, waitress)
├── .gitignore             # Mengabaikan .venv, .secret_key, DB lokal, backups, logs
├── static/
│   ├── css/style.css      # Tema Emerald Slate, print CSS, & responsif mobile
│   ├── js/script.js       # Keranjang aman XSS, pagination kasir, data-confirm, data-print
│   └── vendor/            # Bootstrap 5.3.3 & Bootstrap Icons 1.11.3 lokal (offline-ready)
├── templates/             # Template Jinja2 (base, login, dashboard, kasir, produk, kategori,
│                          # transaksi, transaksi_detail, stock_log, audit_log, pengguna,
│                          # backup, ganti_password, error)
└── screenshots/           # Dokumentasi bukti pengujian
```

---

## Skema Database

- `users`: akun login Admin & Kasir (`password_hash`, `role`, `is_active`).
- `kategori`: pengelompokan produk (`nama_kategori UNIQUE`).
- `produk`: data produk beserta `supplier`, `harga`, `stok`, dan relasi ke `kategori`.
- `transaksi`: header transaksi dengan `user_id`, `kasir_nama`, `subtotal_harga`, `diskon`, `total_harga`, `status` (`SELESAI`/`VOID`), dan metadata pembatalan (`void_reason`, `void_at`, `void_by`).
- `detail_transaksi`: snapshot `nama_produk` & `harga_satuan` saat transaksi terjadi.
- `stock_logs`: riwayat mutasi stok setiap produk.
- `audit_logs`: catatan aktivitas & keamanan pengguna.

---

## Instalasi & Menjalankan

### Windows (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python init_db.py
python run_server.py
```

*(Untuk mode development dengan auto-reload, gunakan `$env:FLASK_DEBUG="1"; python app.py`.)*

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python init_db.py
python run_server.py
```

Buka **`http://127.0.0.1:5000`** di browser.

### Akun Default Lokal

| Role | Username | Password |
|---|---|---|
| **Admin** | `admin` | `admin123` |
| **Kasir** | `kasir` | `kasir123` |

> **Penting:** Segera ganti password default setelah login pertama kali melalui ikon/menu profil → **Ganti Password** atau halaman **Pengguna**.

### Variabel Lingkungan Opsional

| Variabel | Default | Fungsi |
|---|---|---|
| `SMARTPOS_SECRET_KEY` | otomatis ke `.secret_key` | Secret key Flask untuk menandatangani cookie sesi. |
| `SESSION_COOKIE_SECURE` | `0` | Set `1` saat aplikasi berjalan di balik HTTPS. |
| `SMARTPOS_HOST` | `127.0.0.1` | Host binding server Waitress. |
| `SMARTPOS_PORT` | `5000` | Port server Waitress. |
| `SMARTPOS_THREADS` | `4` | Jumlah thread worker Waitress. |
| `FLASK_DEBUG` | `0` | Set `1` hanya saat debugging lokal dengan `app.py`. |

---

## Cara Menguji Skenario Utama

1. **Inisialisasi Database Idempotent**: jalankan `python init_db.py` 2 kali — jumlah tetap 5 kategori, 15 produk, dan 2 akun default tanpa duplikasi.
2. **Login & RBAC**: uji login `kasir` (tidak bisa membuka `/kategori`, `/backup`, `/audit-log`, `/pengguna`, atau export/void — mendapat HTTP `403`), lalu uji `admin` (akses penuh).
3. **Proteksi Brute-Force & CSRF**: 5× password salah mengunci login 60 detik (`429`); request `POST` tanpa `csrf_token` ditolak (`403`).
4. **CRUD & Proteksi Hapus Kategori/Produk**: tambah/edit kategori & produk (beserta `supplier`); kategori yang dipakai produk dan produk yang sudah bertransaksi ditolak saat dihapus.
5. **Restock & Mutasi Stok**: ubah stok lewat modal **Stok** di `/produk` dan cek pencatatannya di `/stok-log`.
6. **Filter Rentang Harga & Pagination**: uji pencarian, filter `harga_min`/`harga_max`, sorting, serta navigasi halaman di `/produk` (6/halaman), `/kategori` (6/halaman), `/kasir` (8/halaman), dan `/transaksi` (6/halaman).
7. **Transaksi Kasir, Diskon & Rollback**: uji checkout valid dengan diskon, serta penolakan diskon negatif/melebihi subtotal, stok kurang, dan pembayaran kurang (stok tidak berubah).
8. **Void Transaksi**: sebagai Admin, batalkan transaksi di `/transaksi/<id>` dengan alasan — stok otomatis kembali, status berubah `VOID`, dan nilai tidak lagi dihitung di Dashboard/Excel.
9. **Export Excel 3 Sheet**: unduh `.xlsx` dari `/transaksi` dan pastikan terdapat sheet `Ringkasan Transaksi`, `Detail Penjualan`, dan `Rekap per Produk` (tanpa transaksi `VOID`).
10. **Backup, Restore & Audit Log**: buat backup di `/backup`, uji restore (muncul file `prerestore` otomatis), dan cek semua riwayat aktivitas di `/audit-log`.

---

## Screenshot Aplikasi (Versi Terbaru)

Seluruh screenshot berikut diambil langsung dari versi terbaru **SmartPOS (Emerald Edition)** yang berjalan lokal menggunakan **Waitress**.

### Autentikasi & Dashboard (Admin)
#### 1. Halaman Login
![Halaman Login SmartPOS](screenshots/01_login.png)

#### 2. Dashboard Admin & 5 Produk Terlaris
![Dashboard Admin SmartPOS](screenshots/02_dashboard.png)

### Kasir, Produk & Kategori
#### 3. Kasir / Point of Sale (Pagination 8 Produk/Halaman)
![Halaman Kasir SmartPOS](screenshots/03_kasir.png)

#### 4. Daftar Produk (Filter Presisi, Restock & Pagination 6 Baris/Halaman)
![Halaman Daftar Produk SmartPOS](screenshots/04_produk.png)

#### 5. Kategori Produk (Ringkasan Global & Aksi Sejajar)
![Halaman Kategori Produk SmartPOS](screenshots/05_kategori.png)

### Transaksi, Struk & Void
#### 6. Riwayat Transaksi (Statistik, Filter Cepat, Status & Pagination)
![Halaman Riwayat Transaksi SmartPOS](screenshots/06_transaksi.png)

#### 7. Detail & Struk Transaksi (Panel Ringkasan, Cetak & Void)
![Halaman Struk Transaksi SmartPOS](screenshots/07_struk_transaksi.png)

### Administrasi, Keamanan & Operasional
#### 8. Mutasi Stok (`stock_logs`)
![Halaman Mutasi Stok SmartPOS](screenshots/08_mutasi_stok.png)

#### 9. Audit Log Aktivitas (`audit_logs`)
![Halaman Audit Log SmartPOS](screenshots/09_audit_log.png)

#### 10. Manajemen Pengguna (Admin & Kasir)
![Halaman Manajemen Pengguna SmartPOS](screenshots/10_pengguna.png)

#### 11. Backup & Restore Database (Retensi Otomatis 15 File)
![Halaman Backup & Restore Database SmartPOS](screenshots/11_backup.png)

### Tampilan Mobile (Handphone 390×844)
| Dashboard Mobile | Kasir Mobile | Menu Drawer (Offcanvas) |
| :---: | :---: | :---: |
| ![Dashboard Mobile](screenshots/12_mobile_dashboard.png) | ![Kasir Mobile](screenshots/13_mobile_kasir.png) | ![Menu Drawer Mobile](screenshots/14_mobile_menu.png) |

---

## Jawaban 8 Pertanyaan Refleksi

1. **Mengapa harga pada `detail_transaksi` perlu disimpan ulang?**
   Karena harga produk di tabel `produk` dapat berubah sewaktu-waktu. Menyimpan *snapshot* `harga_satuan` dan `nama_produk` pada `detail_transaksi` menjamin struk dan laporan penjualan masa lalu tetap akurat.
2. **Apa perbedaan `commit()` dan `rollback()`?**
   `commit()` menyimpan permanen seluruh perubahan dalam transaksi ke database, sedangkan `rollback()` membatalkan seluruh perubahan belum ter-commit saat terjadi kesalahan di tengah proses.
3. **Mengapa input pengguna harus menggunakan parameterized query?**
   Placeholder `?` memisahkan perintah SQL dari data input pengguna sehingga SQLite memperlakukan input murni sebagai nilai literal — mencegah **SQL Injection** dan error sintaks karakter khusus.
4. **Mengapa stok harus diperiksa ulang di backend?**
   Validasi frontend mudah dimodifikasi pengguna dan tidak mengetahui perubahan stok terbaru. Pengecekan ulang di dalam transaksi `BEGIN IMMEDIATE` (plus `WHERE id = ? AND stok >= ?`) memastikan stok tidak pernah negatif.
5. **Apa manfaat `INNER JOIN` pada aplikasi ini?**
   Menggabungkan tabel ternormalisasi secara efisien dalam satu query, misalnya menggabungkan `produk` & `kategori`, serta `detail_transaksi`, `transaksi`, `produk`, dan `kategori` untuk **5 Produk Terlaris** dan **Rekap per Produk**.
6. **Apa risiko menyalin database aktif menggunakan copy file biasa?**
   Salinan bisa korup atau tidak konsisten ketika database sedang ditulis (terutama pada mode WAL). Menggunakan `Connection.backup()` menjamin salinan konsisten sesuai mekanisme kunci internal SQLite.
7. **Fitur apa yang paling sulit dibuat dan mengapa?**
   **Checkout dengan Diskon Transaksi & Void Atomik**, karena harus menyinkronkan kalkulasi real-time di frontend dengan validasi ketat di backend, transaksi atomik (`BEGIN IMMEDIATE`/`commit`/`rollback`), pencatatan `stock_logs` & `audit_logs`, serta pemulihan stok saat transaksi dibatalkan.
8. **Jika aplikasi dikembangkan untuk banyak kasir, apa yang perlu diperbaiki?**
   Fitur dasar multi-kasir sudah diterapkan di versi ini (autentikasi Admin/Kasir, mode SQLite `WAL` + `busy_timeout`, CSRF, security headers, audit/stock logs, dan Waitress). Untuk skala cabang/trafik sangat tinggi, langkah selanjutnya adalah migrasi database ke **PostgreSQL**, memindahkan rate-limiter login ke Redis, memasang reverse proxy **HTTPS**, serta menambahkan fitur shift/tutup kasir dan tes otomatis `pytest`.

---

Referensi: *Automate the Boring Stuff with Python, 3rd Edition*, Chapter 16 — SQLite Databases.
