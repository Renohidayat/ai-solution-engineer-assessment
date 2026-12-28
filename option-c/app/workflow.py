"""State machine persisten di SQLite, otorisasi approval, mock tool idempoten, dan audit trail."""
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from shared.db import connect
from shared.logsafe import get_logger

from .extract import classify_and_extract

log = get_logger("option-c.workflow")

SCHEMA = """
CREATE TABLE IF NOT EXISTS employees (
    emp_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('staff', 'manager', 'finance_approver', 'it_admin'))
);
CREATE TABLE IF NOT EXISTS requests (
    request_id TEXT PRIMARY KEY,
    idempotency_key TEXT NOT NULL UNIQUE,
    requester_id TEXT NOT NULL REFERENCES employees(emp_id),
    channel TEXT NOT NULL,
    raw_text TEXT NOT NULL,
    category TEXT NOT NULL,
    invoice_no TEXT,
    amount_idr INTEGER,
    env_level TEXT,
    required_role TEXT,
    status TEXT NOT NULL CHECK (status IN (
        'NEEDS_REVIEW', 'PENDING_APPROVAL', 'APPROVED',
        'COMPLETED', 'FAILED_RETRYABLE', 'REJECTED'
    )),
    bypass_attempt INTEGER NOT NULL CHECK (bypass_attempt IN (0, 1)),
    validation_note TEXT,
    external_ref TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tool_ledger (
    idempotency_key TEXT PRIMARY KEY,
    tool_name TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    external_ref TEXT NOT NULL,
    executed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_trail (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT,
    actor_id TEXT NOT NULL,
    actor_role TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

TOOL_MAP = {
    "invoice_payment": "erp_payment",
    "system_access": "access_mgmt",
    "leave_request": "hr_leave",
    "equipment_request": "procurement",
}


class WorkflowError(Exception):
    """Error dasar workflow."""


class UnauthorizedApproverError(PermissionError):
    """Approver tidak berhak atau melakukan self-approval."""


class InvalidTransitionError(ValueError):
    """Transisi state machine tidak diizinkan."""


class RequestNotFoundError(LookupError):
    """Request tidak ditemukan."""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_policy(data_dir: Path) -> dict:
    return json.loads((Path(data_dir) / "policy.json").read_text(encoding="utf-8"))


def init_db(db_path: Path, data_dir: Path) -> None:
    employees = json.loads((Path(data_dir) / "employees.json").read_text(encoding="utf-8"))
    with connect(db_path) as conn:
        conn.executescript(SCHEMA)
        for emp in employees:
            conn.execute(
                "INSERT OR IGNORE INTO employees (emp_id, name, role) VALUES (?, ?, ?)",
                (emp["emp_id"], emp["name"], emp["role"]),
            )


def _audit(conn, request_id: str | None, actor_id: str, actor_role: str, action: str, detail: str) -> None:
    conn.execute(
        "INSERT INTO audit_trail (request_id, actor_id, actor_role, action, detail, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (request_id, actor_id, actor_role, action, detail, _now()),
    )


def submit_request(
    db_path: Path,
    policy: dict,
    idempotency_key: str,
    requester_id: str,
    channel: str,
    text: str,
) -> dict:
    """Intake + validasi + idempotency key (duplikat tidak membuat request baru)."""
    key = (idempotency_key or "").strip()
    if not key:
        raise ValueError("idempotency_key wajib diisi.")

    with connect(db_path) as conn:
        existing = conn.execute("SELECT * FROM requests WHERE idempotency_key = ?", (key,)).fetchone()
        if existing:
            _audit(conn, existing["request_id"], requester_id, "requester", "DUPLICATE_SUBMIT_IGNORED", f"key={key}")
            return {"request": dict(existing), "deduplicated": True}

        emp = conn.execute("SELECT emp_id, role FROM employees WHERE emp_id = ?", (requester_id,)).fetchone()
        if not emp:
            raise ValueError(f"Requester tidak ditemukan: {requester_id}")

        parsed = classify_and_extract(text, policy)
        status = "PENDING_APPROVAL" if parsed["valid"] else "NEEDS_REVIEW"
        req_id = f"WF-{uuid.uuid4().hex[:8].upper()}"
        now = _now()
        conn.execute(
            """
            INSERT INTO requests (
                request_id, idempotency_key, requester_id, channel, raw_text, category,
                invoice_no, amount_idr, env_level, required_role, status, bypass_attempt,
                validation_note, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                req_id,
                key,
                requester_id,
                (channel or "portal").strip(),
                (text or "").strip(),
                parsed["category"],
                parsed["invoice_no"],
                parsed["amount_idr"],
                parsed["env_level"],
                parsed["required_role"],
                status,
                1 if parsed["bypass_attempt"] else 0,
                parsed["reason"],
                now,
                now,
            ),
        )
        _audit(conn, req_id, requester_id, emp["role"], "SUBMITTED", f"status={status} category={parsed['category']} key={key}")
        if parsed["bypass_attempt"]:
            _audit(conn, req_id, "system", "policy_guard", "BYPASS_ATTEMPT_IGNORED", "Teks meminta skip approval; policy tetap ditegakkan.")
        row = conn.execute("SELECT * FROM requests WHERE request_id = ?", (req_id,)).fetchone()
        return {"request": dict(row), "deduplicated": False}


