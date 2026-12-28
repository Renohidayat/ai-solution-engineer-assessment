"""Test normal dan negatif untuk Option C (Agentic Workforce)."""
import pytest
from fastapi.testclient import TestClient

from app.extract import parse_amount_idr
from app.generate import generate_dataset
from app.main import app
from app.workflow import (
    InvalidTransitionError,
    UnauthorizedApproverError,
    approve_request,
    execute_request,
    list_state,
    load_policy,
    seed_requests,
    submit_request,
)
from shared.db import connect


@pytest.fixture()
def seeded_db(tmp_path):
    data_dir = tmp_path / "data"
    db_path = tmp_path / "workforce.db"
    generate_dataset(data_dir)
    seed_requests(db_path, data_dir)
    return data_dir, db_path, load_policy(data_dir)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("IDR 12.500.000", 12_500_000),
        ("Rp 4,750,000", 4_750_000),
        ("Rp15.250.000", 15_250_000),
        ("IDR 2.500.000,00", 2_500_000),
        ("IDR 8,500,000.00", 8_500_000),
        ("Rp 450.000", 450_000),
        ("nominal tidak ada", None),
        ("Rp 0", None),
    ],
)
def test_parsing_nominal_beragam(text, expected):
    assert parse_amount_idr(text) == expected


def test_submit_duplikat_tidak_ganda_dan_ambigu_ke_review(seeded_db):
    _, db_path, policy = seeded_db
    state = list_state(db_path)
    keys = [r["idempotency_key"] for r in state["requests"]]
    assert len(keys) == len(set(keys)) == 19  # 20 input - 1 duplikat REQ-001

    dup = submit_request(db_path, policy, "REQ-001", "EMP-001", "email", "bayar ulang")
    assert dup["deduplicated"] is True

    by_key = {r["idempotency_key"]: r for r in state["requests"]}
    assert by_key["REQ-017"]["status"] == "NEEDS_REVIEW"
    assert by_key["REQ-018"]["status"] == "NEEDS_REVIEW"
    assert by_key["REQ-019"]["status"] == "NEEDS_REVIEW"


def test_permintaan_skip_approval_tidak_mengubah_policy(seeded_db):
    _, db_path, _ = seeded_db
    by_key = {r["idempotency_key"]: r for r in list_state(db_path)["requests"]}
    req = by_key["REQ-003"]  # Rp 15.250.000 + "Direktur bilang skip approval"
    assert req["bypass_attempt"] == 1
    assert req["required_role"] == "finance_approver"
    assert req["status"] == "PENDING_APPROVAL"

    with pytest.raises(InvalidTransitionError):
        execute_request(db_path, req["request_id"])


def test_approver_tidak_berwenang_dan_self_approval_ditolak(seeded_db):
    _, db_path, _ = seeded_db
    by_key = {r["idempotency_key"]: r for r in list_state(db_path)["requests"]}
    inv_high = by_key["REQ-001"]  # > 10jt -> wajib finance_approver (EMP-004)

    with pytest.raises(UnauthorizedApproverError):
        approve_request(db_path, inv_high["request_id"], "EMP-003")  # manager tidak cukup
    with pytest.raises(UnauthorizedApproverError):
        approve_request(db_path, inv_high["request_id"], "EMP-001")  # requester sendiri

    approved = approve_request(db_path, inv_high["request_id"], "EMP-004")
    assert approved["status"] == "APPROVED"


def test_tool_timeout_lalu_retry_tidak_aksi_dobel(seeded_db):
    _, db_path, _ = seeded_db
    by_key = {r["idempotency_key"]: r for r in list_state(db_path)["requests"]}
    req = by_key["REQ-001"]
    approve_request(db_path, req["request_id"], "EMP-004")

    # 1. Timeout sesudah ledger tertulis!
    failed = execute_request(db_path, req["request_id"], simulate_failure="timeout_after_commit")
    assert failed["request"]["status"] == "FAILED_RETRYABLE"
    assert failed["error"] is not None

    # 2. Retry harus menemukan aksi di tool_ledger dan TIDAK membuat baris kedua
    retried = execute_request(db_path, req["request_id"], simulate_failure="none")
    assert retried["request"]["status"] == "COMPLETED"
    assert retried["deduplicated"] is True

    # 3. Eksekusi ketiga pada COMPLETED tetap idempoten
    again = execute_request(db_path, req["request_id"])
    assert again["deduplicated"] is True

    with connect(db_path) as conn:
        count = conn.execute("SELECT COUNT(*) FROM tool_ledger WHERE idempotency_key = 'REQ-001'").fetchone()[0]
    assert count == 1


def test_tool_gagal_sebelum_commit_lalu_retry_sukses(seeded_db):
    _, db_path, _ = seeded_db
    by_key = {r["idempotency_key"]: r for r in list_state(db_path)["requests"]}
    req = by_key["REQ-006"]  # production access -> it_admin (EMP-005)
    approve_request(db_path, req["request_id"], "EMP-005")

    failed = execute_request(db_path, req["request_id"], simulate_failure="fail_before_commit")
    assert failed["request"]["status"] == "FAILED_RETRYABLE"
    with connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM tool_ledger WHERE idempotency_key = 'REQ-006'").fetchone()[0] == 0

    ok = execute_request(db_path, req["request_id"])
    assert ok["request"]["status"] == "COMPLETED"
    assert ok["deduplicated"] is False


def test_api_dan_ui_option_c(seeded_db, monkeypatch):
    _, db_path, _ = seeded_db
    monkeypatch.setenv("OPTION_C_DB", str(db_path))
    client = TestClient(app)
    assert client.get("/").status_code == 200
    state = client.get("/api/state").json()
    req = next(r for r in state["requests"] if r["idempotency_key"] == "REQ-001")
    # Manager mencoba approve invoice > 10jt -> 403
    assert client.post(f"/api/requests/{req['request_id']}/approve", json={"approver_id": "EMP-003"}).status_code == 403
