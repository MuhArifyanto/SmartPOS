# SmartPOS — Sistem Kasir & Inventori (Emerald Edition)

**SmartPOS** adalah aplikasi Point of Sale (POS) berbasis web berbahasa Indonesia yang dikembangkan untuk tugas mata kuliah **Automation System**. Aplikasi ini dibangun menggunakan **Python**, **Flask**, modul bawaan **`sqlite3`**, **Jinja2**, **Bootstrap 5**, **JavaScript Vanilla**, dan **OpenPyXL** — tanpa ORM/SQLAlchemy, tanpa Node.js/npm, dan berjalan lokal di `http://127.0.0.1:5000`.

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
| **Carlos Louis Fernando (312310458)** | Perancangan & pembaruan skema database (`schema.sql`), skrip inisialisasi idempotent (`init_db.py`), penambahan kolom `supplier` serta CRUD Produk & Kategori. |
| **Afryan Dhinar Restu Panggih (312310467)** | Implementasi filter rentang harga (`harga_min` & `harga_max`), query 5 Produk Terlaris pada Dashboard (`/`), serta optimalisasi query parameterized (`?`). |
| **Muhammad Arif Mulyanto (312310359)** | Pengembangan fitur Diskon Transaksi pada Kasir (`/kasir`, `/kasir/checkout`) beserta validasi backend, mekanisme transaksi atomik (`BEGIN IMMEDIATE`, `commit`, `rollback`), dan tampilan struk (`/transaksi/<id>`). |
| **Bayu Aji Yuwono (312310492)** | Pengembangan Export Excel 3 worksheet (`Rekap per Produk`), pembaruan tema visual UI (`style.css`, `base.html`, seluruh template), pengujian 14 skenario wajib, dan penyusunan dokumentasi `README.md`. |

---

## Fitur Utama & Fitur Tambahan

### Fitur Utama (Dipertahankan)
- **Dashboard (`/`)**: Total jenis produk, total stok, jumlah transaksi hari ini, pendapatan hari ini, daftar produk stok rendah (`<= 5`), dan 5 transaksi terakhir.
- **Manajemen Kategori (`/kategori`)**: Tambah, ubah, dan hapus kategori (dengan proteksi agar kategori yang masih dipakai produk tidak dapat dihapus).
- **Manajemen Produk (`/produk`)**: CRUD produk lengkap, pencarian teks, filter kategori, filter stok rendah, pengurutan aman, konfirmasi hapus, dan proteksi hapus bila sudah memiliki riwayat transaksi.
- **Kasir (`/kasir` & `/kasir/checkout`)**: Keranjang belanja interaktif, pengecekan stok ulang di backend, pengurangan stok atomik, serta pencatatan riwayat transaksi.
- **Riwayat & Struk Transaksi (`/transaksi`, `/transaksi/<id>`)**: Filter berdasarkan kode transaksi dan rentang tanggal, tampilan struk siap cetak (`window.print()`).
- **Backup Database (`/backup`)**: Pembuatan salinan database SQLite yang konsisten menggunakan `Connection.backup()` serta fitur unduh file `.db`.

### Fitur Tambahan yang Dikembangkan
1. **Kolom `supplier` pada Produk**: Menyimpan nama pemasok setiap produk (`TEXT NOT NULL DEFAULT 'Umum'`), terintegrasi pada form tambah/edit, tabel produk, pencarian cepat, dan laporan Excel.
2. **Filter Rentang Harga di `/produk`**: Menyaring produk berdasarkan `harga_min` dan `harga_max` (Rupiah) menggunakan parameterized query `?` lengkap dengan validasi input dan tombol reset.
3. **5 Produk Terlaris di Dashboard (`/`)**: Menampilkan peringkat 5 produk dengan penjualan tertinggi menggunakan `INNER JOIN`, `SUM()`, `GROUP BY`, `ORDER BY`, dan `LIMIT 5`.
4. **Diskon Transaksi (Nominal Rupiah)**: Input diskon di halaman `/kasir` dengan perhitungan subtotal, total akhir, dan estimasi kembalian real-time, divalidasi ketat di backend (tidak boleh negatif dan tidak boleh melebihi subtotal), tersimpan di kolom `subtotal_harga` & `diskon`, serta tercetak di struk `/transaksi/<id>`.
5. **Worksheet Ke-3 Export Excel (`Rekap per Produk`)**: Ekspor Excel di `/transaksi/export` kini berisi 3 sheet: `Ringkasan Transaksi`, `Detail Penjualan`, dan `Rekap per Produk` (rekap total unit terjual dan total pendapatan per produk menggunakan `GROUP BY`).
6. **Pembaruan Identitas Visual (Tema Emerald Slate)**: Warna hijau zamrud gelap (`#0f2926` / `#0f6b5e`), tipografi *Plus Jakarta Sans*, angka tabular (`tabular-nums`) untuk keterbacaan nominal Rupiah, indikator menu aktif di sidebar, empty state informatif, serta tata letak tabel yang rapi pada layar laptop.