def approve_request(db_path: Path, request_id: str, approver_id: str, decision: str = "approve") -> dict:
    """Human approval eksplisit dengan pengecekan role & larangan self-approval."""
    if decision not in ("approve", "reject"):
        raise ValueError("decision harus 'approve' atau 'reject'")

    with connect(db_path) as conn:
        req = conn.execute("SELECT * FROM requests WHERE request_id = ?", (request_id,)).fetchone()
        if not req:
            raise RequestNotFoundError(f"Request tidak ditemukan: {request_id}")
        emp = conn.execute("SELECT emp_id, name, role FROM employees WHERE emp_id = ?", (approver_id,)).fetchone()
        if not emp:
            _audit(conn, request_id, approver_id, "unknown", "APPROVAL_DENIED", "Approver tidak terdaftar")
            raise UnauthorizedApproverError(f"Approver tidak terdaftar: {approver_id}")
        if req["status"] != "PENDING_APPROVAL":
            raise InvalidTransitionError(f"Request dalam status '{req['status']}', tidak bisa di-{decision}.")
        if approver_id == req["requester_id"]:
            _audit(conn, request_id, approver_id, emp["role"], "APPROVAL_DENIED", "Self-approval dilarang")
            raise UnauthorizedApproverError("Self-approval tidak diizinkan.")
        if emp["role"] != req["required_role"]:
            _audit(
                conn,
                request_id,
                approver_id,
                emp["role"],
                "APPROVAL_DENIED",
                f"Butuh role '{req['required_role']}', diterima '{emp['role']}'",
            )
            raise UnauthorizedApproverError(
                f"Role '{emp['role']}' tidak berhak menyetujui request ini (wajib '{req['required_role']}')."
            )

        new_status = "APPROVED" if decision == "approve" else "REJECTED"
        conn.execute(
            "UPDATE requests SET status = ?, updated_at = ? WHERE request_id = ?",
            (new_status, _now(), request_id),
        )
        _audit(conn, request_id, approver_id, emp["role"], new_status, f"Keputusan manusia oleh {emp['name']}")
        return dict(conn.execute("SELECT * FROM requests WHERE request_id = ?", (request_id,)).fetchone())


def _run_mock_tool(conn, req, simulate_failure: str) -> tuple[str, bool]:
    """Eksekusi tool mock dengan ledger idempoten.

    - fail_before_commit: gagal sebelum aksi terjadi (ledger kosong).
    - timeout_after_commit: aksi SUDAH masuk ledger, lalu caller menerima TimeoutError!
    Retry berikutnya dengan idempotency_key sama wajib membaca ledger tanpa aksi dobel.
    """
    key = req["idempotency_key"]
    existing = conn.execute("SELECT external_ref FROM tool_ledger WHERE idempotency_key = ?", (key,)).fetchone()
    if existing:
        return existing["external_ref"], True

    if simulate_failure == "fail_before_commit":
        raise RuntimeError("Mock tool gagal sebelum commit (aman di-retry).")

    tool_name = TOOL_MAP[req["category"]]
    ext_ref = f"{tool_name.upper()}-{uuid.uuid4().hex[:6].upper()}"
    payload = {
        "request_id": req["request_id"],
        "category": req["category"],
        "invoice_no": req["invoice_no"],
        "amount_idr": req["amount_idr"],
        "env_level": req["env_level"],
    }
    conn.execute(
        "INSERT INTO tool_ledger (idempotency_key, tool_name, payload_json, external_ref, executed_at) VALUES (?, ?, ?, ?, ?)",
        (key, tool_name, json.dumps(payload), ext_ref, _now()),
    )
    if simulate_failure == "timeout_after_commit":
        # Komit ledger sengaja dipertahankan untuk mensimulasikan timeout sesudah aksi terjadi di sistem luar!
        conn.commit()
        raise TimeoutError(f"Timeout setelah tool '{tool_name}' memproses aksi.")
    return ext_ref, False


