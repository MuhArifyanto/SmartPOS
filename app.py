import os
import sqlite3
from datetime import datetime
from pathlib import Path

from flask import Flask, flash, redirect, render_template, request, send_from_directory, url_for
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from database import BASE_DIR, DATABASE_PATH, get_db_connection

app = Flask(__name__)
app.secret_key = os.environ.get("SMARTPOS_SECRET_KEY", "smartpos-development-key")
EXPORT_DIR = BASE_DIR / "exports"
BACKUP_DIR = BASE_DIR / "backups"
EXPORT_DIR.mkdir(exist_ok=True)
BACKUP_DIR.mkdir(exist_ok=True)


def rupiah(value):
    """Format angka integer menjadi tampilan mata uang Rupiah."""
    return f"Rp{int(value or 0):,}".replace(",", ".")


def format_timestamp(ts):
    """Mengubah Unix timestamp file menjadi string tanggal yang mudah dibaca."""
    return datetime.fromtimestamp(ts).strftime("%d-%m-%Y %H:%M:%S")


app.jinja_env.filters["rupiah"] = rupiah
app.jinja_env.filters["format_timestamp"] = format_timestamp


@app.context_processor
def inject_globals():
    """Menyediakan informasi tanggal hari ini untuk seluruh template."""
    return {"today_label": datetime.now().strftime("%d %B %Y")}


def read_int(form, field, label, minimum=0, default=None):
    """Membaca dan memvalidasi input bilangan bulat dari form."""
    raw = form.get(field, "").strip()
    if raw == "" and default is not None:
        return default
    try:
        value = int(raw)
        if value < minimum:
            raise ValueError
        return value
    except (TypeError, ValueError):
        raise ValueError(f"{label} harus berupa angka bulat minimal {minimum}.")


@app.route("/")
def dashboard():
    db = get_db_connection()
    # Query statistik keseluruhan jenis produk dan akumulasi stok
    stats = db.execute(
        "SELECT COUNT(*) AS total_produk, COALESCE(SUM(stok), 0) AS total_stok FROM produk"
    ).fetchone()

    today = datetime.now().strftime("%Y-%m-%d")
    # Parameterized query (?) untuk menghitung jumlah transaksi dan total pendapatan hari ini
    today_stats = db.execute(
        """
        SELECT
            COUNT(*) AS jumlah,
            COALESCE(SUM(total_harga), 0) AS pendapatan
        FROM transaksi
        WHERE date(tanggal_transaksi) = ?
        """,
        (today,),
    ).fetchone()

    # INNER JOIN produk dengan kategori untuk menampilkan daftar produk berstok rendah (<= 5)
    low_stock = db.execute(
        """
        SELECT p.*, k.nama_kategori
        FROM produk p
        INNER JOIN kategori k ON k.id = p.kategori_id
        WHERE p.stok <= ?
        ORDER BY p.stok ASC, p.nama_produk ASC
        """,
        (5,),
    ).fetchall()

    # Mengambil 5 transaksi terbaru berdasarkan waktu transaksi
    latest = db.execute(
        "SELECT * FROM transaksi ORDER BY tanggal_transaksi DESC, id DESC LIMIT ?",
        (5,),
    ).fetchall()

    # Mengambil 5 Produk Terlaris menggunakan INNER JOIN, SUM(), GROUP BY, ORDER BY, dan LIMIT 5
    top_products = db.execute(
        """
        SELECT
            p.id,
            p.kode_produk,
            p.nama_produk,
            p.supplier,
            k.nama_kategori,
            SUM(d.jumlah) AS total_terjual,
            SUM(d.subtotal) AS total_pendapatan
        FROM detail_transaksi d
        INNER JOIN produk p ON p.id = d.produk_id
        INNER JOIN kategori k ON k.id = p.kategori_id
        GROUP BY p.id, p.kode_produk, p.nama_produk, p.supplier, k.nama_kategori
        ORDER BY total_terjual DESC, total_pendapatan DESC
        LIMIT ?
        """,
        (5,),
    ).fetchall()
    db.close()

    return render_template(
        "dashboard.html",
        title="Dashboard — SmartPOS",
        stats=stats,
        today_stats=today_stats,
        low_stock=low_stock,
        latest=latest,
        top_products=top_products,
    )


