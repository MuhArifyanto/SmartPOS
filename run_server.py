"""Menjalankan SmartPOS menggunakan WSGI server produksi Waitress."""
import os
from waitress import serve

from app import app
from init_db import initialize_database

if __name__ == "__main__":
    initialize_database()
    host = os.environ.get("SMARTPOS_HOST", "127.0.0.1")
    port = int(os.environ.get("SMARTPOS_PORT", "5000"))
    threads = int(os.environ.get("SMARTPOS_THREADS", "4"))
    print(f"SmartPOS berjalan dengan Waitress di http://{host}:{port} (threads={threads})")
    serve(app, host=host, port=port, threads=threads)
