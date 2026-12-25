import hmac
import io
import logging
import os
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta
from functools import wraps
from logging.handlers import RotatingFileHandler
from pathlib import Path

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    send_from_directory,
    session,
    url_for,
)
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from werkzeug.security import check_password_hash, generate_password_hash

from database import BASE_DIR, DATABASE_PATH, get_db_connection
from init_db import initialize_database

app = Flask(__name__)

# Rotating log file untuk audit operasional dan pelacakan error
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)
_log_handler = RotatingFileHandler(
    LOG_DIR / "smartpos.log",
    maxBytes=1_000_000,
    backupCount=5,
    encoding="utf-8",
)
_log_handler.setLevel(logging.INFO)
_log_handler.setFormatter(
    logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
)
app.logger.addHandler(_log_handler)
app.logger.setLevel(logging.INFO)


def _load_secret_key():
    """Membaca SMARTPOS_SECRET_KEY dari env atau membuat/memakai file .secret_key lokal."""
    env_key = os.environ.get("SMARTPOS_SECRET_KEY")
    if env_key:
        return env_key
    key_file = BASE_DIR / ".secret_key"
    try:
        if key_file.is_file():
            existing = key_file.read_text(encoding="utf-8").strip()
            if len(existing) >= 32:
                return existing
        generated = secrets.token_hex(32)
        key_file.write_text(generated, encoding="utf-8")
        try:
            os.chmod(key_file, 0o600)
        except OSError:
            pass
        app.logger.info("Membuat secret key lokal baru di %s", key_file.name)
        return generated
    except OSError:
        app.logger.warning(
            "SMARTPOS_SECRET_KEY belum diatur dan gagal menulis .secret_key; memakai key sementara."
        )
        return secrets.token_hex(32)


app.secret_key = _load_secret_key()

# Hardening cookie sesi
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = (
    os.environ.get("SESSION_COOKIE_SECURE", "0").lower() in {"1", "true", "yes"}
)

BACKUP_DIR = BASE_DIR / "backups"
BACKUP_DIR.mkdir(exist_ok=True)
BACKUP_PREFIX = "smartpos_backup_"
MAX_BACKUP_FILES = 15
REQUIRED_BACKUP_TABLES = {"kategori", "produk", "transaksi", "detail_transaksi", "users"}
EXCEL_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

# Batas aman panjang teks dan nilai numerik untuk mencegah DoS / integer overflow SQLite
MAX_CODE_LEN = 40
MAX_NAME_LEN = 120
MAX_SUPPLIER_LEN = 120
MAX_CATEGORY_LEN = 80
MAX_INT_MONEY = 1_000_000_000
MAX_STOCK = 1_000_000
MAX_ITEM_QTY = 100_000
MAX_CART_ITEMS = 200
MAX_ITEMS_PAYLOAD_LEN = 5000
MAX_USERNAME_LEN = 40
MAX_PASSWORD_LEN = 128
MAX_REASON_LEN = 200

# Proteksi brute-force login (in-memory per IP + username)
LOGIN_MAX_ATTEMPTS = 5
LOGIN_WINDOW_SECONDS = 300
LOGIN_LOCK_SECONDS = 60
_login_attempts = {}


def is_safe_next_url(target):
    """Mencegah open redirect setelah login."""
    return bool(target) and target.startswith("/") and not target.startswith("//")


def current_user():
    """Mengembalikan dict user yang sedang login atau None."""
    user_id = session.get("user_id")
    if not user_id:
        return None
    return {
        "id": user_id,
        "username": session.get("username", ""),
        "nama_lengkap": session.get("nama_lengkap", ""),
        "role": session.get("role", "kasir"),
    }


def login_required(view):
    """Mewajibkan user sudah login dan akun masih aktif."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user:
            flash("Silakan login terlebih dahulu untuk mengakses aplikasi.", "warning")
            return redirect(url_for("login", next=request.full_path.rstrip("?")))
        with closing(get_db_connection()) as db:
            row = db.execute(
                "SELECT id, username, nama_lengkap, role, is_active FROM users WHERE id = ?",
                (user["id"],),
            ).fetchone()
        if not row or not row["is_active"]:
            session.clear()
            flash("Sesi berakhir atau akun dinonaktifkan. Silakan login kembali.", "warning")
            return redirect(url_for("login"))
        # Sinkronkan role & nama terbaru dari database
        session["role"] = row["role"]
        session["nama_lengkap"] = row["nama_lengkap"]
        session["username"] = row["username"]
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    """Membatasi akses hanya untuk role admin."""
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if session.get("role") != "admin":
            abort(403, description="Halaman atau aksi ini hanya dapat diakses oleh Administrator.")
        return view(*args, **kwargs)
    return wrapped


def _client_ip():
    return (request.remote_addr or "unknown")[:64]


def _check_login_lock(key):
    now = time.time()
    entry = _login_attempts.get(key)
    if not entry:
        return 0
    lock_until = entry.get("lock_until", 0)
    if lock_until > now:
        return int(lock_until - now) + 1
    return 0


def _record_login_failure(key):
    now = time.time()
    entry = _login_attempts.get(key, {"fails": [], "lock_until": 0})
    fails = [ts for ts in entry["fails"] if now - ts <= LOGIN_WINDOW_SECONDS]
    fails.append(now)
    lock_until = now + LOGIN_LOCK_SECONDS if len(fails) >= LOGIN_MAX_ATTEMPTS else 0
    _login_attempts[key] = {"fails": fails, "lock_until": lock_until}


def _clear_login_failures(key):
    _login_attempts.pop(key, None)


def log_audit(db, aksi, entitas, entitas_id=None, detail=None, actor=None):
    """Mencatat aktivitas penting ke tabel audit_logs dalam transaksi yang sama."""
    user = actor or current_user() or {}
    db.execute(
        """
        INSERT INTO audit_logs (user_id, username, aksi, entitas, entitas_id, detail, ip_address)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user.get("id"),
            (user.get("username") or "system")[:MAX_USERNAME_LEN],
            aksi,
            entitas,
            str(entitas_id) if entitas_id is not None else None,
            (detail or "")[:500] or None,
            _client_ip(),
        ),
    )


def log_stock(db, product_id, tipe, stok_sebelum, stok_sesudah, referensi="", catatan=""):
    """Mencatat mutasi stok ke tabel stock_logs dalam transaksi yang sama."""
    user = current_user() or {}
    db.execute(
        """
        INSERT INTO stock_logs
            (produk_id, user_id, tipe, perubahan, stok_sebelum, stok_sesudah, referensi, catatan)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            product_id,
            user.get("id"),
            tipe,
            stok_sesudah - stok_sebelum,
            stok_sebelum,
            stok_sesudah,
            (referensi or "")[:100] or None,
            (catatan or "")[:250] or None,
        ),
    )


def get_csrf_token():
    """Mengambil atau membuat token CSRF unik per sesi."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


@app.before_request
def protect_csrf():
    """Memvalidasi token CSRF pada seluruh request yang mengubah data."""
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        expected = session.get("_csrf_token")
        provided = (
            request.form.get("csrf_token")
            or request.headers.get("X-CSRF-Token")
            or ""
        )
        if not expected or not provided or not hmac.compare_digest(expected, provided):
            app.logger.warning("Permintaan ditolak karena token CSRF tidak valid: %s %s", request.method, request.path)
            abort(403, description="Sesi keamanan formulir tidak valid atau sudah kedaluwarsa. Muat ulang halaman lalu coba lagi.")


@app.after_request
def apply_security_headers(response):
    """Menambahkan HTTP security headers dasar pada setiap respons."""
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "font-src 'self' data:; "
        "img-src 'self' data:; "
        "object-src 'none'; "
        "base-uri 'self'; "
        "form-action 'self'; "
        "frame-ancestors 'none'",
    )
    return response


