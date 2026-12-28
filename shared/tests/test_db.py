import sqlite3

import pytest

from shared.db import connect


def make_table(path):
    with connect(path) as conn:
        conn.execute("CREATE TABLE item (name TEXT UNIQUE)")


def read_names(path):
    with connect(path) as conn:
        return [row["name"] for row in conn.execute("SELECT name FROM item")]


def test_data_tersimpan_dan_folder_dibuat_otomatis(tmp_path):
    path = tmp_path / "folder-baru" / "app.db"
    make_table(path)
    with connect(path) as conn:
        conn.execute("INSERT INTO item VALUES (?)", ("a",))
    assert read_names(path) == ["a"]


def test_error_di_tengah_membatalkan_semua_insert(tmp_path):
    path = tmp_path / "app.db"
    make_table(path)
    with pytest.raises(sqlite3.IntegrityError):
        with connect(path) as conn:
            conn.execute("INSERT INTO item VALUES (?)", ("a",))
            conn.execute("INSERT INTO item VALUES (?)", ("a",))  # duplikat
    assert read_names(path) == []


def test_foreign_key_ditegakkan(tmp_path):
    path = tmp_path / "app.db"
    with connect(path) as conn:
        conn.execute("CREATE TABLE customer (id TEXT PRIMARY KEY)")
        conn.execute("CREATE TABLE device (customer_id TEXT REFERENCES customer(id))")
    with pytest.raises(sqlite3.IntegrityError):
        with connect(path) as conn:
            conn.execute("INSERT INTO device VALUES (?)", ("tidak-ada",))


def test_koneksi_ditutup_setelah_blok(tmp_path):
    with connect(tmp_path / "app.db") as conn:
        pass
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")