---

## Perubahan Database

Seluruh perubahan skema terdapat pada `schema.sql` dan diterapkan secara aman serta idempotent melalui `init_db.py`:

1. **Tabel `produk`**:
   - Menambahkan kolom `supplier TEXT NOT NULL DEFAULT 'Umum'`.
   - Seluruh 15 produk awal pada `init_db.py` dilengkapi nama supplier dan dimasukkan dengan `INSERT OR IGNORE` agar menjalankan `python init_db.py` berulang kali tidak menimbulkan duplikasi data.
2. **Tabel `transaksi`**:
   - Menambahkan kolom `subtotal_harga INTEGER NOT NULL DEFAULT 0 CHECK (subtotal_harga >= 0)`.
   - Menambahkan kolom `diskon INTEGER NOT NULL DEFAULT 0 CHECK (diskon >= 0 AND diskon <= subtotal_harga)`.
   - Kolom `total_harga` menyimpan hasil akhir `subtotal_harga - diskon`.
3. **Kompatibilitas Database Lama**:
   - Fungsi `ensure_columns()` di `init_db.py` memeriksa metadata tabel melalui `PRAGMA table_info(...)` dan menambahkan kolom baru via `ALTER TABLE` jika file `database/smartpos.db` versi sebelumnya sudah ada.

Relasi antar tabel tetap terjaga dengan `PRAGMA foreign_keys = ON`:
- `kategori (1) — (N) produk` (`ON DELETE RESTRICT ON UPDATE CASCADE`)
- `transaksi (1) — (N) detail_transaksi` (`ON DELETE RESTRICT`)
- `produk (1) — (N) detail_transaksi` (`ON DELETE RESTRICT`)

---

## Penjelasan Query SQL Penting

Semua query yang menerima input pengguna memakai **parameterized query** dengan placeholder `?`.

1. **Filter Rentang Harga & Pencarian Produk (`/produk`)**:
   ```sql
   SELECT p.*, k.nama_kategori
   FROM produk p
   INNER JOIN kategori k ON p.kategori_id = k.id
   WHERE (p.kode_produk LIKE ? OR p.nama_produk LIKE ? OR p.supplier LIKE ?)
     AND p.kategori_id = ?
     AND p.harga >= ?
     AND p.harga <= ?
   ORDER BY p.nama_produk ASC
   ```
   Menggabungkan tabel `produk` dan `kategori` menggunakan `INNER JOIN`, menyaring kata kunci, kategori, serta rentang harga secara aman lewat parameter `?`, dan mengurutkan berdasarkan whitelist kolom.

2. **5 Produk Terlaris di Dashboard (`/`)**:
   ```sql
   SELECT
       p.id, p.kode_produk, p.nama_produk, p.supplier, k.nama_kategori,
       SUM(d.jumlah) AS total_terjual,
       SUM(d.subtotal) AS total_pendapatan
   FROM detail_transaksi d
   INNER JOIN produk p ON p.id = d.produk_id
   INNER JOIN kategori k ON k.id = p.kategori_id
   GROUP BY p.id, p.kode_produk, p.nama_produk, p.supplier, k.nama_kategori
   ORDER BY total_terjual DESC, total_pendapatan DESC
   LIMIT ?
   ```
   Mengakumulasi jumlah unit terjual dan pendapatan tiap produk dari seluruh riwayat `detail_transaksi`, mengelompokkan per produk, mengurutkan dari yang tertinggi, lalu membatasi 5 baris teratas.

