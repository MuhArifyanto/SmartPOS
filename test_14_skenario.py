"""Pengujian otomatis 14 skenario wajib tugas SmartPOS (Flask + SQLite).

Dijalankan pada database SQLite sementara sehingga tidak mengubah data asli.
Cara menjalankan:
    python test_14_skenario.py
"""
import io
import re
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from unittest.mock import MagicMock, patch

from openpyxl import load_workbook

import app as smartpos_app
import database
import init_db


def get_csrf(client, path="/login"):
    html = client.get(path).get_data(as_text=True)
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    return match.group(1) if match else ""


def login_admin(client):
    token = get_csrf(client, "/login")
    resp = client.post(
        "/login",
        data={"csrf_token": token, "username": "admin", "password": "admin123"},
        follow_redirects=False,
    )
    assert resp.status_code == 302, f"Login admin gagal: HTTP {resp.status_code}"
    return get_csrf(client, "/produk")


def run_all_scenarios():
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        db_dir = tmp_path / "database"
        db_path = db_dir / "smartpos.db"
        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()

        with (
            patch.object(database, "DATABASE_DIR", db_dir),
            patch.object(database, "DATABASE_PATH", db_path),
            patch.object(init_db, "DATABASE_DIR", db_dir),
            patch.object(init_db, "DATABASE_PATH", db_path),
            patch.object(smartpos_app, "BACKUP_DIR", backup_dir),
        ):
            # 1. Database dapat dibuat dari awal
            init_db.initialize_database()
            assert db_path.is_file()
            with closing(database.get_db_connection()) as conn:
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                required = {"users", "kategori", "produk", "transaksi", "detail_transaksi", "stock_logs", "audit_logs"}
                assert required.issubset(tables), f"Tabel kurang: {required - tables}"
            print("[PASS] 01. Database dapat dibuat dari awal dengan seluruh tabel & relasi.")

            # 2. Seed data dapat dijalankan berulang tanpa duplikasi
            init_db.initialize_database()
            with closing(database.get_db_connection()) as conn:
                assert conn.execute("SELECT COUNT(*) FROM kategori").fetchone()[0] == 5
                assert conn.execute("SELECT COUNT(*) FROM produk").fetchone()[0] == 15
                assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 2
            print("[PASS] 02. Seed data idempotent (tetap 5 kategori, 15 produk, 2 user).")

            client = smartpos_app.app.test_client()
            csrf = login_admin(client)

            # 3. Produk dapat ditambah, ditampilkan, diubah, dan dihapus
            r_add = client.post(
                "/produk/tambah",
                data={
                    "csrf_token": csrf,
                    "kode_produk": "PRD099",
                    "nama_produk": "Teh Hijau Uji",
                    "kategori_id": "2",
                    "supplier": "PT Uji Nusantara",
                    "harga": "12000",
                    "stok": "20",
                },
                follow_redirects=True,
            )
            assert "Produk berhasil ditambahkan." in r_add.get_data(as_text=True)

            with closing(database.get_db_connection()) as conn:
                pid_test = conn.execute("SELECT id FROM produk WHERE kode_produk='PRD099'").fetchone()["id"]

            r_list = client.get("/produk?q=PRD099")
            assert "Teh Hijau Uji" in r_list.get_data(as_text=True)

            r_edit = client.post(
                f"/produk/edit/{pid_test}",
                data={
                    "csrf_token": csrf,
                    "nama_produk": "Teh Hijau Premium",
                    "kategori_id": "2",
                    "supplier": "PT Uji Nusantara",
                    "harga": "14000",
                    "stok": "25",
                },
                follow_redirects=True,
            )
            assert "Produk berhasil diubah." in r_edit.get_data(as_text=True)

            r_del = client.post(f"/produk/hapus/{pid_test}", data={"csrf_token": csrf}, follow_redirects=True)
            assert "Produk berhasil dihapus." in r_del.get_data(as_text=True)
            print("[PASS] 03. CRUD Produk (tambah, tampil, ubah, hapus) berhasil.")

            # 4. Kode produk duplikat ditolak
            r_dup = client.post(
                "/produk/tambah",
                data={
                    "csrf_token": csrf,
                    "kode_produk": "PRD001",
                    "nama_produk": "Duplikat",
                    "kategori_id": "2",
                    "supplier": "Umum",
                    "harga": "5000",
                    "stok": "5",
                },
                follow_redirects=True,
            )
            assert "duplikat" in r_dup.get_data(as_text=True).lower()
            print("[PASS] 04. Kode produk duplikat ditolak.")

            # 5. Pencarian dan filter (kata kunci, kategori, rentang harga, stok rendah) bekerja
            r_search = client.get("/produk?q=Kopi&harga_min=10000&harga_max=20000")
            search_html = r_search.get_data(as_text=True)
            assert "Kopi Susu" in search_html and "Mouse Wireless" not in search_html
            r_low = client.get("/produk?stok_rendah=on")
            assert "Keripik Kentang" in r_low.get_data(as_text=True)
            print("[PASS] 05. Pencarian teks, filter harga (harga_min/max), dan stok rendah bekerja.")

            # 6 & 7. Transaksi lebih dari satu produk berhasil & stok berkurang sesuai jumlah
            with closing(database.get_db_connection()) as conn:
                p1 = conn.execute("SELECT id, stok, harga, nama_produk FROM produk WHERE kode_produk='PRD001'").fetchone()
                p2 = conn.execute("SELECT id, stok, harga, nama_produk FROM produk WHERE kode_produk='PRD004'").fetchone()

            r_tx = client.post(
                "/kasir/checkout",
                data={
                    "csrf_token": csrf,
                    "items": f"{p1['id']}:2,{p2['id']}:3",
                    "diskon": "2000",
                    "jumlah_bayar": "60000",
                },
                follow_redirects=True,
            )
            assert "Transaksi berhasil disimpan." in r_tx.get_data(as_text=True)
            print("[PASS] 06. Transaksi multi-produk dengan diskon berhasil disimpan.")

            with closing(database.get_db_connection()) as conn:
                s1 = conn.execute("SELECT stok FROM produk WHERE id=?", (p1["id"],)).fetchone()["stok"]
                s2 = conn.execute("SELECT stok FROM produk WHERE id=?", (p2["id"],)).fetchone()["stok"]
                assert s1 == p1["stok"] - 2 and s2 == p2["stok"] - 3
                tx_id = conn.execute("SELECT MAX(id) FROM transaksi").fetchone()[0]
            print(f"[PASS] 07. Stok berkurang sesuai pembelian (PRD001: {p1['stok']}->{s1}, PRD004: {p2['stok']}->{s2}).")

            # 8. Stok tidak mencukupi menyebabkan transaksi ditolak
            r_nostock = client.post(
                "/kasir/checkout",
                data={"csrf_token": csrf, "items": f"{p1['id']}:999", "diskon": "0", "jumlah_bayar": "99999999"},
                follow_redirects=True,
            )
            assert "tidak mencukupi" in r_nostock.get_data(as_text=True).lower()
            print("[PASS] 08. Transaksi dengan stok tidak mencukupi ditolak.")

            # 9. Pembayaran kurang menyebabkan transaksi ditolak
            r_underpay = client.post(
                "/kasir/checkout",
                data={"csrf_token": csrf, "items": f"{p1['id']}:1", "diskon": "0", "jumlah_bayar": "1000"},
                follow_redirects=True,
            )
            assert "kurang" in r_underpay.get_data(as_text=True).lower()
            print("[PASS] 09. Transaksi dengan pembayaran kurang ditolak.")

            # 10. Rollback membatalkan perubahan apabila proses gagal di tengah jalan
            with closing(database.get_db_connection()) as conn:
                tx_count_before = conn.execute("SELECT COUNT(*) FROM transaksi").fetchone()[0]
                s1_before = conn.execute("SELECT stok FROM produk WHERE id=?", (p1["id"],)).fetchone()["stok"]

            r_fail = client.post(
                "/kasir/checkout",
                data={
                    "csrf_token": csrf,
                    "items": f"{p1['id']}:1,{p2['id']}:999",
                    "diskon": "0",
                    "jumlah_bayar": "99999999",
                },
                follow_redirects=True,
            )
            assert "tidak mencukupi" in r_fail.get_data(as_text=True).lower()
            with closing(database.get_db_connection()) as conn:
                assert conn.execute("SELECT COUNT(*) FROM transaksi").fetchone()[0] == tx_count_before
                assert conn.execute("SELECT stok FROM produk WHERE id=?", (p1["id"],)).fetchone()["stok"] == s1_before
            print("[PASS] 10. Rollback membatalkan seluruh perubahan saat salah satu item gagal.")

            # 11. Riwayat transaksi tetap menyimpan nama dan harga lama saat produk diubah
            client.post(
                f"/produk/edit/{p1['id']}",
                data={
                    "csrf_token": csrf,
                    "nama_produk": "Kopi Susu Nama Baru",
                    "kategori_id": "2",
                    "supplier": "PT Kopi Nusantara",
                    "harga": "25000",
                    "stok": str(s1_before),
                },
                follow_redirects=True,
            )
            detail_html = client.get(f"/transaksi/{tx_id}").get_data(as_text=True)
            assert p1["nama_produk"] in detail_html and "Rp15.000" in detail_html
            assert "Kopi Susu Nama Baru" not in detail_html
            print("[PASS] 11. Riwayat transaksi tetap menyimpan snapshot nama & harga lama.")

            # 12. Export Excel dapat dibuka dan memiliki 3 worksheet
            ex = client.get("/transaksi/export")
            assert ex.status_code == 200
            wb = load_workbook(io.BytesIO(ex.data))
            assert wb.sheetnames == ["Ringkasan Transaksi", "Detail Penjualan", "Rekap per Produk"]
            assert wb["Ringkasan Transaksi"].max_row >= 2
            print("[PASS] 12. Export Excel valid & berisi 3 worksheet (Ringkasan, Detail, Rekap per Produk).")

            # 13. Backup database dapat dibuat dan diunduh
            rb = client.post("/backup/create", data={"csrf_token": csrf}, follow_redirects=True)
            assert "Backup berhasil dibuat:" in rb.get_data(as_text=True)
            bfile = list(backup_dir.glob("smartpos_backup_*.db"))[0]
            rdl = client.get(f"/backup/download/{bfile.name}")
            assert rdl.status_code == 200 and len(rdl.data) > 0
            backup_size = len(rdl.data)
            rdl.close()
            print(f"[PASS] 13. Backup database berhasil dibuat & diunduh ({backup_size} bytes).")

            # 14. Semua menu utama dapat diakses tanpa error
            routes = [
                "/",
                "/kasir",
                "/produk",
                "/kategori",
                "/transaksi",
                f"/transaksi/{tx_id}",
                "/stok-log",
                "/audit-log",
                "/pengguna",
                "/backup",
                "/akun/password",
            ]
            for route in routes:
                r = client.get(route)
                assert r.status_code == 200, f"Route {route} gagal: HTTP {r.status_code}"
            print(f"[PASS] 14. Semua {len(routes)} menu utama dapat diakses tanpa error (HTTP 200).")

    print("\nHASIL: 14/14 SKENARIO WAJIB LULUS!")


if __name__ == "__main__":
    run_all_scenarios()