@app.errorhandler(403)
def handle_403(error):
    return (
        render_template(
            "error.html",
            title="Akses Ditolak — SmartPOS",
            code=403,
            heading="Akses Ditolak",
            message=getattr(error, "description", None)
            or "Permintaan tidak dapat diproses karena validasi keamanan gagal.",
        ),
        403,
    )


@app.errorhandler(404)
def handle_404(_error):
    return (
        render_template(
            "error.html",
            title="Halaman Tidak Ditemukan — SmartPOS",
            code=404,
            heading="Halaman Tidak Ditemukan",
            message="Alamat yang kamu buka tidak tersedia atau sudah dipindahkan.",
        ),
        404,
    )


@app.errorhandler(500)
def handle_500(error):
    app.logger.exception("Kesalahan internal server: %s", error)
    return (
        render_template(
            "error.html",
            title="Kesalahan Server — SmartPOS",
            code=500,
            heading="Terjadi Kesalahan Sistem",
            message="Aplikasi mengalami kendala tak terduga. Silakan coba kembali beberapa saat lagi.",
        ),
        500,
    )


def sanitize_excel_value(value):
    """Mencegah formula injection pada sel teks di file Excel."""
    if isinstance(value, str) and value.startswith(EXCEL_FORMULA_PREFIXES):
        return "'" + value
    return value


def rupiah(value):
    """Format angka integer menjadi tampilan mata uang Rupiah."""
    return f"Rp{int(value or 0):,}".replace(",", ".")


def format_timestamp(ts):
    """Mengubah Unix timestamp file menjadi string tanggal yang mudah dibaca."""
    return datetime.fromtimestamp(ts).strftime("%d-%m-%Y %H:%M:%S")


app.jinja_env.filters["rupiah"] = rupiah
app.jinja_env.filters["format_timestamp"] = format_timestamp


MONTHS_ID = (
    "",
    "Januari",
    "Februari",
    "Maret",
    "April",
    "Mei",
    "Juni",
    "Juli",
    "Agustus",
    "September",
    "Oktober",
    "November",
    "Desember",
)


@app.context_processor
def inject_globals():
    """Menyediakan informasi global (tanggal, CSRF token, user aktif) untuk seluruh template."""
    now = datetime.now()
    return {
        "today_label": f"{now.day} {MONTHS_ID[now.month]} {now.year}",
        "csrf_token": get_csrf_token,
        "current_user": current_user(),
    }


def read_text(form, field, label, max_len, required=True, default=""):
    """Membaca dan memvalidasi input teks beserta batas panjang maksimum."""
    value = form.get(field, "").strip()
    if not value:
        if required:
            raise ValueError(f"{label} wajib diisi.")
        return default
    if len(value) > max_len:
        raise ValueError(f"{label} maksimal {max_len} karakter.")
    return value


def read_int(form, field, label, minimum=0, maximum=None, default=None):
    """Membaca dan memvalidasi input bilangan bulat dari form beserta batas nilai."""
    raw = form.get(field, "").strip()
    if raw == "" and default is not None:
        return default
    try:
        value = int(raw)
        if value < minimum:
            raise ValueError(f"{label} harus berupa angka bulat minimal {minimum}.")
        if maximum is not None and value > maximum:
            raise ValueError(f"{label} maksimal {maximum:,}.".replace(",", "."))
        return value
    except (TypeError, ValueError) as error:
        msg = str(error)
        if "minimal" in msg or "maksimal" in msg:
            raise
        raise ValueError(f"{label} harus berupa angka bulat minimal {minimum}.")


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user():
        return redirect(url_for("dashboard"))

    next_url = request.args.get("next", "") or request.form.get("next", "")
    if request.method == "GET":
        return render_template("login.html", title="Login — SmartPOS", next_url=next_url)

    username = request.form.get("username", "").strip()[:MAX_USERNAME_LEN]
    password = request.form.get("password", "")[:MAX_PASSWORD_LEN]
    attempt_key = (_client_ip(), username.lower())

    wait_seconds = _check_login_lock(attempt_key)
    if wait_seconds > 0:
        flash(f"Terlalu banyak percobaan login gagal. Coba lagi dalam {wait_seconds} detik.", "danger")
        return render_template("login.html", title="Login — SmartPOS", next_url=next_url, username=username), 429

    if not username or not password:
        flash("Username dan password wajib diisi.", "danger")
        return render_template("login.html", title="Login — SmartPOS", next_url=next_url, username=username), 400

    with closing(get_db_connection()) as db:
        user = db.execute(
            "SELECT * FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        if not user or not user["is_active"] or not check_password_hash(user["password_hash"], password):
            _record_login_failure(attempt_key)
            log_audit(
                db,
                "LOGIN_FAILED",
                "auth",
                detail=f"Percobaan login gagal untuk username '{username}'",
                actor={"id": user["id"] if user else None, "username": username},
            )
            db.commit()
            flash("Username atau password salah, atau akun tidak aktif.", "danger")
            return render_template("login.html", title="Login — SmartPOS", next_url=next_url, username=username), 401

        _clear_login_failures(attempt_key)
        # Cegah session fixation: bersihkan sesi lama lalu buat token CSRF baru
        session.clear()
        session["user_id"] = user["id"]
        session["username"] = user["username"]
        session["nama_lengkap"] = user["nama_lengkap"]
        session["role"] = user["role"]
        session["_csrf_token"] = secrets.token_urlsafe(32)

        log_audit(
            db,
            "LOGIN",
            "auth",
            entitas_id=user["id"],
            detail=f"Login berhasil sebagai {user['role']}",
            actor={"id": user["id"], "username": user["username"]},
        )
        db.commit()

    flash(f"Selamat datang, {user['nama_lengkap']}!", "success")
    if is_safe_next_url(next_url):
        return redirect(next_url)
    return redirect(url_for("dashboard"))


@app.post("/logout")
@login_required
def logout():
    user = current_user()
    with closing(get_db_connection()) as db:
        log_audit(db, "LOGOUT", "auth", entitas_id=user["id"], detail="Logout dari aplikasi", actor=user)
        db.commit()
    session.clear()
    flash("Anda telah keluar dari SmartPOS.", "success")
    return redirect(url_for("login"))


@app.route("/akun/password", methods=["GET", "POST"])
@login_required
def ganti_password():
    if request.method == "GET":
        return render_template("ganti_password.html", title="Ganti Password — SmartPOS")

    old_pw = request.form.get("password_lama", "")[:MAX_PASSWORD_LEN]
    new_pw = request.form.get("password_baru", "")[:MAX_PASSWORD_LEN]
    confirm_pw = request.form.get("konfirmasi_password", "")[:MAX_PASSWORD_LEN]

    if not old_pw or not new_pw:
        flash("Semua kolom password wajib diisi.", "danger")
        return redirect(url_for("ganti_password"))
    if len(new_pw) < 6:
        flash("Password baru minimal 6 karakter.", "danger")
        return redirect(url_for("ganti_password"))
    if new_pw != confirm_pw:
        flash("Konfirmasi password baru tidak cocok.", "danger")
        return redirect(url_for("ganti_password"))

    user = current_user()
    with closing(get_db_connection()) as db:
        row = db.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not row or not check_password_hash(row["password_hash"], old_pw):
            flash("Password lama tidak sesuai.", "danger")
            return redirect(url_for("ganti_password"))
        db.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (generate_password_hash(new_pw), user["id"]),
        )
        log_audit(db, "CHANGE_PASSWORD", "user", entitas_id=user["id"], detail="User mengganti password sendiri")
        db.commit()

    flash("Password berhasil diperbarui.", "success")
    return redirect(url_for("dashboard"))


