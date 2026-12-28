"""Skema SQLite dan ingestion dengan validasi serta karantina beralasan."""
import csv
import re
from datetime import datetime, timezone
from pathlib import Path

from shared.db import connect
from shared.logsafe import get_logger

log = get_logger("option-a.ingest")

_ID_RE = re.compile(r"^(CUST|DEV|EVT|TX)-(\d+)$")
_TS_FORMATS = (
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%d/%m/%Y %H:%M",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    customer_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    segment TEXT NOT NULL,
    legacy_blocked INTEGER NOT NULL CHECK (legacy_blocked IN (0, 1))
);
CREATE TABLE IF NOT EXISTS devices (
    device_id TEXT PRIMARY KEY,
    device_type TEXT NOT NULL,
    note TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS logins (
    event_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES customers(customer_id),
    device_id TEXT NOT NULL REFERENCES devices(device_id),
    ts TEXT NOT NULL,
    ip_country TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ok', 'fail'))
);
CREATE TABLE IF NOT EXISTS transactions (
    tx_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES customers(customer_id),
    device_id TEXT NOT NULL REFERENCES devices(device_id),
    ts TEXT NOT NULL,
    amount_idr INTEGER NOT NULL CHECK (amount_idr > 0),
    channel TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ok', 'declined'))
);
CREATE TABLE IF NOT EXISTS reviewed_outcomes (
    customer_id TEXT NOT NULL REFERENCES customers(customer_id),
    reviewed_at TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN ('confirmed_fraud', 'confirmed_legitimate', 'inconclusive')),
    note TEXT NOT NULL,
    PRIMARY KEY (customer_id, reviewed_at)
);
CREATE TABLE IF NOT EXISTS quarantine (
    source_file TEXT NOT NULL,
    row_num INTEGER NOT NULL,
    record_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    detail TEXT NOT NULL,
    PRIMARY KEY (source_file, row_num)
);
"""


def normalize_id(raw: str | None, expected_prefix: str) -> str | None:
    if raw is None:
        return None
    cleaned = raw.strip().upper().replace("_", "-")
    match = _ID_RE.match(cleaned)
    if not match or match.group(1) != expected_prefix:
        return None
    return cleaned


def parse_ts(raw: str | None) -> str | None:
    if not raw:
        return None
    text = raw.strip()
    for fmt in _TS_FORMATS:
        try:
            dt = datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
            return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            continue
    return None


def init_db(db_path: Path) -> None:
    with connect(db_path) as conn:
        conn.executescript(SCHEMA)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _record_quarantine(conn, source_file: str, row_num: int, record_id: str, reason: str, detail: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO quarantine (source_file, row_num, record_id, reason, detail) VALUES (?, ?, ?, ?, ?)",
        (source_file, row_num, record_id or "(kosong)", reason, detail),
    )


def ingest_dir(data_dir: Path, db_path: Path) -> dict[str, dict[str, int]]:
    """Ingest seluruh CSV ke SQLite secara idempoten (tidak double counting)."""
    data_dir = Path(data_dir)
    init_db(db_path)
    stats: dict[str, dict[str, int]] = {}

    with connect(db_path) as conn:
        conn.execute("DELETE FROM quarantine")

        # 1. customers
        s = {"inserted": 0, "duplicate": 0, "quarantined": 0}
        seen: set[str] = set()
        for row_num, row in enumerate(_read_csv(data_dir / "customers.csv"), start=2):
            cid = normalize_id(row.get("customer_id"), "CUST")
            if not cid:
                _record_quarantine(conn, "customers.csv", row_num, row.get("customer_id", ""), "invalid_identifier", "customer_id kosong atau format tidak valid")
                s["quarantined"] += 1
                continue
            ts = parse_ts(row.get("created_at"))
            if not ts:
                _record_quarantine(conn, "customers.csv", row_num, cid, "invalid_timestamp", "created_at tidak dapat diparse")
                s["quarantined"] += 1
                continue
            try:
                blocked = int(row.get("legacy_blocked", "0"))
                if blocked not in (0, 1):
                    raise ValueError
            except ValueError:
                _record_quarantine(conn, "customers.csv", row_num, cid, "invalid_flag", "legacy_blocked harus 0 atau 1")
                s["quarantined"] += 1
                continue
            if cid in seen:
                _record_quarantine(conn, "customers.csv", row_num, cid, "duplicate_in_file", "customer_id duplikat di file CSV")
                s["duplicate"] += 1
                continue
            seen.add(cid)
            cur = conn.execute(
                "INSERT OR IGNORE INTO customers (customer_id, created_at, segment, legacy_blocked) VALUES (?, ?, ?, ?)",
                (cid, ts, (row.get("segment") or "unknown").strip(), blocked),
            )
            if cur.rowcount:
                s["inserted"] += 1
            else:
                s["duplicate"] += 1
        stats["customers"] = s

        # 2. devices
        s = {"inserted": 0, "duplicate": 0, "quarantined": 0}
        seen = set()
        for row_num, row in enumerate(_read_csv(data_dir / "devices.csv"), start=2):
            did = normalize_id(row.get("device_id"), "DEV")
            if not did:
                _record_quarantine(conn, "devices.csv", row_num, row.get("device_id", ""), "invalid_identifier", "device_id kosong atau format tidak valid")
                s["quarantined"] += 1
                continue
            if did in seen:
                _record_quarantine(conn, "devices.csv", row_num, did, "duplicate_in_file", "device_id duplikat di file CSV")
                s["duplicate"] += 1
                continue
            seen.add(did)
            cur = conn.execute(
                "INSERT OR IGNORE INTO devices (device_id, device_type, note) VALUES (?, ?, ?)",
                (did, (row.get("device_type") or "unknown").strip(), (row.get("note") or "").strip()),
            )
            if cur.rowcount:
                s["inserted"] += 1
            else:
                s["duplicate"] += 1
        stats["devices"] = s

        valid_cust = {r[0] for r in conn.execute("SELECT customer_id FROM customers")}
        valid_dev = {r[0] for r in conn.execute("SELECT device_id FROM devices")}

        # 3. logins
        s = {"inserted": 0, "duplicate": 0, "quarantined": 0}
        seen = set()
        for row_num, row in enumerate(_read_csv(data_dir / "logins.csv"), start=2):
            eid = normalize_id(row.get("event_id"), "EVT")
            cid = normalize_id(row.get("customer_id"), "CUST")
            did = normalize_id(row.get("device_id"), "DEV")
            if not eid or not cid or not did:
                _record_quarantine(conn, "logins.csv", row_num, row.get("event_id", ""), "invalid_identifier", "event_id/customer_id/device_id hilang atau tidak valid")
                s["quarantined"] += 1
                continue
            ts = parse_ts(row.get("ts"))
            if not ts:
                _record_quarantine(conn, "logins.csv", row_num, eid, "invalid_timestamp", "ts tidak dapat diparse")
                s["quarantined"] += 1
                continue
            if cid not in valid_cust:
                _record_quarantine(conn, "logins.csv", row_num, eid, "unknown_customer", "customer_id tidak terdaftar")
                s["quarantined"] += 1
                continue
            if did not in valid_dev:
                _record_quarantine(conn, "logins.csv", row_num, eid, "unknown_device", "device_id tidak terdaftar")
                s["quarantined"] += 1
                continue
            status = (row.get("status") or "").strip().lower()
            if status not in ("ok", "fail"):
                _record_quarantine(conn, "logins.csv", row_num, eid, "invalid_status", "status login harus ok/fail")
                s["quarantined"] += 1
                continue
            if eid in seen:
                _record_quarantine(conn, "logins.csv", row_num, eid, "duplicate_in_file", "event_id duplikat di file CSV")
                s["duplicate"] += 1
                continue
            seen.add(eid)
            cur = conn.execute(
                "INSERT OR IGNORE INTO logins (event_id, customer_id, device_id, ts, ip_country, status) VALUES (?, ?, ?, ?, ?, ?)",
                (eid, cid, did, ts, (row.get("ip_country") or "XX").strip().upper(), status),
            )
            if cur.rowcount:
                s["inserted"] += 1
            else:
                s["duplicate"] += 1
        stats["logins"] = s

        # 4. transactions
        s = {"inserted": 0, "duplicate": 0, "quarantined": 0}
        seen = set()
        for row_num, row in enumerate(_read_csv(data_dir / "transactions.csv"), start=2):
            tid = normalize_id(row.get("tx_id"), "TX")
            cid = normalize_id(row.get("customer_id"), "CUST")
            did = normalize_id(row.get("device_id"), "DEV")
            if not tid or not cid or not did:
                _record_quarantine(conn, "transactions.csv", row_num, row.get("tx_id", ""), "invalid_identifier", "tx_id/customer_id/device_id hilang atau tidak valid")
                s["quarantined"] += 1
                continue
            ts = parse_ts(row.get("ts"))
            if not ts:
                _record_quarantine(conn, "transactions.csv", row_num, tid, "invalid_timestamp", "ts tidak dapat diparse")
                s["quarantined"] += 1
                continue
            try:
                amount = int(row.get("amount_idr", ""))
                if amount <= 0:
                    raise ValueError
            except ValueError:
                _record_quarantine(conn, "transactions.csv", row_num, tid, "invalid_amount", "amount_idr harus bilangan bulat > 0")
                s["quarantined"] += 1
                continue
            if cid not in valid_cust:
                _record_quarantine(conn, "transactions.csv", row_num, tid, "unknown_customer", "customer_id tidak terdaftar")
                s["quarantined"] += 1
                continue
            if did not in valid_dev:
                _record_quarantine(conn, "transactions.csv", row_num, tid, "unknown_device", "device_id tidak terdaftar")
                s["quarantined"] += 1
                continue
            status = (row.get("status") or "").strip().lower()
            if status not in ("ok", "declined"):
                _record_quarantine(conn, "transactions.csv", row_num, tid, "invalid_status", "status transaksi harus ok/declined")
                s["quarantined"] += 1
                continue
            if tid in seen:
                _record_quarantine(conn, "transactions.csv", row_num, tid, "duplicate_in_file", "tx_id duplikat di file CSV")
                s["duplicate"] += 1
                continue
            seen.add(tid)
            cur = conn.execute(
                "INSERT OR IGNORE INTO transactions (tx_id, customer_id, device_id, ts, amount_idr, channel, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (tid, cid, did, ts, amount, (row.get("channel") or "other").strip().lower(), status),
            )
            if cur.rowcount:
                s["inserted"] += 1
            else:
                s["duplicate"] += 1
        stats["transactions"] = s

        # 5. reviewed_outcomes (opsional bila file ada)
        outcomes_path = data_dir / "reviewed_outcomes.csv"
        if outcomes_path.exists():
            s = {"inserted": 0, "duplicate": 0, "quarantined": 0}
            for row_num, row in enumerate(_read_csv(outcomes_path), start=2):
                cid = normalize_id(row.get("customer_id"), "CUST")
                rdate = parse_ts(row.get("reviewed_at"))
                outcome = (row.get("outcome") or "").strip().lower()
                if not cid or cid not in valid_cust or not rdate or outcome not in ("confirmed_fraud", "confirmed_legitimate", "inconclusive"):
                    _record_quarantine(conn, "reviewed_outcomes.csv", row_num, row.get("customer_id", ""), "invalid_outcome", "format hasil review tidak valid")
                    s["quarantined"] += 1
                    continue
                cur = conn.execute(
                    "INSERT OR IGNORE INTO reviewed_outcomes (customer_id, reviewed_at, outcome, note) VALUES (?, ?, ?, ?)",
                    (cid, rdate, outcome, (row.get("note") or "").strip()),
                )
                if cur.rowcount:
                    s["inserted"] += 1
                else:
                    s["duplicate"] += 1
            stats["reviewed_outcomes"] = s

    log.info("Ingestion selesai: %s", stats)
    return stats
