"""Membuat schema dan mengisi data awal tanpa mengganggu data yang sudah ada."""
import sqlite3
from pathlib import Path
from werkzeug.security import generate_password_hash
from database import DATABASE_PATH, DATABASE_DIR

CATEGORIES = ["Makanan", "Minuman", "Alat Tulis", "Elektronik", "Kebutuhan Harian"]

DEFAULT_USERS = [
    ("admin", "Administrator", "admin123", "admin"),
    ("kasir", "Kasir Utama", "kasir123", "kasir"),
]

# Format: (kode_produk, nama_produk, nama_kategori, supplier, harga, stok)
PRODUCTS = [
    ("PRD001", "Kopi Susu", "Minuman", "PT Kopi Nusantara", 15000, 30),
    ("PRD002", "Americano", "Minuman", "PT Kopi Nusantara", 12000, 25),
    ("PRD003", "Air Mineral", "Minuman", "CV Sumber Segar", 5000, 50),
    ("PRD004", "Roti Cokelat", "Makanan", "Toko Roti Bahagia", 8000, 20),
    ("PRD005", "Pulpen", "Alat Tulis", "PT Alat Tulis Jaya", 3000, 100),
    ("PRD006", "Buku Tulis", "Alat Tulis", "PT Alat Tulis Jaya", 7000, 60),
    ("PRD007", "Pensil 2B", "Alat Tulis", "PT Alat Tulis Jaya", 2500, 80),
    ("PRD008", "Penghapus", "Alat Tulis", "Umum", 2000, 70),
    ("PRD009", "Keyboard USB", "Elektronik", "CV Techindo Mandiri", 85000, 12),
    ("PRD010", "Mouse Wireless", "Elektronik", "CV Techindo Mandiri", 120000, 8),
    ("PRD011", "Flashdisk 32GB", "Elektronik", "CV Techindo Mandiri", 75000, 15),
    ("PRD012", "Mi Instan", "Kebutuhan Harian", "PT Sembako Makmur", 3500, 45),
    ("PRD013", "Tisu Wajah", "Kebutuhan Harian", "PT Sembako Makmur", 11000, 18),
    ("PRD014", "Sabun Mandi", "Kebutuhan Harian", "PT Sembako Makmur", 6000, 35),
    ("PRD015", "Keripik Kentang", "Makanan", "Toko Roti Bahagia", 10000, 5),
]


def ensure_columns(connection):
    """Menambahkan kolom baru secara aman apabila database lama sudah pernah dibuat."""
    produk_cols = {row[1] for row in connection.execute("PRAGMA table_info(produk)").fetchall()}
    if "supplier" not in produk_cols:
        connection.execute("ALTER TABLE produk ADD COLUMN supplier TEXT NOT NULL DEFAULT 'Umum'")

    transaksi_cols = {row[1] for row in connection.execute("PRAGMA table_info(transaksi)").fetchall()}
    if "subtotal_harga" not in transaksi_cols:
        connection.execute("ALTER TABLE transaksi ADD COLUMN subtotal_harga INTEGER NOT NULL DEFAULT 0")
        connection.execute("UPDATE transaksi SET subtotal_harga = total_harga WHERE subtotal_harga = 0")
    if "diskon" not in transaksi_cols:
        connection.execute("ALTER TABLE transaksi ADD COLUMN diskon INTEGER NOT NULL DEFAULT 0")
    if "user_id" not in transaksi_cols:
        connection.execute("ALTER TABLE transaksi ADD COLUMN user_id INTEGER REFERENCES users(id) ON DELETE SET NULL")
    if "kasir_nama" not in transaksi_cols:
        connection.execute("ALTER TABLE transaksi ADD COLUMN kasir_nama TEXT")
    if "status" not in transaksi_cols:
        connection.execute(
            "ALTER TABLE transaksi ADD COLUMN status TEXT NOT NULL DEFAULT 'SELESAI' CHECK (status IN ('SELESAI', 'VOID'))"
        )
    if "void_reason" not in transaksi_cols:
        connection.execute("ALTER TABLE transaksi ADD COLUMN void_reason TEXT")
    if "void_at" not in transaksi_cols:
        connection.execute("ALTER TABLE transaksi ADD COLUMN void_at TEXT")
    if "void_by" not in transaksi_cols:
        connection.execute("ALTER TABLE transaksi ADD COLUMN void_by TEXT")

    connection.execute("CREATE INDEX IF NOT EXISTS idx_transaksi_status ON transaksi(status)")


def initialize_database():
    DATABASE_DIR.mkdir(exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH)
    connection.execute("PRAGMA foreign_keys = ON")
    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")

    # MATERI 2: Membuat tabel dan index bila belum ada
    connection.executescript(schema)
    ensure_columns(connection)

    # MATERI 3: INSERT OR IGNORE menjaga script bersifat idempotent (tidak duplikat saat dijalankan ulang)
    for category in CATEGORIES:
        connection.execute(
            "INSERT OR IGNORE INTO kategori (nama_kategori) VALUES (?)",
            (category,),
        )

    for code, name, category, supplier, price, stock in PRODUCTS:
        connection.execute(
            """
            INSERT OR IGNORE INTO produk
                (kode_produk, nama_produk, kategori_id, supplier, harga, stok)
            VALUES
                (?, ?, (SELECT id FROM kategori WHERE nama_kategori = ?), ?, ?, ?)
            """,
            (code, name, category, supplier, price, stock),
        )

    for username, full_name, password, role in DEFAULT_USERS:
        connection.execute(
            """
            INSERT OR IGNORE INTO users (username, nama_lengkap, password_hash, role)
            VALUES (?, ?, ?, ?)
            """,
            (username, full_name, generate_password_hash(password), role),
        )

    # commit() menyimpan seluruh perubahan secara permanen.
    connection.commit()
    total_kategori = connection.execute("SELECT COUNT(*) FROM kategori").fetchone()[0]
    total_produk = connection.execute("SELECT COUNT(*) FROM produk").fetchone()[0]
    total_users = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    connection.close()
    print(f"Database siap: {DATABASE_PATH} ({total_kategori} kategori, {total_produk} produk, {total_users} user)")


if __name__ == "__main__":
    initialize_database()
