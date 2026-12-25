# SmartPOS — Sistem Kasir & Inventori (Emerald Edition)

> **Repository GitHub:** https://github.com/MuhArifyanto/SmartPOS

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
├── test_14_skenario.py    # Pengujian otomatis 14 skenario wajib (DB sementara)
├── requirements.txt       # Dependensi terkunci (Flask, openpyxl, waitress)
├── .gitignore             # Mengabaikan .venv, .secret_key, DB lokal, backups, logs
├── samples/               # Contoh output untuk pengumpulan tugas
│   ├── contoh_laporan_penjualan.xlsx
│   └── contoh_smartpos_backup.db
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

## Query SQL Penting

Seluruh query yang menerima input pengguna memakai **parameterized query (`?`)** untuk mencegah SQL Injection:

### 1. Pencarian & Filter Rentang Harga Produk (`/produk`)
```sql
SELECT p.*, k.nama_kategori
FROM produk p
INNER JOIN kategori k ON p.kategori_id = k.id
WHERE (p.kode_produk LIKE ? OR p.nama_produk LIKE ? OR p.supplier LIKE ?)
  AND p.kategori_id = ?
  AND p.harga >= ?
  AND p.harga <= ?
ORDER BY p.nama_produk ASC
LIMIT ? OFFSET ?
```
Menggabungkan `produk` dan `kategori` menggunakan `INNER JOIN`, menyaring teks/kategori/rentang harga secara aman, mengurutkan berdasarkan whitelist kolom, lalu membatasi **6 baris per halaman**.

### 2. Lima Produk Terlaris di Dashboard (`/`)
```sql
SELECT
    p.id, p.kode_produk, p.nama_produk, p.supplier, k.nama_kategori,
    SUM(d.jumlah) AS total_terjual,
    SUM(d.subtotal) AS total_pendapatan
FROM detail_transaksi d
INNER JOIN transaksi t ON t.id = d.transaksi_id
INNER JOIN produk p ON p.id = d.produk_id
INNER JOIN kategori k ON k.id = p.kategori_id
WHERE t.status = 'SELESAI'
GROUP BY p.id, p.kode_produk, p.nama_produk, p.supplier, k.nama_kategori
ORDER BY total_terjual DESC, total_pendapatan DESC
LIMIT ?
```
Hanya menghitung transaksi valid (`status = 'SELESAI'`, mengecualikan `VOID`) agar peringkat terlaris dan pendapatan selalu akurat.

### 3. Checkout Atomik & Pengurangan Stok (`/kasir/checkout`)
```sql
BEGIN IMMEDIATE;
-- Validasi stok & harga langsung dari tabel produk
INSERT INTO transaksi (kode_transaksi, tanggal_transaksi, user_id, kasir_nama, subtotal_harga, diskon, total_harga, jumlah_bayar, kembalian, status)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'SELESAI');
INSERT INTO detail_transaksi (transaksi_id, produk_id, nama_produk, harga_satuan, jumlah, subtotal)
VALUES (?, ?, ?, ?, ?, ?);
UPDATE produk SET stok = stok - ? WHERE id = ? AND stok >= ?;
-- Pencatatan mutasi stok (stock_logs) & aktivitas (audit_logs)
COMMIT; -- atau ROLLBACK jika salah satu validasi gagal
```

### 4. Rekap Penjualan per Produk pada Export Excel (`/transaksi/export`)
```sql
SELECT
    p.kode_produk, p.nama_produk, k.nama_kategori, p.supplier,
    SUM(d.jumlah) AS total_terjual,
    SUM(d.subtotal) AS total_pendapatan
FROM detail_transaksi d
INNER JOIN transaksi t ON t.id = d.transaksi_id
INNER JOIN produk p ON p.id = d.produk_id
INNER JOIN kategori k ON k.id = p.kategori_id
WHERE t.status = 'SELESAI'
GROUP BY p.id, p.kode_produk, p.nama_produk, k.nama_kategori, p.supplier
ORDER BY total_terjual DESC, total_pendapatan DESC
```
Menggunakan `p.nama_produk` (konsisten dengan Dashboard) sehingga bila nama produk berubah, satu produk tidak terpecah menjadi dua baris di sheet `Rekap per Produk`, sementara sheet `Detail Penjualan` tetap memakai snapshot `d.nama_produk`.

### 5. Void Transaksi & Pengembalian Stok Atomik (`/transaksi/<id>/void`)
```sql
BEGIN IMMEDIATE;
UPDATE produk SET stok = ? WHERE id = ?;
-- Catat pengembalian stok ke stock_logs (tipe = 'VOID')
UPDATE transaksi SET status = 'VOID', void_reason = ?, void_at = ?, void_by = ? WHERE id = ?;
-- Catat ke audit_logs (aksi = 'VOID_TRANSAKSI')
COMMIT;
```

---

## Bukti Pengujian 14 Skenario Wajib

Selain pengujian manual di browser, aplikasi dilengkapi skrip otomatis **[`test_14_skenario.py`](test_14_skenario.py)** yang menguji seluruh **14 skenario wajib** pada database SQLite sementara:

```powershell
python test_14_skenario.py
```

### Hasil Pengujian (Terverifikasi 14/14 Lulus)

