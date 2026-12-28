"""Test normal dan negatif untuk Option D (Data Governance & Privacy)."""
import csv
import json
import logging

import pytest
from fastapi.testclient import TestClient

from app.generate import generate_dataset
from app.main import app
from app.scanner import classify_column, get_overview, is_plausible_nik, load_registry, review_finding, scan_all_sources
from shared.db import connect


@pytest.fixture()
def scanned_db(tmp_path):
    data_dir = tmp_path / "data"
    db_path = tmp_path / "governance.db"
    generate_dataset(data_dir, seed=42)
    load_registry(data_dir, db_path)
    scan_all_sources(db_path)
    return data_dir, db_path


def test_false_positive_16_digit_bukan_nik(scanned_db):
    _, db_path = scanned_db
    assert is_plausible_nik("9900000000000001") is False
    assert is_plausible_nik("3171011508920001") is True

    # Bahkan jika ditaruh di kolom bernama netral, nomor order 16 digit tidak jadi NIK
    neutral = classify_column("generic", "col_z", ["9900000000000001", "9900000000000002"])
    assert all(c["pii_type"] != "nik" for c in neutral)
    assert any(c["pii_type"] == "order_id_16d" for c in neutral)

    ov = get_overview(db_path)
    order_claims = [f for f in ov["findings"] if f["source_id"] == "SRC-ORDERS" and f["column_name"] == "order_number"]
    assert order_claims and all(f["pii_type"] != "nik" for f in order_claims)

    hr_nik = [f for f in ov["findings"] if f["source_id"] == "SRC-HR" and f["pii_type"] == "nik"]
    assert hr_nik and hr_nik[0]["sensitivity"] == "restricted"


def test_metadata_hilang_tidak_crash_dan_picu_policy(scanned_db):
    _, db_path = scanned_db
    ov = get_overview(db_path)
    codes = {(v["source_id"], v["policy_code"]) for v in ov["violations"]}
    assert ("SRC-HR", "POL-MISSING-METADATA") in codes
    assert ("SRC-LOGS", "POL-MISSING-METADATA") in codes
    assert ("SRC-HR", "POL-ACCESS-RESTRICTED") in codes
    assert "compliant" in ov["disclaimer"].lower()


def test_kolom_tak_informatif_dan_freetext_terdeteksi(scanned_db):
    _, db_path = scanned_db
    ov = get_overview(db_path)
    pairs = {(f["source_id"], f["column_name"], f["pii_type"]) for f in ov["findings"]}
    assert ("SRC-CRM", "col_x", "email") in pairs
    assert ("SRC-CRM", "notes", "email") in pairs
    assert ("SRC-ORDERS", "col_memo", "email") in pairs
    assert ("SRC-LOGS", "payload_blob", "email") in pairs
    assert ("SRC-LOGS", "payload_blob", "phone") in pairs
    assert ("SRC-HR", "birth_date+home_city", "quasi_identifier_combo") in pairs


def test_nilai_sensitif_tidak_bocor_ke_findings_api_ui_maupun_log(scanned_db, monkeypatch, caplog):
    data_dir, db_path = scanned_db
    # Kumpulkan nilai mentah dari semua CSV sintetis
    raw_secrets: list[str] = []
    with (data_dir / "crm_customers.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            raw_secrets.extend([r["col_x"], r["contact_num"], r["full_name"]])
    with (data_dir / "hr_employees.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            raw_secrets.extend([r["national_id"], r["employee_name"]])

    with caplog.at_level(logging.INFO):
        scan_all_sources(db_path)

    ov_text = json.dumps(get_overview(db_path))
    monkeypatch.setenv("OPTION_D_DB", str(db_path))
    client = TestClient(app)
    html = client.get("/").text
    api_text = client.get("/api/overview").text
    log_text = caplog.text

    for secret in raw_secrets:
        assert secret not in ov_text
        assert secret not in html
        assert secret not in api_text
        assert secret not in log_text


def test_review_false_positive_dan_audit_trail(scanned_db):
    _, db_path = scanned_db
    ov = get_overview(db_path)
    target = next(f for f in ov["findings"] if f["source_id"] == "SRC-ORDERS" and f["column_name"] == "col_memo")
    updated = review_finding(db_path, target["finding_id"], "FALSE_POSITIVE", "rina", note="dummy email uji")
    assert updated["review_status"] == "FALSE_POSITIVE"

    # Re-scan harus mempertahankan keputusan FALSE_POSITIVE
    scan_all_sources(db_path)
    with connect(db_path) as conn:
        row = conn.execute("SELECT review_status FROM findings WHERE finding_id = ?", (target["finding_id"],)).fetchone()
        audits = conn.execute("SELECT COUNT(*) FROM audit_trail WHERE finding_id = ?", (target["finding_id"],)).fetchone()[0]
    assert row["review_status"] == "FALSE_POSITIVE"
    assert audits == 1