@app.route("/")
@login_required
def dashboard():
    with closing(get_db_connection()) as db:
        # Query statistik keseluruhan jenis produk dan akumulasi stok
        stats = db.execute(
            "SELECT COUNT(*) AS total_produk, COALESCE(SUM(stok), 0) AS total_stok FROM produk"
        ).fetchone()

        today = datetime.now().strftime("%Y-%m-%d")
        # Hitung transaksi valid (non-VOID) hari ini
        today_stats = db.execute(
            """
            SELECT
                COUNT(*) AS jumlah,
                COALESCE(SUM(total_harga), 0) AS pendapatan
            FROM transaksi
            WHERE date(tanggal_transaksi) = ? AND status = 'SELESAI'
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
            LIMIT ?
            """,
            (5, 8),
        ).fetchall()

        # Mengambil 5 transaksi terbaru (non-VOID) berdasarkan waktu transaksi
        latest = db.execute(
            "SELECT * FROM transaksi WHERE status = 'SELESAI' ORDER BY tanggal_transaksi DESC, id DESC LIMIT ?",
            (5,),
        ).fetchall()

        # Mengambil 5 Produk Terlaris dari transaksi SELESAI (exclude VOID)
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
            INNER JOIN transaksi t ON t.id = d.transaksi_id
            INNER JOIN produk p ON p.id = d.produk_id
            INNER JOIN kategori k ON k.id = p.kategori_id
            WHERE t.status = 'SELESAI'
            GROUP BY p.id, p.kode_produk, p.nama_produk, p.supplier, k.nama_kategori
            ORDER BY total_terjual DESC, total_pendapatan DESC
            LIMIT ?
            """,
            (5,),
        ).fetchall()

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
@admin_required
def kategori():
    per_page = 6
    page_raw = request.args.get("page", "1").strip()
    page = int(page_raw) if page_raw.isdigit() and int(page_raw) >= 1 else 1

    with closing(get_db_connection()) as db:
        # Hitung ringkasan seluruh kategori (bukan hanya halaman aktif)
        summary = db.execute(
            """
            SELECT
                COUNT(*) AS total_kategori,
                COALESCE(SUM(jumlah_produk), 0) AS total_produk,
                COALESCE(SUM(CASE WHEN jumlah_produk = 0 THEN 1 ELSE 0 END), 0) AS kategori_kosong
            FROM (
                SELECT k.id, COUNT(p.id) AS jumlah_produk
                FROM kategori k
                LEFT JOIN produk p ON p.kategori_id = k.id
                GROUP BY k.id
            )
            """
        ).fetchone()
        total_items = summary["total_kategori"]
        total_pages = max(1, (total_items + per_page - 1) // per_page)
        if page > total_pages:
            page = total_pages
        offset = (page - 1) * per_page

        # LEFT JOIN kategori dengan produk agar kategori tanpa produk tetap tampil dengan jumlah 0
        rows = db.execute(
            """
            SELECT k.*, COUNT(p.id) AS jumlah_produk
            FROM kategori k
            LEFT JOIN produk p ON p.kategori_id = k.id
            GROUP BY k.id
            ORDER BY k.nama_kategori ASC
            LIMIT ? OFFSET ?
            """,
            (per_page, offset),
        ).fetchall()

    start_item = offset + 1 if total_items else 0
    end_item = min(offset + per_page, total_items)

    return render_template(
        "kategori.html",
        title="Kategori — SmartPOS",
        categories=rows,
        total_kategori=total_items,
        total_produk_terkait=summary["total_produk"],
        kategori_kosong=summary["kategori_kosong"],
        page=page,
        per_page=per_page,
        total_pages=total_pages,
        start_item=start_item,
        end_item=end_item,
    )


@app.post("/kategori/tambah")
@admin_required
def kategori_tambah():
    try:
        name = read_text(request.form, "nama_kategori", "Nama kategori", MAX_CATEGORY_LEN)
    except ValueError as error:
        flash(str(error), "danger")
        return redirect(url_for("kategori"))

    with closing(get_db_connection()) as db:
        try:
            # Parameterized INSERT untuk mencegah SQL injection
            cursor = db.execute("INSERT INTO kategori (nama_kategori) VALUES (?)", (name,))
            log_audit(db, "CREATE_KATEGORI", "kategori", entitas_id=cursor.lastrowid, detail=f"Tambah kategori '{name}'")
            db.commit()
            flash("Kategori berhasil ditambahkan.", "success")
        except sqlite3.IntegrityError:
            flash("Nama kategori sudah digunakan.", "danger")
    return redirect(url_for("kategori"))


@app.post("/kategori/edit/<int:category_id>")
@admin_required
def kategori_edit(category_id):
    try:
        name = read_text(request.form, "nama_kategori", "Nama kategori", MAX_CATEGORY_LEN)
    except ValueError as error:
        flash(str(error), "danger")
        return redirect(url_for("kategori"))

    with closing(get_db_connection()) as db:
        try:
            old = db.execute("SELECT nama_kategori FROM kategori WHERE id = ?", (category_id,)).fetchone()
            cursor = db.execute(
                "UPDATE kategori SET nama_kategori = ? WHERE id = ?",
                (name, category_id),
            )
            if cursor.rowcount == 0:
                db.rollback()
                flash("Kategori tidak ditemukan.", "danger")
            else:
                log_audit(
                    db,
                    "UPDATE_KATEGORI",
                    "kategori",
                    entitas_id=category_id,
                    detail=f"Ubah '{old['nama_kategori'] if old else ''}' -> '{name}'",
                )
                db.commit()
                flash("Kategori berhasil diubah.", "success")
        except sqlite3.IntegrityError:
            flash("Nama kategori sudah digunakan.", "danger")
    return redirect(url_for("kategori"))


@app.post("/kategori/hapus/<int:category_id>")
@admin_required
def kategori_hapus(category_id):
    with closing(get_db_connection()) as db:
        # Cek apakah kategori masih direferensikan oleh tabel produk sebelum dihapus
        used = db.execute(
            "SELECT COUNT(*) AS jumlah FROM produk WHERE kategori_id = ?",
            (category_id,),
        ).fetchone()["jumlah"]
        if used:
            flash("Kategori tidak dapat dihapus karena masih digunakan produk.", "danger")
        else:
            old = db.execute("SELECT nama_kategori FROM kategori WHERE id = ?", (category_id,)).fetchone()
            cursor = db.execute("DELETE FROM kategori WHERE id = ?", (category_id,))
            if cursor.rowcount == 0:
                db.rollback()
                flash("Kategori tidak ditemukan.", "danger")
            else:
                log_audit(
                    db,
                    "DELETE_KATEGORI",
                    "kategori",
                    entitas_id=category_id,
                    detail=f"Hapus kategori '{old['nama_kategori'] if old else ''}'",
                )
                db.commit()
                flash("Kategori berhasil dihapus.", "success")
    return redirect(url_for("kategori"))


def product_form(product=None):
    with closing(get_db_connection()) as db:
        categories = db.execute("SELECT * FROM kategori ORDER BY nama_kategori ASC").fetchall()
    page_title = "Edit Produk — SmartPOS" if product else "Tambah Produk — SmartPOS"
    return render_template("produk_form.html", title=page_title, product=product, categories=categories)


@app.route("/produk")
@login_required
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
    where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    per_page = 6
    page_raw = request.args.get("page", "1").strip()
    page = int(page_raw) if page_raw.isdigit() and int(page_raw) >= 1 else 1

    with closing(get_db_connection()) as db:
        total_items = db.execute(
            f"SELECT COUNT(*) AS total FROM produk p{where_sql}",
            params,
        ).fetchone()["total"]
        total_pages = max(1, (total_items + per_page - 1) // per_page)
        if page > total_pages:
            page = total_pages
        offset = (page - 1) * per_page

        sql = (
            f"SELECT p.*, k.nama_kategori FROM produk p "
            f"INNER JOIN kategori k ON p.kategori_id = k.id{where_sql} "
            f"ORDER BY {allowed.get(sort, allowed['nama'])} "
            f"LIMIT ? OFFSET ?"
        )
        products = db.execute(sql, [*params, per_page, offset]).fetchall()
        categories = db.execute("SELECT * FROM kategori ORDER BY nama_kategori ASC").fetchall()

    start_item = offset + 1 if total_items else 0
    end_item = min(offset + per_page, total_items)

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
        page=page,
        per_page=per_page,
        total_items=total_items,
        total_pages=total_pages,
        start_item=start_item,
        end_item=end_item,
    )


@app.route("/produk/tambah", methods=["GET", "POST"])
@admin_required
def produk_tambah():
    if request.method == "GET":
        return product_form()
    try:
        code = read_text(request.form, "kode_produk", "Kode produk", MAX_CODE_LEN)
        name = read_text(request.form, "nama_produk", "Nama produk", MAX_NAME_LEN)
        supplier = read_text(
            request.form, "supplier", "Supplier", MAX_SUPPLIER_LEN, required=False, default="Umum"
        )
        category = read_int(request.form, "kategori_id", "Kategori", 1, MAX_STOCK)
        price = read_int(request.form, "harga", "Harga", 0, MAX_INT_MONEY)
        stock = read_int(request.form, "stok", "Stok", 0, MAX_STOCK)
        with closing(get_db_connection()) as db:
            # Parameterized INSERT produk termasuk kolom supplier
            cursor = db.execute(
                """
                INSERT INTO produk (kode_produk, nama_produk, kategori_id, supplier, harga, stok)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (code, name, category, supplier, price, stock),
            )
            product_id = cursor.lastrowid
            if stock > 0:
                log_stock(db, product_id, "MASUK", 0, stock, referensi="Stok Awal", catatan=f"Produk baru {code}")
            log_audit(
                db,
                "CREATE_PRODUK",
                "produk",
                entitas_id=product_id,
                detail=f"{code} {name} (harga={price}, stok={stock})",
            )
            db.commit()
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
@admin_required
def produk_edit(product_id):
    with closing(get_db_connection()) as db:
        product = db.execute("SELECT * FROM produk WHERE id = ?", (product_id,)).fetchone()
    if not product:
        flash("Produk tidak ditemukan.", "danger")
        return redirect(url_for("produk"))
    if request.method == "GET":
        return product_form(product)
    try:
        name = read_text(request.form, "nama_produk", "Nama produk", MAX_NAME_LEN)
        supplier = read_text(
            request.form, "supplier", "Supplier", MAX_SUPPLIER_LEN, required=False, default="Umum"
        )
        category = read_int(request.form, "kategori_id", "Kategori", 1, MAX_STOCK)
        price = read_int(request.form, "harga", "Harga", 0, MAX_INT_MONEY)
        stock = read_int(request.form, "stok", "Stok", 0, MAX_STOCK)
        with closing(get_db_connection()) as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT * FROM produk WHERE id = ?", (product_id,)).fetchone()
            if not current:
                db.rollback()
                flash("Produk tidak ditemukan.", "danger")
                return redirect(url_for("produk"))
            db.execute(
                """
                UPDATE produk
                SET nama_produk = ?, kategori_id = ?, supplier = ?, harga = ?, stok = ?
                WHERE id = ?
                """,
                (name, category, supplier, price, stock, product_id),
            )
            if stock != current["stok"]:
                log_stock(
                    db,
                    product_id,
                    "KOREKSI",
                    current["stok"],
                    stock,
                    referensi="Edit Manual",
                    catatan=f"Ubah stok dari form edit ({current['kode_produk']})",
                )
            changes = []
            if current["nama_produk"] != name:
                changes.append(f"nama: {current['nama_produk']}->{name}")
            if current["harga"] != price:
                changes.append(f"harga: {current['harga']}->{price}")
            if current["stok"] != stock:
                changes.append(f"stok: {current['stok']}->{stock}")
            if current["supplier"] != supplier:
                changes.append(f"supplier: {current['supplier']}->{supplier}")
            if current["kategori_id"] != category:
                changes.append(f"kategori_id: {current['kategori_id']}->{category}")
            log_audit(
                db,
                "UPDATE_PRODUK",
                "produk",
                entitas_id=product_id,
                detail=f"{current['kode_produk']} | " + (", ".join(changes) or "tidak ada perubahan"),
            )
            db.commit()
        flash("Produk berhasil diubah.", "success")
        return redirect(url_for("produk"))
    except (ValueError, sqlite3.IntegrityError) as error:
        flash("Gagal mengubah produk: " + str(error), "danger")
        return product_form(product)