```text
[PASS] 01. Database dapat dibuat dari awal dengan seluruh tabel & relasi.
[PASS] 02. Seed data idempotent (tetap 5 kategori, 15 produk, 2 user).
[PASS] 03. CRUD Produk (tambah, tampil, ubah, hapus) berhasil.
[PASS] 04. Kode produk duplikat ditolak.
[PASS] 05. Pencarian teks, filter harga (harga_min/max), dan stok rendah bekerja.
[PASS] 06. Transaksi multi-produk dengan diskon berhasil disimpan.
[PASS] 07. Stok berkurang sesuai pembelian (PRD001: 30->28, PRD004: 20->17).
[PASS] 08. Transaksi dengan stok tidak mencukupi ditolak.
[PASS] 09. Transaksi dengan pembayaran kurang ditolak.
[PASS] 10. Rollback membatalkan seluruh perubahan saat salah satu item gagal.
[PASS] 11. Riwayat transaksi tetap menyimpan snapshot nama & harga lama.
[PASS] 12. Export Excel valid & berisi 3 worksheet (Ringkasan, Detail, Rekap per Produk).
[PASS] 13. Backup database berhasil dibuat & diunduh (98304 bytes).
[PASS] 14. Semua 11 menu utama dapat diakses tanpa error (HTTP 200).

HASIL: 14/14 SKENARIO WAJIB LULUS!
```

### Contoh File Hasil Export & Backup
- **Contoh Excel 3 Sheet:** [`samples/contoh_laporan_penjualan.xlsx`](samples/contoh_laporan_penjualan.xlsx)
- **Contoh Backup SQLite:** [`samples/contoh_smartpos_backup.db`](samples/contoh_smartpos_backup.db)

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

## Kendala & Solusi

1. **Migrasi Database Lama (`no such column` / index sebelum kolom ada)**:
   - *Kendala*: Database lama belum memiliki kolom `supplier`, `subtotal_harga`, `diskon`, maupun kolom Void (`status`, `void_reason`, `void_at`, `void_by`). Menaruh `CREATE INDEX idx_transaksi_status` di `schema.sql` memicu error sebelum `ALTER TABLE` dijalankan.
   - *Solusi*: Memeriksa struktur tabel via `PRAGMA table_info(...)` di `ensure_columns()` pada `init_db.py`, menambahkan kolom baru secara idempotent, dan membuat `idx_transaksi_status` setelah kolom `status` dipastikan tersedia.
2. **Header Struk Terpotong Saat Cetak (Print Preview)**:
   - *Kendala*: Class Bootstrap `.row.g-4` memberi margin atas negatif (`-24px`) sehingga bagian atas header hijau `.receipt-card` tertarik keluar area cetak.
   - *Solusi*: Menambahkan `@page { size: A4 portrait; margin: 12mm; }`, mereset `--bs-gutter-y: 0` dan `margin: 0` pada `.receipt-layout`, serta menambahkan `break-inside: avoid` di `@media print`.
3. **Overflow Horizontal di Halaman `/transaksi` & Teks Filter Terpotong di `/produk`**:
   - *Kendala*: Kolom tombol filter terlalu sempit di resolusi laptop dan 9 kolom tabel transaksi melebar melebihi layar.
   - *Solusi*: Menggabungkan kolom `Kode Transaksi` + `Tanggal` menjadi satu kolom `Transaksi` yang rapi, memperproporsikan grid filter, menyamakan tinggi input/tombol (`38px`), dan mengunci `overflow-x: clip` pada `html`, `body`, dan `main`.
4. **Inkonsistensi `GROUP BY` Excel & Potensi *Formula Injection***:
   - *Kendala*: Sheet `Rekap per Produk` awalnya mengelompokkan berdasarkan `d.nama_produk`, sehingga produk yang namanya diubah terpecah menjadi dua baris. Selain itu, penggunaan `WHERE t.id IN (...)` terbatas oleh batas variabel SQLite.
   - *Solusi*: Mengubah query agar memakai `p.nama_produk` (selaras dengan Dashboard) dan meneruskan filter tanggal/kode langsung lewat `JOIN`, mengirim file dari memori (`io.BytesIO`), serta menambahkan `sanitize_excel_value()`.
5. **Keamanan Inline JS & CSP Ketat**:
   - *Kendala*: `innerHTML` di keranjang kasir dan inline `onsubmit="return confirm('...')"` berisiko XSS / patah akibat tanda kutip (`'`), sementara `onclick="window.print()"` menghambat CSP tanpa `'unsafe-inline'`.
   - *Solusi*: Mengganti rendering keranjang ke DOM API (`createElement` + `textContent`), mengganti konfirmasi hapus ke `data-confirm`, memindahkan cetak ke `data-print`, dan menerapkan `script-src 'self'`.
6. **Validasi Restore Backup Korup**:
   - *Kendala*: Mengunggah/restore file non-SQLite memicu `sqlite3.DatabaseError` dan path folder yang mengandung spasi perlu ditangani hati-hati pada mode URI `ro`.
   - *Solusi*: Membungkus `PRAGMA integrity_check` dan pengecekan tabel wajib dengan `try...except sqlite3.DatabaseError`, selalu membuat cadangan **`Pre-Restore`** otomatis, dan memulihkan via `Connection.backup()`.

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