3. **Checkout Atomik dengan Diskon (`/kasir/checkout`)**:
   - Memulai transaksi dengan `BEGIN IMMEDIATE` untuk mencegah konflik penulisan stok.
   - Membaca harga dan stok aktual langsung dari database (`SELECT * FROM produk WHERE id = ?`).
   - Memvalidasi `diskon >= 0`, `diskon <= subtotal`, dan `jumlah_bayar >= total`.
   - Menyimpan header transaksi (`INSERT INTO transaksi ...`) dan setiap item (`INSERT INTO detail_transaksi ...`).
   - Mengurangi stok secara aman:
     ```sql
     UPDATE produk SET stok = stok - ? WHERE id = ? AND stok >= ?
     ```
   - Memanggil `db.commit()` jika seluruh langkah sukses, atau `db.rollback()` jika terjadi kegagalan di tengah proses.

4. **Rekap per Produk untuk Export Excel (`/transaksi/export`)**:
   ```sql
   SELECT
       p.kode_produk, d.nama_produk, k.nama_kategori, p.supplier,
       SUM(d.jumlah) AS total_terjual,
       SUM(d.subtotal) AS total_pendapatan
   FROM detail_transaksi d
   INNER JOIN transaksi t ON t.id = d.transaksi_id
   INNER JOIN produk p ON p.id = d.produk_id
   INNER JOIN kategori k ON k.id = p.kategori_id
   WHERE t.id IN (?, ?, ...)
   GROUP BY p.id, p.kode_produk, d.nama_produk, k.nama_kategori, p.supplier
   ORDER BY total_terjual DESC, total_pendapatan DESC
   ```
   Menghasilkan data agregasi untuk worksheet ke-3 `"Rekap per Produk"` sesuai rentang filter transaksi yang dipilih pengguna.

---

## Cara Instalasi & Menjalankan

### Windows (PowerShell / Command Prompt)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python init_db.py
python app.py
```

*(Jika menggunakan Command Prompt `cmd.exe`, aktifkan environment dengan `.venv\Scripts\activate.bat`.)*

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python init_db.py
python app.py
```

Buka browser dan akses **`http://127.0.0.1:5000`**.

---

## Cara Menguji 14 Skenario Wajib

