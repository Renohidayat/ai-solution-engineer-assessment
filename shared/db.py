"""Satu cara membuka SQLite untuk semua opsi."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def connect(path):
    """Commit kalau blok sukses, rollback kalau error, koneksi selalu ditutup.

    Rollback mencakup INSERT/UPDATE/DELETE. CREATE TABLE dan executescript()
    langsung tersimpan.
    """
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row  # baris bisa diakses dengan nama kolom
    conn.execute("PRAGMA foreign_keys = ON")  # default SQLite: mati
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