@app.route("/kategori")
def kategori():
    db = get_db_connection()
    # LEFT JOIN kategori dengan produk agar kategori tanpa produk tetap tampil dengan jumlah 0
    rows = db.execute(
        """
        SELECT k.*, COUNT(p.id) AS jumlah_produk
        FROM kategori k
        LEFT JOIN produk p ON p.kategori_id = k.id
        GROUP BY k.id
        ORDER BY k.nama_kategori ASC
        """
    ).fetchall()
    db.close()
    return render_template("kategori.html", title="Kategori — SmartPOS", categories=rows)


@app.post("/kategori/tambah")
def kategori_tambah():
    name = request.form.get("nama_kategori", "").strip()
    if not name:
        flash("Nama kategori wajib diisi.", "danger")
    else:
        db = get_db_connection()
        try:
            # Parameterized INSERT untuk mencegah SQL injection
            db.execute("INSERT INTO kategori (nama_kategori) VALUES (?)", (name,))
            db.commit()
            flash("Kategori berhasil ditambahkan.", "success")
        except sqlite3.IntegrityError:
            flash("Nama kategori sudah digunakan.", "danger")
        finally:
            db.close()
    return redirect(url_for("kategori"))


@app.post("/kategori/edit/<int:category_id>")
def kategori_edit(category_id):
    name = request.form.get("nama_kategori", "").strip()
    if not name:
        flash("Nama kategori tidak boleh kosong.", "danger")
        return redirect(url_for("kategori"))
    db = get_db_connection()
    try:
        db.execute(
            "UPDATE kategori SET nama_kategori = ? WHERE id = ?",
            (name, category_id),
        )
        db.commit()
        flash("Kategori berhasil diubah.", "success")
    except sqlite3.IntegrityError:
        flash("Nama kategori sudah digunakan.", "danger")
    finally:
        db.close()
    return redirect(url_for("kategori"))


@app.post("/kategori/hapus/<int:category_id>")
def kategori_hapus(category_id):
    db = get_db_connection()
    # Cek apakah kategori masih direferensikan oleh tabel produk sebelum dihapus
    used = db.execute(
        "SELECT COUNT(*) AS jumlah FROM produk WHERE kategori_id = ?",
        (category_id,),
    ).fetchone()["jumlah"]
    if used:
        flash("Kategori tidak dapat dihapus karena masih digunakan produk.", "danger")
    else:
        db.execute("DELETE FROM kategori WHERE id = ?", (category_id,))
        db.commit()
        flash("Kategori berhasil dihapus.", "success")
    db.close()
    return redirect(url_for("kategori"))


def product_form(product=None):
    db = get_db_connection()
    categories = db.execute("SELECT * FROM kategori ORDER BY nama_kategori ASC").fetchall()
    db.close()
    page_title = "Edit Produk — SmartPOS" if product else "Tambah Produk — SmartPOS"
    return render_template("produk_form.html", title=page_title, product=product, categories=categories)