| No | Skenario Pengujian | Langkah Pengujian | Hasil yang Diharapkan |
|---:|---|---|---|
| 1 | **Inisialisasi Database Idempotent** | Jalankan `python init_db.py` sebanyak 2 kali berturut-turut. | Tidak ada error; jumlah tetap 5 kategori dan 15 produk tanpa duplikasi. |
| 2 | **Tambah & Edit Kategori** | Buka `/kategori`, tambahkan kategori baru (mis. `Camilan`), lalu ubah namanya. | Kategori tersimpan, jumlah produk tampil `0`, perubahan nama tersimpan. |
| 3 | **Proteksi Hapus Kategori Terpakai** | Klik **Hapus** pada kategori `Minuman` (yang punya produk) dan konfirmasi dialog. | Muncul pesan error bahwa kategori masih digunakan produk; data tidak terhapus. |
| 4 | **Tambah Produk dengan Supplier** | Buka `/produk/tambah`, isi kode unik, nama, kategori, supplier (mis. `PT Maju Bersama`), harga integer, dan stok. | Produk muncul di tabel `/produk` lengkap dengan nama supplier dan format Rupiah. |
| 5 | **Edit Produk & Supplier** | Klik **Edit** pada salah satu produk di `/produk`, ubah supplier, harga, atau stok, lalu simpan. | Data produk terbarui di tabel `/produk`. |
| 6 | **Filter Rentang Harga (`harga_min` & `harga_max`)** | Di `/produk`, isi `Harga Min = 5000` dan `Harga Max = 15000`, klik **Terapkan Filter**. | Hanya produk dengan harga Rp5.000–Rp15.000 yang tampil; jika rentang tidak ada yang cocok, tampil empty state. |
| 7 | **Pencarian, Kategori, Stok Rendah & Sorting** | Di `/produk`, uji pencarian kata kunci, filter kategori, centang stok rendah (`<= 5`), dan ubah urutan harga. | Daftar produk tersaring dan terurut sesuai pilihan. |
| 8 | **Transaksi Kasir Valid dengan Diskon** | Buka `/kasir`, pilih beberapa produk, isi `Diskon = 2000`, isi `Jumlah Bayar >= Total`, klik **Simpan Transaksi**. | Transaksi tersimpan, diarahkan ke struk `/transaksi/<id>` yang menampilkan Subtotal, Diskon, Total, Bayar, Kembalian, dan stok produk berkurang. |
| 9 | **Validasi Diskon Negatif / Melebihi Subtotal** | Kirim POST `/kasir/checkout` dengan `diskon = -1000` atau `diskon > subtotal` (mis. lewat dev tools/request). | Backend menolak transaksi, memanggil `rollback()`, stok tidak berkurang, dan pesan error tampil. |
| 10 | **Validasi Stok Tidak Cukup & Pembayaran Kurang** | Uji checkout dengan jumlah melebihi stok atau `jumlah_bayar < total`. | Transaksi dibatalkan (`rollback()`), pesan error tampil, stok tidak berubah. |
| 11 | **Proteksi Hapus Produk Bertransaksi** | Buka `/produk`, coba hapus produk yang baru saja dibeli pada skenario 8. | Muncul pesan error bahwa produk memiliki riwayat transaksi dan tidak dapat dihapus. |
| 12 | **Dashboard & 5 Produk Terlaris** | Buka `/` setelah melakukan beberapa transaksi. | Kartu statistik hari ini bertambah, 5 transaksi terakhir muncul, dan tabel **5 Produk Terlaris** menampilkan peringkat berdasarkan `SUM(jumlah)`. |
| 13 | **Filter Riwayat & Export Excel (3 Worksheet)** | Buka `/transaksi`, filter berdasarkan tanggal/kode, lalu klik **Export Excel (3 Sheet)**. | File `.xlsx` terunduh dan memiliki 3 worksheet: `Ringkasan Transaksi`, `Detail Penjualan`, dan `Rekap per Produk` dengan format Rupiah dan rumus `=SUM(...)`. |
| 14 | **Backup & Download Database** | Buka `/backup`, klik **Buat Backup Database**, lalu klik **Download** pada file backup terbaru. | File `.db` baru muncul dengan waktu pembuatan terbaca jelas dan berhasil diunduh. |

---

## Screenshot / Bukti Pengujian

Seluruh bukti pengujian 14 skenario wajib tersimpan di folder `screenshots/`:

### 1. Inisialisasi Database Idempotent (`init_db.py`)
![Inisialisasi database dan seed data awal](screenshots/01_02_init_db_dan_seed.png)

### 2. Dashboard Awal (15 Produk)
![Dashboard menampilkan 15 produk awal](screenshots/02_dashboard_15_produk.png)

### 3. CRUD Produk (Tambah, Edit, dan Hapus)
![Tambah produk beserta supplier](<screenshots/03_crud_produk(Tambah).png>)
![Edit produk dan supplier](<screenshots/03_crud_produk(Edit).png>)
![Konfirmasi hapus produk](<screenshots/03_crud_produk(Hapus).png>)

### 4. Validasi Kode Produk Duplikat Ditolak
![Kode produk duplikat ditolak](screenshots/04_kode_duplikat_ditolak.png)

### 5. Pencarian dan Filter Rentang Harga (`harga_min` & `harga_max`)
![Pencarian dan filter rentang harga produk](screenshots/05_pencarian_filter_harga.png)

### 6. Transaksi Kasir dengan Diskon dan Struk Pembayaran
![Struk transaksi kasir 01](screenshots/06_transaksi_struk_01.png)
![Struk transaksi kasir 02](screenshots/06_transaksi_struk_02.png)

