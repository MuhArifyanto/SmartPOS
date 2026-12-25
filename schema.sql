-- MATERI 2: CREATE TABLE dan constraint
-- MATERI 9: PRIMARY KEY dan FOREIGN KEY
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS kategori (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nama_kategori TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS produk (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kode_produk TEXT NOT NULL UNIQUE,
    nama_produk TEXT NOT NULL,
    kategori_id INTEGER NOT NULL,
    supplier TEXT NOT NULL DEFAULT 'Umum',
    harga INTEGER NOT NULL CHECK (harga >= 0),
    stok INTEGER NOT NULL CHECK (stok >= 0),
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (kategori_id) REFERENCES kategori(id) ON DELETE RESTRICT ON UPDATE CASCADE
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    nama_lengkap TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'kasir')),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS transaksi (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kode_transaksi TEXT NOT NULL UNIQUE,
    tanggal_transaksi TEXT NOT NULL,
    user_id INTEGER,
    kasir_nama TEXT,
    subtotal_harga INTEGER NOT NULL DEFAULT 0 CHECK (subtotal_harga >= 0),
    diskon INTEGER NOT NULL DEFAULT 0 CHECK (diskon >= 0 AND diskon <= subtotal_harga),
    total_harga INTEGER NOT NULL CHECK (total_harga >= 0),
    jumlah_bayar INTEGER NOT NULL CHECK (jumlah_bayar >= total_harga),
    kembalian INTEGER NOT NULL CHECK (kembalian >= 0),
    status TEXT NOT NULL DEFAULT 'SELESAI' CHECK (status IN ('SELESAI', 'VOID')),
    void_reason TEXT,
    void_at TEXT,
    void_by TEXT,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS detail_transaksi (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    transaksi_id INTEGER NOT NULL,
    produk_id INTEGER NOT NULL,
    nama_produk TEXT NOT NULL,
    harga_satuan INTEGER NOT NULL CHECK (harga_satuan >= 0),
    jumlah INTEGER NOT NULL CHECK (jumlah > 0),
    subtotal INTEGER NOT NULL CHECK (subtotal >= 0),
    FOREIGN KEY (transaksi_id) REFERENCES transaksi(id) ON DELETE RESTRICT,
    FOREIGN KEY (produk_id) REFERENCES produk(id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS stock_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    produk_id INTEGER NOT NULL,
    user_id INTEGER,
    tipe TEXT NOT NULL CHECK (tipe IN ('MASUK', 'KELUAR', 'KOREKSI', 'PENJUALAN', 'VOID')),
    perubahan INTEGER NOT NULL,
    stok_sebelum INTEGER NOT NULL CHECK (stok_sebelum >= 0),
    stok_sesudah INTEGER NOT NULL CHECK (stok_sesudah >= 0),
    referensi TEXT,
    catatan TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (produk_id) REFERENCES produk(id) ON DELETE RESTRICT,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    username TEXT NOT NULL,
    aksi TEXT NOT NULL,
    entitas TEXT NOT NULL,
    entitas_id TEXT,
    detail TEXT,
    ip_address TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_transaksi_tanggal ON transaksi(tanggal_transaksi);
CREATE INDEX IF NOT EXISTS idx_produk_kategori ON produk(kategori_id);
CREATE INDEX IF NOT EXISTS idx_detail_transaksi ON detail_transaksi(transaksi_id);
CREATE INDEX IF NOT EXISTS idx_detail_produk ON detail_transaksi(produk_id);
CREATE INDEX IF NOT EXISTS idx_stock_logs_produk ON stock_logs(produk_id);
CREATE INDEX IF NOT EXISTS idx_stock_logs_created ON stock_logs(created_at);
CREATE INDEX IF NOT EXISTS idx_audit_logs_created ON audit_logs(created_at);
CREATE INDEX IF NOT EXISTS idx_audit_logs_user ON audit_logs(user_id);