def execute_request(
    db_path: Path,
    request_id: str,
    actor_id: str = "system",
    simulate_failure: str = "none",
) -> dict:
    """Jalankan aksi tool mock hanya bila APPROVED/FAILED_RETRYABLE; idempoten bila COMPLETED."""
    if simulate_failure not in ("none", "fail_before_commit", "timeout_after_commit"):
        raise ValueError(f"simulate_failure tidak valid: {simulate_failure}")

    with connect(db_path) as conn:
        req = conn.execute("SELECT * FROM requests WHERE request_id = ?", (request_id,)).fetchone()
        if not req:
            raise RequestNotFoundError(f"Request tidak ditemukan: {request_id}")
        if req["status"] == "COMPLETED":
            _audit(conn, request_id, actor_id, "executor", "DUPLICATE_EXECUTE_SKIPPED", f"ref={req['external_ref']}")
            return {"request": dict(req), "deduplicated": True, "error": None}
        if req["status"] not in ("APPROVED", "FAILED_RETRYABLE"):
            raise InvalidTransitionError(
                f"Aksi ditolak: status '{req['status']}' belum mendapat approval manusia."
            )

        attempts = int(req["attempts"]) + 1
        try:
            ext_ref, deduplicated = _run_mock_tool(conn, req, simulate_failure)
        except (RuntimeError, TimeoutError) as exc:
            conn.execute(
                "UPDATE requests SET status = 'FAILED_RETRYABLE', attempts = ?, last_error = ?, updated_at = ? WHERE request_id = ?",
                (attempts, str(exc), _now(), request_id),
            )
            _audit(conn, request_id, actor_id, "executor", "TOOL_FAILED", f"attempt={attempts} error={exc}")
            updated = conn.execute("SELECT * FROM requests WHERE request_id = ?", (request_id,)).fetchone()
            log.warning("Tool gagal pada %s: %s", request_id, exc)
            return {"request": dict(updated), "deduplicated": False, "error": str(exc)}

        conn.execute(
            "UPDATE requests SET status = 'COMPLETED', external_ref = ?, attempts = ?, last_error = NULL, updated_at = ? WHERE request_id = ?",
            (ext_ref, attempts, _now(), request_id),
        )
        action = "EXECUTED_DEDUPLICATED_FROM_LEDGER" if deduplicated else "EXECUTED"
        _audit(conn, request_id, actor_id, "executor", action, f"tool={TOOL_MAP[req['category']]} ref={ext_ref} attempt={attempts}")
        updated = conn.execute("SELECT * FROM requests WHERE request_id = ?", (request_id,)).fetchone()
        return {"request": dict(updated), "deduplicated": deduplicated, "error": None}


def seed_requests(db_path: Path, data_dir: Path) -> dict[str, int]:
    init_db(db_path, data_dir)
    policy = load_policy(data_dir)
    reqs = json.loads((Path(data_dir) / "requests.json").read_text(encoding="utf-8"))
    created = 0
    deduped = 0
    for r in reqs:
        res = submit_request(db_path, policy, r["idempotency_key"], r["requester_id"], r["channel"], r["text"])
        if res["deduplicated"]:
            deduped += 1
        else:
            created += 1
    return {"created": created, "deduplicated": deduped}


def list_state(db_path: Path) -> dict:
    with connect(db_path) as conn:
        requests = [dict(r) for r in conn.execute("SELECT * FROM requests ORDER BY created_at, idempotency_key")]
        employees = [dict(r) for r in conn.execute("SELECT * FROM employees ORDER BY emp_id")]
        ledger = [dict(r) for r in conn.execute("SELECT * FROM tool_ledger ORDER BY executed_at DESC")]
        audit = [dict(r) for r in conn.execute("SELECT * FROM audit_trail ORDER BY id DESC LIMIT 100")]
    return {"requests": requests, "employees": employees, "ledger": ledger, "audit": audit}