@app.post("/produk/restock/<int:product_id>")
@admin_required
def produk_restock(product_id):
    db = None
    try:
        tipe = request.form.get("tipe", "MASUK").strip().upper()
        if tipe not in {"MASUK", "KELUAR"}:
            raise ValueError("Tipe penyesuaian stok tidak valid.")
        qty = read_int(request.form, "jumlah", "Jumlah", 1, MAX_STOCK)
        catatan = read_text(
            request.form, "catatan", "Catatan", 200, required=False, default=""
        )

        db = get_db_connection()
        db.execute("BEGIN IMMEDIATE")
        product = db.execute("SELECT * FROM produk WHERE id = ?", (product_id,)).fetchone()
        if not product:
            raise ValueError("Produk tidak ditemukan.")

        before_stock = product["stok"]
        if tipe == "MASUK":
            after_stock = before_stock + qty
            if after_stock > MAX_STOCK:
                raise ValueError(f"Total stok tidak boleh melebihi {MAX_STOCK:,}.".replace(",", "."))
        else:
            if before_stock < qty:
                raise ValueError(f"Stok {product['nama_produk']} tidak mencukupi (tersisa {before_stock}).")
            after_stock = before_stock - qty

        db.execute("UPDATE produk SET stok = ? WHERE id = ?", (after_stock, product_id))
        ref = "Restock" if tipe == "MASUK" else "Stok Keluar"
        log_stock(db, product_id, tipe, before_stock, after_stock, referensi=ref, catatan=catatan)
        log_audit(
            db,
            "RESTOCK_PRODUK",
            "produk",
            entitas_id=product_id,
            detail=f"{product['kode_produk']} {tipe} {qty} ({before_stock}->{after_stock}) {catatan}".strip(),
        )
        db.commit()
        flash(f"Stok {product['nama_produk']} berhasil diperbarui ({before_stock} → {after_stock}).", "success")
    except ValueError as error:
        if db is not None:
            db.rollback()
        flash("Gagal menyesuaikan stok: " + str(error), "danger")
    except Exception:
        if db is not None:
            db.rollback()
        app.logger.exception("Kesalahan saat penyesuaian stok produk %s", product_id)
        flash("Gagal menyesuaikan stok karena kesalahan sistem.", "danger")
    finally:
        if db is not None:
            db.close()
    return redirect(url_for("produk"))