### 7. Pengurangan Stok Otomatis Setelah Transaksi
![Stok produk berkurang setelah transaksi](screenshots/07_stok_berkurang..png)

### 8. Validasi Stok Tidak Mencukupi
![Validasi stok tidak mencukupi](screenshots/08_stok_tidak_cukup..png)

### 9. Validasi Jumlah Pembayaran Kurang
![Validasi pembayaran kurang dari total](screenshots/09_pembayaran_kurang.png)

### 10. Rollback Transaksi Gagal
![Rollback transaksi ketika terjadi kesalahan](screenshots/10_rollback_transaksi.png)

### 11. Riwayat Harga Lama Tetap Terjaga Saat Harga Produk Diubah
![Ubah harga produk pada menu produk](<screenshots/11_riwayat_harga_lama_(ubah harga).png>)
![Riwayat transaksi tetap menyimpan harga lama](screenshots/11_riwayat_harga_lama.png)

### 12. Export Excel (3 Worksheet termasuk Rekap per Produk)
![Hasil export Excel laporan penjualan](screenshots/12_export_excel.png)

### 13. Backup Database SQLite
![Halaman backup database SQLite](screenshots/13_backup_database.png)

### 14. Dashboard 5 Produk Terlaris
![Dashboard menampilkan 5 produk terlaris](screenshots/14_dashboard_top5.png)

---

## Kendala & Solusi

1. **Kendala**: Database lama yang dibuat sebelum pengembangan tidak memiliki kolom `supplier`, `subtotal_harga`, dan `diskon`, sehingga berpotensi memicu error `sqlite3.OperationalError: no such column`.
   - **Solusi**: Menambahkan fungsi `ensure_columns()` pada `init_db.py` menggunakan `PRAGMA table_info(...)` dan `ALTER TABLE ... ADD COLUMN` agar migrasi skema berjalan otomatis dan tetap idempotent.
2. **Kendala**: Input diskon dari sisi frontend saja tidak aman karena pengguna dapat memodifikasi nilai form melalui Inspect Element.
   - **Solusi**: Menerapkan validasi ganda — perhitungan real-time di JavaScript untuk kenyamanan kasir, serta validasi ketat di backend (`/kasir/checkout`) dan constraint `CHECK (diskon >= 0 AND diskon <= subtotal_harga)` di level SQLite.
3. **Kendala**: Menjaga konsistensi pengurangan stok jika terjadi error di tengah penyimpanan beberapa item keranjang.
   - **Solusi**: Membungkus seluruh proses checkout dalam transaksi eksplisit `BEGIN IMMEDIATE`, memeriksa `updated.rowcount == 1`, lalu menjalankan `commit()` hanya jika semua berhasil atau `rollback()` saat terjadi pengecualian.
4. **Kendala**: Tabel produk dan riwayat transaksi menjadi padat saat kolom baru (`Supplier`, `Subtotal`, `Diskon`) ditambahkan pada layar laptop.
   - **Solusi**: Menggunakan pembungkus `.table-responsive`, angka rata kanan dengan `font-variant-numeric: tabular-nums`, dan pemformatan teks `text-nowrap` pada kolom kode serta nominal Rupiah.

---

## Jawaban 8 Pertanyaan Refleksi

### 1. Mengapa harga pada `detail_transaksi` perlu disimpan ulang?
Karena harga produk pada tabel `produk` dapat berubah sewaktu-waktu (misalnya kenaikan harga atau promo). Jika `detail_transaksi` hanya merujuk pada `produk.harga`, maka seluruh laporan penjualan dan struk masa lalu akan ikut berubah dan menjadi tidak akurat. Menyimpan *snapshot* `harga_satuan` dan `nama_produk` pada `detail_transaksi` menjamin integritas data historis akuntansi dan audit.

### 2. Apa perbedaan `commit()` dan `rollback()`?
- **`commit()`** menyimpan secara permanen seluruh perubahan data (INSERT, UPDATE, DELETE) yang dilakukan sejak transaksi dimulai ke dalam file database.
- **`rollback()`** membatalkan seluruh perubahan yang belum di-commit sejak awal transaksi dan mengembalikan database ke kondisi konsisten sebelumnya apabila terjadi error di tengah proses.