@app.route("/produk")
def produk():
    keyword = request.args.get("q", "").strip()
    category = request.args.get("kategori", "").strip()
    low = request.args.get("stok_rendah", "")
    sort = request.args.get("sort", "nama")
    harga_min_raw = request.args.get("harga_min", "").strip()
    harga_max_raw = request.args.get("harga_max", "").strip()

    # Whitelist kolom pengurutan agar tidak rentan injeksi pada klausa ORDER BY
    allowed = {
        "nama": "p.nama_produk ASC",
        "harga_asc": "p.harga ASC",
        "harga_desc": "p.harga DESC",
        "stok": "p.stok ASC",
    }

    clauses, params = [], []
    if keyword:
        # Pencarian parameterized pada kode, nama produk, dan supplier
        clauses.append("(p.kode_produk LIKE ? OR p.nama_produk LIKE ? OR p.supplier LIKE ?)")
        like_term = f"%{keyword}%"
        params.extend([like_term, like_term, like_term])

    if category.isdigit():
        clauses.append("p.kategori_id = ?")
        params.append(int(category))

    if low:
        clauses.append("p.stok <= ?")
        params.append(5)

    # Filter rentang harga (harga_min dan harga_max) dengan parameterized query (?)
    harga_min_val = None
    harga_max_val = None
    if harga_min_raw:
        try:
            harga_min_val = int(harga_min_raw)
            if harga_min_val < 0:
                raise ValueError
            clauses.append("p.harga >= ?")
            params.append(harga_min_val)
        except ValueError:
            flash("Filter harga minimum harus berupa angka non-negatif.", "warning")

    if harga_max_raw:
        try:
            harga_max_val = int(harga_max_raw)
            if harga_max_val < 0:
                raise ValueError
            clauses.append("p.harga <= ?")
            params.append(harga_max_val)
        except ValueError:
            flash("Filter harga maksimum harus berupa angka non-negatif.", "warning")

    if harga_min_val is not None and harga_max_val is not None and harga_min_val > harga_max_val:
        flash("Harga minimum lebih besar dari harga maksimum; hasil mungkin kosong.", "warning")

    # INNER JOIN produk dan kategori dengan kondisi WHERE dinamis yang seluruh nilainya parameterized
    sql = "SELECT p.*, k.nama_kategori FROM produk p INNER JOIN kategori k ON p.kategori_id = k.id"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY " + allowed.get(sort, allowed["nama"])

    db = get_db_connection()
    products = db.execute(sql, params).fetchall()
    categories = db.execute("SELECT * FROM kategori ORDER BY nama_kategori ASC").fetchall()
    db.close()

    return render_template(
        "produk.html",
        title="Produk — SmartPOS",
        products=products,
        categories=categories,
        q=keyword,
        selected_category=category,
        low=low,
        sort=sort,
        harga_min=harga_min_raw,
        harga_max=harga_max_raw,
    )