@app.post("/produk/hapus/<int:product_id>")
@admin_required
def produk_hapus(product_id):
    with closing(get_db_connection()) as db:
        try:
            old = db.execute("SELECT kode_produk, nama_produk FROM produk WHERE id = ?", (product_id,)).fetchone()
            # Hapus stock_logs terkait produk yang belum pernah bertransaksi agar penghapusan tetap rapi
            has_tx = db.execute(
                "SELECT COUNT(*) AS jml FROM detail_transaksi WHERE produk_id = ?",
                (product_id,),
            ).fetchone()["jml"]
            if has_tx:
                flash("Produk tidak dapat dihapus karena memiliki riwayat transaksi.", "danger")
                return redirect(url_for("produk"))
            db.execute("DELETE FROM stock_logs WHERE produk_id = ?", (product_id,))
            cursor = db.execute("DELETE FROM produk WHERE id = ?", (product_id,))
            if cursor.rowcount == 0:
                db.rollback()
                flash("Produk tidak ditemukan.", "danger")
            else:
                log_audit(
                    db,
                    "DELETE_PRODUK",
                    "produk",
                    entitas_id=product_id,
                    detail=f"Hapus produk {old['kode_produk']} {old['nama_produk']}" if old else "",
                )
                db.commit()
                flash("Produk berhasil dihapus.", "success")
        except sqlite3.IntegrityError:
            db.rollback()
            flash("Produk tidak dapat dihapus karena memiliki riwayat transaksi.", "danger")
    return redirect(url_for("produk"))


@app.route("/kasir")
@login_required
def kasir():
    with closing(get_db_connection()) as db:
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
    return render_template("kasir.html", title="Kasir — SmartPOS", products=products)