### 3. Mengapa input pengguna harus menggunakan parameterized query?
Parameterized query (menggunakan placeholder `?`) memisahkan struktur perintah SQL dari nilai data input pengguna. SQLite memperlakukan nilai parameter murni sebagai data literal, bukan kode SQL yang dieksekusi, sehingga mencegah serangan **SQL Injection** sekaligus menghindari kesalahan sintaks akibat karakter khusus seperti tanda kutip tunggal (`'`).

### 4. Mengapa stok harus diperiksa ulang di backend?
Validasi di frontend (HTML/JavaScript) mudah dilewati atau dimodifikasi oleh pengguna melalui browser DevTools, serta tidak mengetahui perubahan stok terbaru yang mungkin terjadi beberapa detik sebelumnya. Pemeriksaan ulang stok di backend di dalam transaksi `BEGIN IMMEDIATE` (beserta `WHERE id = ? AND stok >= ?`) memastikan stok tidak pernah menjadi negatif dan integritas inventori selalu terjaga.

### 5. Apa manfaat `INNER JOIN` pada aplikasi ini?
`INNER JOIN` memungkinkan penggabungan data yang saling berelasi dari beberapa tabel ternormalisasi dalam satu query yang efisien tanpa duplikasi data. Pada SmartPOS, `INNER JOIN` dipakai untuk menampilkan nama kategori pada daftar produk, menampilkan kode produk pada struk detail transaksi, serta menggabungkan `detail_transaksi`, `produk`, dan `kategori` untuk menghitung **5 Produk Terlaris** dan **Rekap per Produk** pada ekspor Excel.

### 6. Apa risiko menyalin database aktif menggunakan copy file biasa?
Menyalin file `.db` secara langsung saat database sedang diakses atau ditulis berisiko menghasilkan file salinan yang **korup atau tidak konsisten** (misalnya sebagian halaman data sudah berubah sementara sebagian lainnya belum, atau file jurnal/WAL tidak ikut tersalin secara utuh). Menggunakan API resmi SQLite `Connection.backup()` menjamin salinan diambil secara aman dan konsisten melalui mekanisme penguncian internal SQLite.

### 7. Fitur apa yang paling sulit dibuat dan mengapa?
Fitur **Checkout dengan Diskon Transaksi (`/kasir/checkout`)** merupakan bagian paling menantang karena melibatkan sinkronisasi antara kalkulasi interaktif di frontend (subtotal, diskon, total akhir, kembalian) dan integritas transaksi atomik di backend. Backend harus memvalidasi format angka, memastikan diskon tidak negatif dan tidak melebihi subtotal, mengecek ulang stok seluruh item dalam keranjang, menyimpan header beserta detail transaksi, mengurangi stok, serta memastikan seluruh operasi otomatis di-`rollback()` bila salah satu langkah gagal.

### 8. Jika aplikasi dikembangkan untuk banyak kasir, apa yang perlu diperbaiki?
Beberapa peningkatan penting untuk mendukung banyak kasir secara bersamaan:
1. **Autentikasi & Hak Akses (Role-Based Access Control)**: Menambahkan akun pengguna (Admin vs Kasir) serta mencatat `kasir_id` pada setiap transaksi untuk audit shift.
2. **Manajemen Konkurensi Database**: Mengaktifkan mode `WAL` (*Write-Ahead Logging*) dan `busy_timeout` pada SQLite, atau bermigrasi ke DBMS client-server (seperti PostgreSQL) bila beban transaksi bersamaan sangat tinggi.
3. **Keamanan Aplikasi**: Menggunakan `SECRET_KEY` yang kuat dari environment variable, proteksi CSRF pada form POST, serta HTTPS pada jaringan lokal/produksi.
4. **Manajemen Shift & Audit Log**: Menambahkan fitur buka/tutup kasir (*cash drawer reconciliation*), pencatatan log aktivitas perubahan harga/stok, dan dukungan restore backup yang terotorisasi.

---

Referensi: *Automate the Boring Stuff with Python, 3rd Edition*, Chapter 16 — SQLite Databases.