@app.route("/produk/tambah", methods=["GET", "POST"])
def produk_tambah():
    if request.method == "GET":
        return product_form()
    try:
        code = request.form.get("kode_produk", "").strip()
        name = request.form.get("nama_produk", "").strip()
        supplier = request.form.get("supplier", "").strip() or "Umum"
        category = read_int(request.form, "kategori_id", "Kategori", 1)
        price = read_int(request.form, "harga", "Harga", 0)
        stock = read_int(request.form, "stok", "Stok", 0)
        if not code or not name:
            raise ValueError("Kode dan nama produk wajib diisi.")
        db = get_db_connection()
        try:
            # Parameterized INSERT produk termasuk kolom supplier
            db.execute(
                """
                INSERT INTO produk (kode_produk, nama_produk, kategori_id, supplier, harga, stok)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (code, name, category, supplier, price, stock),
            )
            db.commit()
        finally:
            db.close()
        flash("Produk berhasil ditambahkan.", "success")
        return redirect(url_for("produk"))
    except (ValueError, sqlite3.IntegrityError) as error:
        message = (
            "Kode produk duplikat atau kategori tidak valid."
            if isinstance(error, sqlite3.IntegrityError)
            else str(error)
        )
        flash("Gagal menambah produk: " + message, "danger")
        return product_form()


@app.route("/produk/edit/<int:product_id>", methods=["GET", "POST"])
def produk_edit(product_id):
    db = get_db_connection()
    product = db.execute("SELECT * FROM produk WHERE id = ?", (product_id,)).fetchone()
    db.close()
    if not product:
        flash("Produk tidak ditemukan.", "danger")
        return redirect(url_for("produk"))
    if request.method == "GET":
        return product_form(product)
    try:
        name = request.form.get("nama_produk", "").strip()
        supplier = request.form.get("supplier", "").strip() or "Umum"
        category = read_int(request.form, "kategori_id", "Kategori", 1)
        price = read_int(request.form, "harga", "Harga", 0)
        stock = read_int(request.form, "stok", "Stok", 0)
        if not name:
            raise ValueError("Nama produk wajib diisi.")
        db = get_db_connection()
        try:
            # Parameterized UPDATE produk termasuk kolom supplier
            db.execute(
                """
                UPDATE produk
                SET nama_produk = ?, kategori_id = ?, supplier = ?, harga = ?, stok = ?
                WHERE id = ?
                """,
                (name, category, supplier, price, stock, product_id),
            )
            db.commit()
        finally:
            db.close()
        flash("Produk berhasil diubah.", "success")
        return redirect(url_for("produk"))
    except (ValueError, sqlite3.IntegrityError) as error:
        flash("Gagal mengubah produk: " + str(error), "danger")
        return product_form(product)


@app.post("/produk/hapus/<int:product_id>")
def produk_hapus(product_id):
    db = get_db_connection()
    try:
        db.execute("DELETE FROM produk WHERE id = ?", (product_id,))
        db.commit()
        flash("Produk berhasil dihapus.", "success")
    except sqlite3.IntegrityError:
        flash("Produk tidak dapat dihapus karena memiliki riwayat transaksi.", "danger")
    finally:
        db.close()
    return redirect(url_for("produk"))


@app.route("/kasir")
def kasir():
    db = get_db_connection()
    # Menampilkan produk dengan stok tersedia beserta kategori dan supplier
    products = db.execute(
        """
        SELECT p.*, k.nama_kategori
        FROM produk p
        INNER JOIN kategori k ON k.id = p.kategori_id
        WHERE p.stok > ?
        ORDER BY p.nama_produk ASC
        """,
        (0,),
    ).fetchall()
    db.close()
    return render_template("kasir.html", title="Kasir — SmartPOS", products=products)


@app.post("/kasir/checkout")
def checkout():
    db = None
    try:
        items = request.form.get("items", "").strip()
        raw_payment = request.form.get("jumlah_bayar", "").strip()
        raw_discount = request.form.get("diskon", "0").strip() or "0"

        try:
            payment = int(raw_payment)
        except ValueError:
            raise ValueError("Jumlah bayar harus berupa angka Rupiah yang valid.")

        try:
            discount = int(raw_discount)
        except ValueError:
            raise ValueError("Diskon harus berupa angka Rupiah yang valid.")

        # Validasi backend: diskon tidak boleh negatif
        if discount < 0:
            raise ValueError("Diskon tidak boleh bernilai negatif.")

        requested = {}
        for part in items.split(","):
            if part:
                pid_str, qty_str = part.split(":")
                pid, qty = int(pid_str), int(qty_str)
                requested[pid] = requested.get(pid, 0) + qty

        if not requested:
            raise ValueError("Keranjang masih kosong.")
        if any(qty <= 0 for qty in requested.values()):
            raise ValueError("Jumlah pembelian tidak valid.")

        db = get_db_connection()
        # MATERI 11: BEGIN IMMEDIATE mengunci penulisan database agar pengecekan dan pengurangan stok aman
        db.execute("BEGIN IMMEDIATE")

        verified = []
        for pid, qty in requested.items():
            # Selalu periksa harga dan stok terbaru langsung dari database di backend
            product = db.execute("SELECT * FROM produk WHERE id = ?", (pid,)).fetchone()
            if not product:
                raise ValueError("Produk tidak tersedia.")
            if product["stok"] < qty:
                raise ValueError(f"Stok {product['nama_produk']} tidak mencukupi (tersisa {product['stok']}).")
            verified.append((product, qty))

        subtotal = sum(product["harga"] * qty for product, qty in verified)

        # Validasi backend: diskon tidak boleh melebihi subtotal transaksi
        if discount > subtotal:
            raise ValueError("Diskon tidak boleh melebihi subtotal transaksi.")

        total = subtotal - discount
        if payment < total:
            raise ValueError("Uang pembayaran kurang dari total transaksi setelah diskon.")

        kembalian = payment - total
        code = "TRX-" + datetime.now().strftime("%Y%m%d%H%M%S%f")
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Simpan header transaksi termasuk subtotal_harga dan diskon
        cursor = db.execute(
            """
            INSERT INTO transaksi
                (kode_transaksi, tanggal_transaksi, subtotal_harga, diskon, total_harga, jumlah_bayar, kembalian)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (code, timestamp, subtotal, discount, total, payment, kembalian),
        )
        transaction_id = cursor.lastrowid

        for product, qty in verified:
            line_subtotal = product["harga"] * qty
            # Snapshot nama_produk dan harga_satuan disimpan di detail_transaksi agar histori tetap akurat
            db.execute(
                """
                INSERT INTO detail_transaksi
                    (transaksi_id, produk_id, nama_produk, harga_satuan, jumlah, subtotal)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (transaction_id, product["id"], product["nama_produk"], product["harga"], qty, line_subtotal),
            )
            # Pengurangan stok atomik dengan pengecekan stok >= qty
            updated = db.execute(
                "UPDATE produk SET stok = stok - ? WHERE id = ? AND stok >= ?",
                (qty, product["id"], qty),
            )
            if updated.rowcount != 1:
                raise ValueError("Stok berubah dan tidak mencukupi.")

        # MATERI 11: COMMIT menyimpan seluruh transaksi + detail + pengurangan stok secara atomik
        db.commit()
        db.close()
        flash("Transaksi berhasil disimpan.", "success")
        return redirect(url_for("transaksi_detail", transaction_id=transaction_id))
    except Exception as error:
        if db is not None:
            # ROLLBACK membatalkan semua perubahan bila terjadi kesalahan di tengah proses
            db.rollback()
            db.close()
        flash("Transaksi gagal: " + str(error), "danger")
        return redirect(url_for("kasir"))


def transaction_filters():
    code = request.args.get("kode", "").strip()
    start = request.args.get("mulai", "").strip()
    end = request.args.get("sampai", "").strip()
    clauses, params = [], []
    if code:
        clauses.append("kode_transaksi LIKE ?")
        params.append(f"%{code}%")
    if start:
        clauses.append("date(tanggal_transaksi) >= ?")
        params.append(start)
    if end:
        clauses.append("date(tanggal_transaksi) <= ?")
        params.append(end)
    return code, start, end, clauses, params


@app.route("/transaksi")
def transaksi():
    code, start, end, clauses, params = transaction_filters()
    sql = "SELECT * FROM transaksi"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY tanggal_transaksi DESC, id DESC"
    db = get_db_connection()
    rows = db.execute(sql, params).fetchall()
    db.close()
    return render_template(
        "transaksi.html",
        title="Riwayat Transaksi — SmartPOS",
        transactions=rows,
        code=code,
        start=start,
        end=end,
    )


@app.route("/transaksi/<int:transaction_id>")
def transaksi_detail(transaction_id):
    db = get_db_connection()
    transaction = db.execute(
        "SELECT * FROM transaksi WHERE id = ?",
        (transaction_id,),
    ).fetchone()
    # INNER JOIN detail_transaksi dengan produk untuk menampilkan kode produk pada struk
    details = db.execute(
        """
        SELECT d.*, p.kode_produk
        FROM detail_transaksi d
        INNER JOIN produk p ON p.id = d.produk_id
        WHERE d.transaksi_id = ?
        """,
        (transaction_id,),
    ).fetchall()
    db.close()
    if not transaction:
        flash("Transaksi tidak ditemukan.", "danger")
        return redirect(url_for("transaksi"))
    return render_template(
        "transaksi_detail.html",
        title=f"Struk {transaction['kode_transaksi']} — SmartPOS",
        transaction=transaction,
        details=details,
    )


def make_excel(rows, details, product_recap):
    """Menghasilkan file Excel berisi 3 worksheet: Ringkasan Transaksi, Detail Penjualan, dan Rekap per Produk."""
    workbook = Workbook()

    # Worksheet 1: Ringkasan Transaksi
    summary = workbook.active
    summary.title = "Ringkasan Transaksi"
    summary.append(
        ["Nomor", "Kode Transaksi", "Tanggal", "Subtotal", "Diskon", "Total Harga", "Jumlah Bayar", "Kembalian"]
    )
    for number, row in enumerate(rows, 1):
        summary.append(
            [
                number,
                row["kode_transaksi"],
                row["tanggal_transaksi"],
                row["subtotal_harga"],
                row["diskon"],
                row["total_harga"],
                row["jumlah_bayar"],
                row["kembalian"],
            ]
        )

    # Worksheet 2: Detail Penjualan
    detail_sheet = workbook.create_sheet("Detail Penjualan")
    detail_sheet.append(["Kode Transaksi", "Tanggal", "Nama Produk", "Harga Satuan", "Jumlah", "Subtotal"])
    for row in details:
        detail_sheet.append(list(row))

    # Worksheet 3: Rekap per Produk
    recap_sheet = workbook.create_sheet("Rekap per Produk")
    recap_sheet.append(
        ["Nomor", "Kode Produk", "Nama Produk", "Kategori", "Supplier", "Total Terjual", "Total Pendapatan"]
    )
    for number, row in enumerate(product_recap, 1):
        recap_sheet.append(
            [
                number,
                row["kode_produk"],
                row["nama_produk"],
                row["nama_kategori"],
                row["supplier"],
                row["total_terjual"],
                row["total_pendapatan"],
            ]
        )

    # Styling umum seluruh worksheet (selaras dengan tema Emerald Teal)
    header_fill = PatternFill("solid", fgColor="0F4C45")
    total_fill = PatternFill("solid", fgColor="E6F4F1")
    thin = Side(style="thin", color="C7D7D3")
    rupiah_fmt = '"Rp"#,##0'

    for sheet in workbook.worksheets:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = header_fill
            cell.alignment = Alignment(vertical="center")
            cell.border = Border(bottom=thin)
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                cell.border = Border(bottom=thin)

    # Format angka Rupiah di Worksheet 1
    for row in summary.iter_rows(min_row=2, min_col=4, max_col=8):
        for cell in row:
            cell.number_format = rupiah_fmt

    # Format angka Rupiah di Worksheet 2
    for row in detail_sheet.iter_rows(min_row=2, min_col=4, max_col=4):
        row[0].number_format = rupiah_fmt
    for row in detail_sheet.iter_rows(min_row=2, min_col=6, max_col=6):
        row[0].number_format = rupiah_fmt

    # Format angka Rupiah di Worksheet 3
    for row in recap_sheet.iter_rows(min_row=2, min_col=7, max_col=7):
        row[0].number_format = rupiah_fmt

    # Baris Total pada Worksheet 1 (Ringkasan Transaksi)
    if summary.max_row >= 2:
        last_data_row = summary.max_row
        total_row = last_data_row + 2
        summary.cell(total_row, 3, "Total").font = Font(bold=True)
        for col_idx, col_letter in [(4, "D"), (5, "E"), (6, "F")]:
            cell = summary.cell(total_row, col_idx, f"=SUM({col_letter}2:{col_letter}{last_data_row})")
            cell.font = Font(bold=True)
            cell.fill = total_fill
            cell.number_format = rupiah_fmt

    # Baris Total pada Worksheet 3 (Rekap per Produk)
    if recap_sheet.max_row >= 2:
        last_recap_row = recap_sheet.max_row
        total_recap_row = last_recap_row + 2
        recap_sheet.cell(total_recap_row, 5, "Total").font = Font(bold=True)
        qty_cell = recap_sheet.cell(total_recap_row, 6, f"=SUM(F2:F{last_recap_row})")
        qty_cell.font = Font(bold=True)
        qty_cell.fill = total_fill
        rev_cell = recap_sheet.cell(total_recap_row, 7, f"=SUM(G2:G{last_recap_row})")
        rev_cell.font = Font(bold=True)
        rev_cell.fill = total_fill
        rev_cell.number_format = rupiah_fmt

    # Sesuaikan lebar kolom pada seluruh worksheet
    for sheet in workbook.worksheets:
        for column in sheet.columns:
            max_len = max(len(str(c.value or "")) for c in column)
            sheet.column_dimensions[get_column_letter(column[0].column)].width = min(max(max_len + 3, 13), 30)

    filename = "laporan_penjualan_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".xlsx"
    path = EXPORT_DIR / filename
    workbook.save(path)
    return filename


@app.route("/transaksi/export")
def export_excel():
    code, start, end, clauses, params = transaction_filters()
    sql = "SELECT * FROM transaksi"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY tanggal_transaksi DESC, id DESC"

    db = get_db_connection()
    rows = db.execute(sql, params).fetchall()
    ids = [row["id"] for row in rows]
    details = []
    product_recap = []

    if ids:
        placeholders = ",".join("?" * len(ids))
        # Mengambil detail item penjualan untuk transaksi yang sesuai filter
        details = db.execute(
            f"""
            SELECT t.kode_transaksi, t.tanggal_transaksi, d.nama_produk, d.harga_satuan, d.jumlah, d.subtotal
            FROM detail_transaksi d
            INNER JOIN transaksi t ON t.id = d.transaksi_id
            WHERE t.id IN ({placeholders})
            ORDER BY t.tanggal_transaksi DESC, d.id ASC
            """,
            ids,
        ).fetchall()

        # Rekap total terjual dan total pendapatan per produk menggunakan GROUP BY dan SUM()
        product_recap = db.execute(
            f"""
            SELECT
                p.kode_produk,
                d.nama_produk,
                k.nama_kategori,
                p.supplier,
                SUM(d.jumlah) AS total_terjual,
                SUM(d.subtotal) AS total_pendapatan
            FROM detail_transaksi d
            INNER JOIN transaksi t ON t.id = d.transaksi_id
            INNER JOIN produk p ON p.id = d.produk_id
            INNER JOIN kategori k ON k.id = p.kategori_id
            WHERE t.id IN ({placeholders})
            GROUP BY p.id, p.kode_produk, d.nama_produk, k.nama_kategori, p.supplier
            ORDER BY total_terjual DESC, total_pendapatan DESC
            """,
            ids,
        ).fetchall()

    db.close()
    filename = make_excel(rows, details, product_recap)
    return send_from_directory(EXPORT_DIR, filename, as_attachment=True)


@app.route("/backup")
def backup():
    files = sorted(
        [p for p in BACKUP_DIR.iterdir() if p.is_file() and p.suffix == ".db"],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return render_template("backup.html", title="Backup Database — SmartPOS", files=files)


@app.post("/backup/create")
def backup_create():
    filename = "smartpos_backup_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".db"
    target = BACKUP_DIR / filename
    source = get_db_connection()
    destination = sqlite3.connect(target)
    try:
        # Menggunakan API resmi SQLite backup() agar salinan tetap konsisten meski DB aktif
        source.backup(destination)
        flash(f"Backup berhasil dibuat: {filename}", "success")
    finally:
        destination.close()
        source.close()
    return redirect(url_for("backup"))


@app.get("/backup/download/<path:filename>")
def backup_download(filename):
    if Path(filename).name != filename or not filename.endswith(".db"):
        return "Nama file tidak valid", 400
    return send_from_directory(BACKUP_DIR, filename, as_attachment=True)


if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