@app.post("/kasir/checkout")
@login_required
def checkout():
    db = None
    try:
        items = request.form.get("items", "").strip()
        if len(items) > MAX_ITEMS_PAYLOAD_LEN:
            raise ValueError("Data keranjang terlalu besar.")

        payment = read_int(request.form, "jumlah_bayar", "Jumlah bayar", 0, MAX_INT_MONEY)
        discount = read_int(request.form, "diskon", "Diskon", 0, MAX_INT_MONEY, default=0)

        requested = {}
        for part in items.split(","):
            part = part.strip()
            if not part:
                continue
            pieces = part.split(":")
            if len(pieces) != 2:
                raise ValueError("Format data keranjang tidak valid.")
            try:
                pid, qty = int(pieces[0]), int(pieces[1])
            except ValueError:
                raise ValueError("Format item keranjang harus berupa angka yang valid.")
            if pid <= 0 or qty <= 0 or qty > MAX_ITEM_QTY:
                raise ValueError("Jumlah pembelian tidak valid.")
            new_qty = requested.get(pid, 0) + qty
            if new_qty > MAX_ITEM_QTY:
                raise ValueError("Jumlah pembelian per produk melebihi batas wajar.")
            requested[pid] = new_qty
            if len(requested) > MAX_CART_ITEMS:
                raise ValueError(f"Maksimal {MAX_CART_ITEMS} jenis produk per transaksi.")

        if not requested:
            raise ValueError("Keranjang masih kosong.")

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

        user = current_user()
        # Simpan header transaksi termasuk user_id, kasir_nama, subtotal_harga, dan diskon
        cursor = db.execute(
            """
            INSERT INTO transaksi
                (kode_transaksi, tanggal_transaksi, user_id, kasir_nama, subtotal_harga, diskon, total_harga, jumlah_bayar, kembalian, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'SELESAI')
            """,
            (code, timestamp, user["id"], user["nama_lengkap"], subtotal, discount, total, payment, kembalian),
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
            log_stock(
                db,
                product["id"],
                "PENJUALAN",
                product["stok"],
                product["stok"] - qty,
                referensi=code,
                catatan=f"Terjual {qty} unit",
            )

        log_audit(
            db,
            "CHECKOUT",
            "transaksi",
            entitas_id=transaction_id,
            detail=f"{code} total={total} diskon={discount} item={len(verified)}",
        )

        # MATERI 11: COMMIT menyimpan seluruh transaksi + detail + pengurangan stok + log secara atomik
        db.commit()
        flash("Transaksi berhasil disimpan.", "success")
        return redirect(url_for("transaksi_detail", transaction_id=transaction_id))
    except ValueError as error:
        if db is not None:
            # ROLLBACK membatalkan semua perubahan bila terjadi kesalahan validasi di tengah proses
            db.rollback()
        flash("Transaksi gagal: " + str(error), "danger")
        return redirect(url_for("kasir"))
    except sqlite3.IntegrityError:
        if db is not None:
            db.rollback()
        app.logger.exception("Pelanggaran integritas database saat checkout")
        flash("Transaksi gagal karena data tidak memenuhi aturan database.", "danger")
        return redirect(url_for("kasir"))
    except Exception:
        if db is not None:
            db.rollback()
        app.logger.exception("Kesalahan tak terduga saat checkout")
        flash("Transaksi gagal karena kesalahan sistem. Perubahan telah dibatalkan.", "danger")
        return redirect(url_for("kasir"))
    finally:
        if db is not None:
            db.close()


def transaction_filters(alias=""):
    prefix = f"{alias}." if alias else ""
    code = request.args.get("kode", "").strip()
    start = request.args.get("mulai", "").strip()
    end = request.args.get("sampai", "").strip()
    clauses, params = [], []
    if code:
        clauses.append(f"{prefix}kode_transaksi LIKE ?")
        params.append(f"%{code}%")

    valid_start = None
    if start:
        try:
            valid_start = datetime.strptime(start, "%Y-%m-%d").date()
            clauses.append(f"date({prefix}tanggal_transaksi) >= ?")
            params.append(start)
        except ValueError:
            flash("Format tanggal mulai tidak valid.", "warning")
            start = ""

    valid_end = None
    if end:
        try:
            valid_end = datetime.strptime(end, "%Y-%m-%d").date()
            clauses.append(f"date({prefix}tanggal_transaksi) <= ?")
            params.append(end)
        except ValueError:
            flash("Format tanggal sampai tidak valid.", "warning")
            end = ""

    if valid_start and valid_end and valid_start > valid_end:
        flash("Tanggal awal lebih besar dari tanggal akhir; hasil mungkin kosong.", "warning")

    return code, start, end, clauses, params


@app.route("/transaksi")
@login_required
def transaksi():
    code, start, end, clauses, params = transaction_filters()
    status_filter = request.args.get("status", "").strip().upper()
    if status_filter not in {"SELESAI", "VOID"}:
        status_filter = ""

    summary_where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    list_clauses = list(clauses)
    list_params = list(params)
    if status_filter:
        list_clauses.append("status = ?")
        list_params.append(status_filter)
    list_where_sql = (" WHERE " + " AND ".join(list_clauses)) if list_clauses else ""

    per_page = 6
    page_raw = request.args.get("page", "1").strip()
    page = int(page_raw) if page_raw.isdigit() and int(page_raw) >= 1 else 1

    with closing(get_db_connection()) as db:
        # Ringkasan finansial hanya menghitung transaksi SELESAI (exclude VOID)
        summary = db.execute(
            f"""
            SELECT
                COALESCE(SUM(CASE WHEN status = 'SELESAI' THEN 1 ELSE 0 END), 0) AS total_transaksi,
                COALESCE(SUM(CASE WHEN status = 'VOID' THEN 1 ELSE 0 END), 0) AS total_void,
                COALESCE(SUM(CASE WHEN status = 'SELESAI' THEN subtotal_harga ELSE 0 END), 0) AS total_subtotal,
                COALESCE(SUM(CASE WHEN status = 'SELESAI' THEN diskon ELSE 0 END), 0) AS total_diskon,
                COALESCE(SUM(CASE WHEN status = 'SELESAI' THEN total_harga ELSE 0 END), 0) AS total_pendapatan
            FROM transaksi{summary_where_sql}
            """,
            params,
        ).fetchone()
        total_items = db.execute(
            f"SELECT COUNT(*) AS total FROM transaksi{list_where_sql}",
            list_params,
        ).fetchone()["total"]
        total_pages = max(1, (total_items + per_page - 1) // per_page)
        if page > total_pages:
            page = total_pages
        offset = (page - 1) * per_page

        rows = db.execute(
            f"SELECT * FROM transaksi{list_where_sql} ORDER BY tanggal_transaksi DESC, id DESC LIMIT ? OFFSET ?",
            [*list_params, per_page, offset],
        ).fetchall()

    start_item = offset + 1 if total_items else 0
    end_item = min(offset + per_page, total_items)
    today = datetime.now().date()
    today_iso = today.strftime("%Y-%m-%d")
    week_ago_iso = (today - timedelta(days=6)).strftime("%Y-%m-%d")
    month_start_iso = today.replace(day=1).strftime("%Y-%m-%d")

    return render_template(
        "transaksi.html",
        title="Riwayat Transaksi — SmartPOS",
        transactions=rows,
        summary=summary,
        code=code,
        start=start,
        end=end,
        status_filter=status_filter,
        page=page,
        per_page=per_page,
        total_items=total_items,
        total_pages=total_pages,
        start_item=start_item,
        end_item=end_item,
        today_iso=today_iso,
        week_ago_iso=week_ago_iso,
        month_start_iso=month_start_iso,
        has_filter=bool(code or start or end or status_filter),
    )


@app.route("/transaksi/<int:transaction_id>")
@login_required
def transaksi_detail(transaction_id):
    with closing(get_db_connection()) as db:
        transaction = db.execute(
            "SELECT * FROM transaksi WHERE id = ?",
            (transaction_id,),
        ).fetchone()
        # LEFT JOIN agar arsip struk tetap utuh bila produk suatu saat berubah/diarsipkan
        details = db.execute(
            """
            SELECT d.*, COALESCE(p.kode_produk, '-') AS kode_produk
            FROM detail_transaksi d
            LEFT JOIN produk p ON p.id = d.produk_id
            WHERE d.transaksi_id = ?
            """,
            (transaction_id,),
        ).fetchall()
    if not transaction:
        flash("Transaksi tidak ditemukan.", "danger")
        return redirect(url_for("transaksi"))
    return render_template(
        "transaksi_detail.html",
        title=f"Struk {transaction['kode_transaksi']} — SmartPOS",
        transaction=transaction,
        details=details,
    )


@app.post("/transaksi/<int:transaction_id>/void")
@admin_required
def transaksi_void(transaction_id):
    db = None
    try:
        reason = read_text(request.form, "alasan", "Alasan pembatalan", MAX_REASON_LEN)
        user = current_user()
        db = get_db_connection()
        db.execute("BEGIN IMMEDIATE")

        tx = db.execute("SELECT * FROM transaksi WHERE id = ?", (transaction_id,)).fetchone()
        if not tx:
            raise ValueError("Transaksi tidak ditemukan.")
        if tx["status"] == "VOID":
            raise ValueError("Transaksi ini sudah dibatalkan (VOID) sebelumnya.")

        details = db.execute(
            "SELECT * FROM detail_transaksi WHERE transaksi_id = ?",
            (transaction_id,),
        ).fetchall()

        # Kembalikan stok setiap item secara atomik dan catat ke stock_logs
        for d in details:
            product = db.execute("SELECT id, stok FROM produk WHERE id = ?", (d["produk_id"],)).fetchone()
            if product:
                before_stock = product["stok"]
                after_stock = before_stock + d["jumlah"]
                db.execute("UPDATE produk SET stok = ? WHERE id = ?", (after_stock, product["id"]))
                log_stock(
                    db,
                    product["id"],
                    "VOID",
                    before_stock,
                    after_stock,
                    referensi=tx["kode_transaksi"],
                    catatan=f"Void: {reason}",
                )

        void_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        db.execute(
            """
            UPDATE transaksi
            SET status = 'VOID', void_reason = ?, void_at = ?, void_by = ?
            WHERE id = ?
            """,
            (reason, void_at, user["nama_lengkap"], transaction_id),
        )
        log_audit(
            db,
            "VOID_TRANSAKSI",
            "transaksi",
            entitas_id=transaction_id,
            detail=f"{tx['kode_transaksi']} total={tx['total_harga']} alasan='{reason}'",
        )
        db.commit()
        flash(f"Transaksi {tx['kode_transaksi']} berhasil dibatalkan (VOID) dan stok telah dikembalikan.", "success")
    except ValueError as error:
        if db is not None:
            db.rollback()
        flash("Gagal membatalkan transaksi: " + str(error), "danger")
    except Exception:
        if db is not None:
            db.rollback()
        app.logger.exception("Kesalahan tak terduga saat void transaksi %s", transaction_id)
        flash("Gagal membatalkan transaksi karena kesalahan sistem.", "danger")
    finally:
        if db is not None:
            db.close()
    return redirect(url_for("transaksi_detail", transaction_id=transaction_id))


def make_excel(rows, details, product_recap):
    """Menghasilkan file Excel di memori berisi 3 worksheet: Ringkasan Transaksi, Detail Penjualan, dan Rekap per Produk."""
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
                sanitize_excel_value(row["kode_transaksi"]),
                sanitize_excel_value(row["tanggal_transaksi"]),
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
        detail_sheet.append([sanitize_excel_value(value) for value in row])

    # Worksheet 3: Rekap per Produk
    recap_sheet = workbook.create_sheet("Rekap per Produk")
    recap_sheet.append(
        ["Nomor", "Kode Produk", "Nama Produk", "Kategori", "Supplier", "Total Terjual", "Total Pendapatan"]
    )
    for number, row in enumerate(product_recap, 1):
        recap_sheet.append(
            [
                number,
                sanitize_excel_value(row["kode_produk"]),
                sanitize_excel_value(row["nama_produk"]),
                sanitize_excel_value(row["nama_kategori"]),
                sanitize_excel_value(row["supplier"]),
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
        # Tetapkan auto_filter hanya pada area data (sebelum baris Total ditambahkan)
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

    # Sesuaikan lebar kolom pada seluruh worksheet (abaikan panjang teks rumus)
    for sheet in workbook.worksheets:
        for column in sheet.columns:
            lengths = [
                len(str(c.value))
                for c in column
                if c.value is not None and not (isinstance(c.value, str) and c.value.startswith("="))
            ]
            max_len = max(lengths, default=10)
            sheet.column_dimensions[get_column_letter(column[0].column)].width = min(max(max_len + 3, 13), 30)

    filename = "laporan_penjualan_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".xlsx"
    buffer = io.BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    return buffer, filename


@app.route("/transaksi/export")
@admin_required
def export_excel():
    _, _, _, clauses, params = transaction_filters(alias="t")
    # Laporan penjualan Excel hanya menghitung transaksi SELESAI (exclude VOID)
    clauses.append("t.status = 'SELESAI'")
    where_sql = " WHERE " + " AND ".join(clauses)

    with closing(get_db_connection()) as db:
        rows = db.execute(
            f"SELECT t.* FROM transaksi t{where_sql} ORDER BY t.tanggal_transaksi DESC, t.id DESC",
            params,
        ).fetchall()

        # Mengambil detail item penjualan untuk transaksi yang sesuai filter tanpa batas IN (...)
        details = db.execute(
            f"""
            SELECT t.kode_transaksi, t.tanggal_transaksi, d.nama_produk, d.harga_satuan, d.jumlah, d.subtotal
            FROM detail_transaksi d
            INNER JOIN transaksi t ON t.id = d.transaksi_id
            {where_sql}
            ORDER BY t.tanggal_transaksi DESC, d.id ASC
            """,
            params,
        ).fetchall()

        # Rekap total terjual dan total pendapatan per produk (konsisten dengan Dashboard)
        product_recap = db.execute(
            f"""
            SELECT
                p.kode_produk,
                p.nama_produk,
                k.nama_kategori,
                p.supplier,
                SUM(d.jumlah) AS total_terjual,
                SUM(d.subtotal) AS total_pendapatan
            FROM detail_transaksi d
            INNER JOIN transaksi t ON t.id = d.transaksi_id
            INNER JOIN produk p ON p.id = d.produk_id
            INNER JOIN kategori k ON k.id = p.kategori_id
            {where_sql}
            GROUP BY p.id, p.kode_produk, p.nama_produk, k.nama_kategori, p.supplier
            ORDER BY total_terjual DESC, total_pendapatan DESC
            """,
            params,
        ).fetchall()

        log_audit(db, "EXPORT_EXCEL", "transaksi", detail=f"Export {len(rows)} transaksi")
        db.commit()

    buffer, filename = make_excel(rows, details, product_recap)
    return send_file(
        buffer,
        as_attachment=True,
        download_name=filename,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.route("/stok-log")
@admin_required
def stok_log():
    tipe_filter = request.args.get("tipe", "").strip().upper()
    if tipe_filter not in {"MASUK", "KELUAR", "KOREKSI", "PENJUALAN", "VOID"}:
        tipe_filter = ""
    produk_id_raw = request.args.get("produk_id", "").strip()
    clauses, params = [], []
    if tipe_filter:
        clauses.append("s.tipe = ?")
        params.append(tipe_filter)
    if produk_id_raw.isdigit():
        clauses.append("s.produk_id = ?")
        params.append(int(produk_id_raw))
    where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""

    per_page = 10
    page_raw = request.args.get("page", "1").strip()
    page = int(page_raw) if page_raw.isdigit() and int(page_raw) >= 1 else 1

    with closing(get_db_connection()) as db:
        total_items = db.execute(
            f"SELECT COUNT(*) AS total FROM stock_logs s{where_sql}",
            params,
        ).fetchone()["total"]
        total_pages = max(1, (total_items + per_page - 1) // per_page)
        if page > total_pages:
            page = total_pages
        offset = (page - 1) * per_page

        logs = db.execute(
            f"""
            SELECT s.*, p.kode_produk, p.nama_produk, COALESCE(u.nama_lengkap, 'System') AS pelaku
            FROM stock_logs s
            INNER JOIN produk p ON p.id = s.produk_id
            LEFT JOIN users u ON u.id = s.user_id
            {where_sql}
            ORDER BY s.id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, per_page, offset],
        ).fetchall()
        products = db.execute("SELECT id, kode_produk, nama_produk FROM produk ORDER BY nama_produk ASC").fetchall()

    start_item = offset + 1 if total_items else 0
    end_item = min(offset + per_page, total_items)
    return render_template(
        "stock_log.html",
        title="Mutasi Stok — SmartPOS",
        logs=logs,
        products=products,
        tipe_filter=tipe_filter,
        produk_id=produk_id_raw,
        page=page,
        total_items=total_items,
        total_pages=total_pages,
        start_item=start_item,
        end_item=end_item,
    )


@app.route("/audit-log")
@admin_required
def audit_log():
    keyword = request.args.get("q", "").strip()
    aksi_filter = request.args.get("aksi", "").strip().upper()
    clauses, params = [], []
    if keyword:
        clauses.append("(username LIKE ? OR detail LIKE ? OR entitas LIKE ?)")
        like_term = f"%{keyword}%"
        params.extend([like_term, like_term, like_term])
    if aksi_filter:
        clauses.append("aksi = ?")
        params.append(aksi_filter)
    where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""

    per_page = 10
    page_raw = request.args.get("page", "1").strip()
    page = int(page_raw) if page_raw.isdigit() and int(page_raw) >= 1 else 1

    with closing(get_db_connection()) as db:
        total_items = db.execute(
            f"SELECT COUNT(*) AS total FROM audit_logs{where_sql}",
            params,
        ).fetchone()["total"]
        total_pages = max(1, (total_items + per_page - 1) // per_page)
        if page > total_pages:
            page = total_pages
        offset = (page - 1) * per_page

        logs = db.execute(
            f"SELECT * FROM audit_logs{where_sql} ORDER BY id DESC LIMIT ? OFFSET ?",
            [*params, per_page, offset],
        ).fetchall()
        actions = [
            row["aksi"]
            for row in db.execute("SELECT DISTINCT aksi FROM audit_logs ORDER BY aksi ASC").fetchall()
        ]

    start_item = offset + 1 if total_items else 0
    end_item = min(offset + per_page, total_items)
    return render_template(
        "audit_log.html",
        title="Audit Log — SmartPOS",
        logs=logs,
        actions=actions,
        q=keyword,
        aksi_filter=aksi_filter,
        page=page,
        total_items=total_items,
        total_pages=total_pages,
        start_item=start_item,
        end_item=end_item,
    )


@app.route("/pengguna")
@admin_required
def pengguna():
    with closing(get_db_connection()) as db:
        users = db.execute(
            "SELECT id, username, nama_lengkap, role, is_active, created_at FROM users ORDER BY role ASC, username ASC"
        ).fetchall()
    return render_template("pengguna.html", title="Manajemen Pengguna — SmartPOS", users=users)


@app.post("/pengguna/tambah")
@admin_required
def pengguna_tambah():
    try:
        username = read_text(request.form, "username", "Username", MAX_USERNAME_LEN).lower()
        nama_lengkap = read_text(request.form, "nama_lengkap", "Nama lengkap", MAX_NAME_LEN)
        role = request.form.get("role", "kasir").strip().lower()
        if role not in {"admin", "kasir"}:
            raise ValueError("Role harus 'admin' atau 'kasir'.")
        password = request.form.get("password", "")[:MAX_PASSWORD_LEN]
        if len(password) < 6:
            raise ValueError("Password minimal 6 karakter.")
        if not username.replace("_", "").replace(".", "").isalnum():
            raise ValueError("Username hanya boleh berisi huruf, angka, titik, atau garis bawah.")

        with closing(get_db_connection()) as db:
            cursor = db.execute(
                "INSERT INTO users (username, nama_lengkap, password_hash, role) VALUES (?, ?, ?, ?)",
                (username, nama_lengkap, generate_password_hash(password), role),
            )
            log_audit(
                db,
                "CREATE_USER",
                "user",
                entitas_id=cursor.lastrowid,
                detail=f"Buat user '{username}' ({role})",
            )
            db.commit()
        flash(f"Pengguna '{username}' berhasil ditambahkan.", "success")
    except sqlite3.IntegrityError:
        flash("Username sudah digunakan.", "danger")
    except ValueError as error:
        flash("Gagal menambah pengguna: " + str(error), "danger")
    return redirect(url_for("pengguna"))


@app.post("/pengguna/<int:user_id>/toggle")
@admin_required
def pengguna_toggle(user_id):
    if user_id == current_user()["id"]:
        flash("Tidak dapat menonaktifkan akun yang sedang dipakai.", "danger")
        return redirect(url_for("pengguna"))
    with closing(get_db_connection()) as db:
        row = db.execute("SELECT id, username, is_active FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            flash("Pengguna tidak ditemukan.", "danger")
            return redirect(url_for("pengguna"))
        new_state = 0 if row["is_active"] else 1
        db.execute("UPDATE users SET is_active = ? WHERE id = ?", (new_state, user_id))
        status_label = "diaktifkan" if new_state else "dinonaktifkan"
        log_audit(
            db,
            "TOGGLE_USER",
            "user",
            entitas_id=user_id,
            detail=f"Akun '{row['username']}' {status_label}",
        )
        db.commit()
    flash(f"Akun '{row['username']}' berhasil {status_label}.", "success")
    return redirect(url_for("pengguna"))


@app.post("/pengguna/<int:user_id>/reset-password")
@admin_required
def pengguna_reset_password(user_id):
    new_pw = request.form.get("password_baru", "")[:MAX_PASSWORD_LEN]
    if len(new_pw) < 6:
        flash("Password baru minimal 6 karakter.", "danger")
        return redirect(url_for("pengguna"))
    with closing(get_db_connection()) as db:
        row = db.execute("SELECT id, username FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            flash("Pengguna tidak ditemukan.", "danger")
            return redirect(url_for("pengguna"))
        db.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (generate_password_hash(new_pw), user_id),
        )
        log_audit(
            db,
            "RESET_PASSWORD",
            "user",
            entitas_id=user_id,
            detail=f"Reset password akun '{row['username']}'",
        )
        db.commit()
    flash(f"Password untuk '{row['username']}' berhasil direset.", "success")
    return redirect(url_for("pengguna"))


def _resolve_backup_path(filename):
    """Memvalidasi nama file backup dan memastikan path tetap di dalam BACKUP_DIR."""
    if (
        Path(filename).name != filename
        or not filename.startswith(BACKUP_PREFIX)
        or not filename.endswith(".db")
    ):
        return None
    backup_root = BACKUP_DIR.resolve()
    target = (BACKUP_DIR / filename).resolve()
    if not target.is_relative_to(backup_root) or not target.is_file():
        return None
    return target


def _prune_old_backups():
    """Menjaga jumlah file backup otomatis agar disk tidak penuh."""
    backup_files = sorted(
        [
            p
            for p in BACKUP_DIR.iterdir()
            if p.is_file() and p.name.startswith(BACKUP_PREFIX) and p.suffix == ".db"
        ],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    removed = 0
    for stale in backup_files[MAX_BACKUP_FILES:]:
        try:
            stale.unlink()
            removed += 1
        except OSError:
            app.logger.warning("Gagal menghapus backup lama: %s", stale.name)
    return removed


def _validate_backup_db(path):
    """Memvalidasi integritas file SQLite dan keberadaan tabel wajib sebelum restore."""
    try:
        with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as check_conn:
            integrity = check_conn.execute("PRAGMA integrity_check").fetchone()
            if not integrity or str(integrity[0]).lower() != "ok":
                raise ValueError("File backup rusak atau gagal melewati PRAGMA integrity_check.")
            tables = {
                row[0]
                for row in check_conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
            missing = REQUIRED_BACKUP_TABLES - tables
            if missing:
                raise ValueError("Struktur tabel backup tidak lengkap: " + ", ".join(sorted(missing)))
    except sqlite3.DatabaseError as error:
        raise ValueError("File backup rusak atau bukan database SQLite yang valid.") from error


@app.route("/backup")
@admin_required
def backup():
    raw_files = sorted(
        [
            p
            for p in BACKUP_DIR.iterdir()
            if p.is_file() and p.name.startswith(BACKUP_PREFIX) and p.suffix == ".db"
        ],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    files = []
    for p in raw_files:
        st = p.stat()
        files.append(
            {
                "name": p.name,
                "mtime": st.st_mtime,
                "size_kb": round(st.st_size / 1024, 1),
                "is_prerestore": "prerestore" in p.name,
            }
        )
    return render_template(
        "backup.html",
        title="Backup Database — SmartPOS",
        files=files,
        max_backups=MAX_BACKUP_FILES,
    )


@app.post("/backup/create")
@admin_required
def backup_create():
    filename = f"{BACKUP_PREFIX}{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.db"
    target = BACKUP_DIR / filename
    try:
        with closing(get_db_connection()) as source, closing(sqlite3.connect(target)) as destination:
            # Menggunakan API resmi SQLite backup() agar salinan tetap konsisten meski DB aktif
            source.backup(destination)
        pruned = _prune_old_backups()
        with closing(get_db_connection()) as db:
            detail = filename + (f" (hapus {pruned} backup lama)" if pruned else "")
            log_audit(db, "BACKUP_CREATE", "backup", detail=detail)
            db.commit()
        msg = f"Backup berhasil dibuat: {filename}"
        if pruned:
            msg += f" ({pruned} backup terlama dibersihkan otomatis)."
        flash(msg, "success")
    except Exception:
        app.logger.exception("Gagal membuat backup database: %s", filename)
        if target.exists():
            try:
                target.unlink()
            except OSError:
                app.logger.warning("Gagal menghapus file backup parsial: %s", target)
        flash("Backup database gagal dibuat karena kesalahan sistem.", "danger")
    return redirect(url_for("backup"))


@app.post("/backup/restore/<path:filename>")
@admin_required
def backup_restore(filename):
    target = _resolve_backup_path(filename)
    if not target:
        abort(404)
    safety_name = f"{BACKUP_PREFIX}prerestore_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.db"
    safety_path = BACKUP_DIR / safety_name
    try:
        _validate_backup_db(target)
        # Buat backup pengaman kondisi saat ini sebelum menimpa DB aktif
        with closing(get_db_connection()) as current_db, closing(sqlite3.connect(safety_path)) as safety_db:
            current_db.backup(safety_db)
        # Restore melalui SQLite Connection.backup() agar aman pada mode WAL
        with closing(sqlite3.connect(f"file:{target}?mode=ro", uri=True)) as src, closing(get_db_connection()) as dst:
            src.backup(dst)
        _prune_old_backups()
        with closing(get_db_connection()) as db:
            log_audit(
                db,
                "BACKUP_RESTORE",
                "backup",
                detail=f"Restore dari {filename} (cadangan aman: {safety_name})",
            )
            db.commit()
        flash(f"Database berhasil dipulihkan dari {filename}. Cadangan pengaman disimpan: {safety_name}.", "success")
    except ValueError as error:
        flash("Restore dibatalkan: " + str(error), "danger")
    except Exception:
        app.logger.exception("Gagal restore database dari %s", filename)
        flash("Restore database gagal karena kesalahan sistem. Cadangan pengaman tersedia bila sudah dibuat.", "danger")
    return redirect(url_for("backup"))


@app.post("/backup/delete/<path:filename>")
@admin_required
def backup_delete(filename):
    target = _resolve_backup_path(filename)
    if not target:
        abort(404)
    try:
        target.unlink()
        with closing(get_db_connection()) as db:
            log_audit(db, "BACKUP_DELETE", "backup", detail=f"Hapus backup {filename}")
            db.commit()
        flash(f"File backup {filename} berhasil dihapus.", "success")
    except OSError:
        app.logger.exception("Gagal menghapus backup %s", filename)
        flash("Gagal menghapus file backup.", "danger")
    return redirect(url_for("backup"))


@app.get("/backup/download/<path:filename>")
@admin_required
def backup_download(filename):
    if not _resolve_backup_path(filename):
        abort(404)
    return send_from_directory(BACKUP_DIR, filename, as_attachment=True)


if __name__ == "__main__":
    initialize_database()
    debug_mode = os.environ.get("FLASK_DEBUG", "0").lower() in {"1", "true", "yes"}
    app.run(debug=debug_mode, host="127.0.0.1", port=5000)
