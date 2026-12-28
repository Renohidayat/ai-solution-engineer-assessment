"""Test normal dan negatif untuk Option A (Fraud & Risk)."""
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.db import ingest_dir
from app.generate import DEFAULT_AS_OF, generate_dataset
from app.main import app
from app.scoring import CustomerNotFoundError, InvalidInputError, score_customer, score_queue
from shared.db import connect

OPTION_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture()
def seeded_db(tmp_path):
    data_dir = tmp_path / "data"
    db_path = tmp_path / "fraud.db"
    generate_dataset(data_dir, seed=42)
    ingest_dir(data_dir, db_path)
    return data_dir, db_path


def test_generator_deterministik(tmp_path):
    d1, d2 = tmp_path / "d1", tmp_path / "d2"
    generate_dataset(d1, seed=42)
    generate_dataset(d2, seed=42)
    for name in ("customers.csv", "devices.csv", "logins.csv", "transactions.csv", "reviewed_outcomes.csv"):
        assert (d1 / name).read_text(encoding="utf-8") == (d2 / name).read_text(encoding="utf-8")


def test_ingestion_idempoten_dan_karantina_beralasan(seeded_db):
    data_dir, db_path = seeded_db
    with connect(db_path) as conn:
        c1 = conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
        t1 = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
        q1 = conn.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0]
        reasons = {r[0] for r in conn.execute("SELECT DISTINCT reason FROM quarantine")}

    # Re-ingest file yang sama: tidak boleh double counting atau gandakan karantina
    ingest_dir(data_dir, db_path)
    with connect(db_path) as conn:
        c2 = conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
        t2 = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
        q2 = conn.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0]

    assert c1 == c2 == 240
    assert t1 == t2
    assert q1 == q2 and q1 > 0
    assert {"invalid_identifier", "invalid_timestamp", "duplicate_in_file", "unknown_customer", "invalid_amount"}.issubset(reasons)


def test_temporal_leakage_tidak_mengubah_skor(seeded_db):
    _, db_path = seeded_db
    before = score_customer(db_path, "CUST-0055", DEFAULT_AS_OF)

    # Suntikkan ledakan transaksi & login gagal TEPAT pada dan SESUDAH as-of
    with connect(db_path) as conn:
        for i in range(10):
            conn.execute(
                "INSERT INTO transactions VALUES (?, ?, ?, ?, ?, ?, ?)",
                (f"TX-888{i:02d}", "CUST-0055", "DEV-0060", "2026-11-30T23:59:59Z", 50_000_000, "cashout", "ok"),
            )
            conn.execute(
                "INSERT INTO logins VALUES (?, ?, ?, ?, ?, ?)",
                (f"EVT-888{i:02d}", "CUST-0055", "DEV-0060", "2026-12-01T00:05:00Z", "XX", "fail"),
            )

    after = score_customer(db_path, "CUST-0055", DEFAULT_AS_OF)
    assert after["rule_score"] == before["rule_score"]
    assert after["features"] == before["features"]
    assert after["reason_codes"] == before["reason_codes"]


def test_legacy_blocked_tidak_memengaruhi_skor(seeded_db):
    _, db_path = seeded_db
    before = score_customer(db_path, "CUST-0080", DEFAULT_AS_OF)
    flipped = 0 if before["legacy_blocked_context"] else 1
    with connect(db_path) as conn:
        conn.execute("UPDATE customers SET legacy_blocked = ? WHERE customer_id = ?", (flipped, "CUST-0080"))
    after = score_customer(db_path, "CUST-0080", DEFAULT_AS_OF)
    assert after["rule_score"] == before["rule_score"]
    assert after["features"] == before["features"]


def test_device_keluarga_tidak_otomatis_fraud(seeded_db):
    _, db_path = seeded_db
    # CUST-0019..0021 berbagi satu device keluarga domestik (DEV-0004)
    detail = score_customer(db_path, "CUST-0019", DEFAULT_AS_OF)
    assert detail["evidence"]["max_other_accounts_on_device"] == 2
    assert detail["evidence"]["family_tolerated"] is True
    assert detail["features"]["shared_device_excess"] == 0
    assert "SUSPICIOUS_SHARED_DEVICE" not in detail["reason_codes"]
    assert "FAMILY_SHARED_TOLERATED" in detail["reason_codes"]


def test_pelanggan_tidak_dikenal_error_rapi_bukan_skor_nol(seeded_db, monkeypatch):
    _, db_path = seeded_db
    with pytest.raises(CustomerNotFoundError):
        score_customer(db_path, "CUST-9999", DEFAULT_AS_OF)

    monkeypatch.setenv("OPTION_A_DB", str(db_path))
    client = TestClient(app)
    resp = client.get("/api/customers/CUST-9999")
    assert resp.status_code == 404

    proc = subprocess.run(
        [sys.executable, str(OPTION_DIR / "cli.py"), "score", "--db", str(db_path), "--customer-id", "CUST-9999"],
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0
    assert "tidak ditemukan" in proc.stderr.lower()


def test_api_ui_dan_validasi_input(seeded_db, monkeypatch):
    _, db_path = seeded_db
    monkeypatch.setenv("OPTION_A_DB", str(db_path))
    client = TestClient(app)

    assert client.get("/").status_code == 200
    assert client.get("/customers/CUST-0001").status_code == 200
    assert client.get("/api/queue?as_of=bukan-tanggal").status_code == 400
    assert client.get("/api/queue?method=ngawur").status_code == 400

    q = client.get("/api/queue?limit=20").json()
    assert len(q["queue"]) == 20
    scores = [r["score"] for r in q["queue"]]
    assert scores == sorted(scores, reverse=True)
    assert "bukan bukti fraud" in q["disclaimer"].lower()
    assert "tanpa klaim akurasi" in q["comparison"]["note"].lower()
    assert client.get("/api/quarantine").json()["total"] > 0

    with pytest.raises(InvalidInputError):
        score_queue(db_path, "tanggal-salah")
