"""Discovery, profiling, klasifikasi PII ber-confidence tanpa menyimpan nilai mentah, dan evaluasi policy."""
import csv
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from shared.db import connect
from shared.logsafe import get_logger

log = get_logger("option-d.scanner")

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    domain TEXT NOT NULL,
    file_path TEXT NOT NULL,
    access_scope TEXT NOT NULL,
    owner TEXT,
    description TEXT,
    registered_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS findings (
    finding_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES sources(source_id) ON DELETE CASCADE,
    column_name TEXT NOT NULL,
    pii_type TEXT NOT NULL,
    sensitivity TEXT NOT NULL CHECK (sensitivity IN ('public', 'internal', 'confidential', 'restricted')),
    confidence REAL NOT NULL CHECK (confidence >= 0.0 AND confidence <= 1.0),
    match_count INTEGER NOT NULL,
    row_count INTEGER NOT NULL,
    null_rate REAL NOT NULL,
    distinct_count INTEGER NOT NULL,
    masked_pattern TEXT NOT NULL,
    reason TEXT NOT NULL,
    review_status TEXT NOT NULL DEFAULT 'OPEN' CHECK (review_status IN ('OPEN', 'CONFIRMED', 'FALSE_POSITIVE', 'REMEDIATION_ASSIGNED')),
    assigned_action TEXT,
    updated_at TEXT NOT NULL,
    UNIQUE(source_id, column_name, pii_type)
);
CREATE TABLE IF NOT EXISTS policy_violations (
    violation_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES sources(source_id) ON DELETE CASCADE,
    finding_id TEXT REFERENCES findings(finding_id) ON DELETE CASCADE,
    policy_code TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
    summary TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_trail (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    finding_id TEXT,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    old_status TEXT,
    new_status TEXT,
    note TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE_RE = re.compile(r"(?<![\w-])(?:\+?62[ -]?8|08)(?:[ -]?\d){7,11}(?!\d)")
_SIXTEEN_DIGIT_RE = re.compile(r"(?<!\d)(\d{16})(?!\d)")
_DATE_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_VALID_NIK_PROVINCES = {
    "11", "12", "13", "14", "15", "16", "17", "18", "19", "21",
    "31", "32", "33", "34", "35", "36", "51", "52", "53",
    "61", "62", "63", "64", "65", "71", "72", "73", "74", "75", "76",
    "81", "82", "91", "92", "93", "94", "95", "96",
}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_plausible_nik(digits: str) -> bool:
    """Validasi struktur dasar NIK 16 digit (provinsi, DDMMYY termasuk +40 perempuan, urut != 0000)."""
    if len(digits) != 16 or not digits.isdigit():
        return False
    if digits[:2] not in _VALID_NIK_PROVINCES:
        return False
    dd = int(digits[6:8])
    mm = int(digits[8:10])
    seq = digits[12:16]
    valid_dd = (1 <= dd <= 31) or (41 <= dd <= 71)
    return valid_dd and (1 <= mm <= 12) and (seq != "0000")


def _mask_shape(pii_type: str) -> str:
    """Kembalikan pola abstrak TANPA menyalin karakter nilai sensitif asli."""
    return {
        "email": "<local>***@***.<tld>",
        "phone": "08**-****-****",
        "nik": "<PP>****-DDMMYY-****",
        "order_id_16d": "<16-digit-non-nik>",
        "full_name": "<Nama Orang>",
        "birth_date": "YYYY-MM-DD",
        "home_city": "<Kota Domisili>",
        "quasi_identifier_combo": "birth_date + home_city",
    }.get(pii_type, "<redacted>")


def _is_freetext_column(col_name: str, values: list[str]) -> bool:
    low = col_name.lower()
    if any(k in low for k in ("note", "memo", "blob", "payload", "desc", "comment", "text", "msg")):
        return True
    return any((" " in v or "=" in v) and len(v) >= 24 for v in values)


def classify_column(domain: str, col_name: str, values: list[str]) -> list[dict]:
    """Klasifikasi PII satu kolom: confidence = nama kolom + pola nilai + konteks.

    Tidak pernah mengembalikan nilai mentah.
    """
    low = col_name.lower()
    non_null = [v.strip() for v in values if v is not None and v.strip() != ""]
    row_count = len(values)
    null_rate = round((row_count - len(non_null)) / row_count, 2) if row_count else 0.0
    distinct_count = len(set(non_null))
    if not non_null:
        return []

    freetext = _is_freetext_column(col_name, non_null)
    claims: list[dict] = []

    def _add(pii_type: str, sensitivity: str, count: int, name_w: float, ctx_w: float, reason_parts: list[str]):
        ratio = count / len(non_null)
        # Untuk free-text (mis. email bocor di log), 1+ kemunculan tetap sinyal kuat.
        val_w = (0.45 + 0.10 * ratio) if freetext else (0.55 * ratio)
        conf = round(max(0.0, min(1.0, name_w + val_w + ctx_w)), 2)
        if count > 0 and conf >= 0.40:
            claims.append(
                {
                    "column_name": col_name,
                    "pii_type": pii_type,
                    "sensitivity": sensitivity,
                    "confidence": conf,
                    "match_count": count,
                    "row_count": row_count,
                    "null_rate": null_rate,
                    "distinct_count": distinct_count,
                    "masked_pattern": _mask_shape(pii_type),
                    "freetext_leak": freetext and pii_type in ("email", "phone", "nik"),
                    "reason": "; ".join(reason_parts),
                }
            )

    # 1. Email (terdeteksi dari isi walaupun nama kolom tidak informatif seperti col_x!)
    email_hits = sum(1 for v in non_null if _EMAIL_RE.search(v))
    if email_hits:
        nw = 0.25 if any(k in low for k in ("email", "mail")) else 0.0
        cw = 0.15 if domain in ("crm", "hr") else 0.05
        parts = [f"pola email cocok {email_hits}/{len(non_null)} baris"]
        parts.append("nama kolom mendukung" if nw else "nama kolom tidak informatif (terdeteksi dari isi)")
        if freetext:
            parts.append("ditemukan di kolom free-text")
        _add("email", "confidential", email_hits, nw, cw, parts)

    # 2. Phone Indonesia
    phone_hits = sum(1 for v in non_null if _PHONE_RE.search(v))
    if phone_hits:
        nw = 0.25 if any(k in low for k in ("phone", "telp", "hp", "contact", "mobile")) else 0.0
        cw = 0.15 if domain in ("crm", "hr") else 0.05
        parts = [f"pola telepon ID cocok {phone_hits}/{len(non_null)} baris"]
        if freetext:
            parts.append("ditemukan di kolom free-text")
        _add("phone", "confidential", phone_hits, nw, cw, parts)

    # 3. 16 digit: pisahkan secara tegas NIK vs nomor order/referensi!
    nik_hits = 0
    non_nik_16_hits = 0
    for v in non_null:
        for d in _SIXTEEN_DIGIT_RE.findall(v):
            if is_plausible_nik(d):
                nik_hits += 1
            else:
                non_nik_16_hits += 1

    is_order_col = any(k in low for k in ("order", "invoice", "trx", "ref", "sku", "ticket"))
    is_nik_col = any(k in low for k in ("nik", "ktp", "national_id", "identity"))
    if nik_hits:
        nw = 0.25 if is_nik_col else (-0.35 if is_order_col else 0.0)
        cw = 0.20 if domain == "hr" else (-0.30 if domain == "orders" else 0.0)
        parts = [f"{nik_hits} nilai cocok struktur NIK (kode provinsi + DDMMYY valid)"]
        if is_order_col:
            parts.append("penalti konteks kolom order")
        _add("nik", "restricted", nik_hits, nw, cw, parts)
    if non_nik_16_hits:
        parts = [f"{non_nik_16_hits} nilai 16 digit GAGAL validasi struktur NIK (dianggap bukan NIK)"]
        if is_order_col or domain == "orders":
            parts.append("konteks kolom/domain order")
        claims.append(
            {
                "column_name": col_name,
                "pii_type": "order_id_16d",
                "sensitivity": "internal",
                "confidence": 0.85 if (is_order_col or domain == "orders") else 0.60,
                "match_count": non_nik_16_hits,
                "row_count": row_count,
                "null_rate": null_rate,
                "distinct_count": distinct_count,
                "masked_pattern": _mask_shape("order_id_16d"),
                "freetext_leak": False,
                "reason": "; ".join(parts),
            }
        )

    # 4. Nama orang (berbasis nama kolom + pola kata huruf, tanpa menyimpan nama asli)
    if any(k in low for k in ("full_name", "employee_name", "customer_name", "nama")):
        alpha_hits = sum(1 for v in non_null if re.match(r"^[A-Za-z .'-]{3,}$", v))
        if alpha_hits:
            _add("full_name", "confidential", alpha_hits, 0.25, 0.15 if domain in ("crm", "hr") else 0.05, ["nama kolom nama orang + pola teks alfabet"])

    # 5. Quasi-identifier: tanggal lahir & kota domisili
    if any(k in low for k in ("birth", "dob", "tgl_lahir")):
        date_hits = sum(1 for v in non_null if _DATE_ISO_RE.match(v))
        if date_hits:
            _add("birth_date", "internal", date_hits, 0.25, 0.10, ["kolom tanggal lahir (quasi-identifier)"])
    if any(k in low for k in ("city", "kota", "domisili")):
        _add("home_city", "internal", len(non_null), 0.25, 0.10, ["kolom kota domisili (quasi-identifier)"])

    return claims


def init_db(db_path: Path) -> None:
    with connect(db_path) as conn:
        conn.executescript(SCHEMA)


def register_source(db_path: Path, source: dict) -> None:
    init_db(db_path)
    with connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO sources (source_id, name, domain, file_path, access_scope, owner, description, registered_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source_id) DO UPDATE SET
              name=excluded.name, domain=excluded.domain, file_path=excluded.file_path,
              access_scope=excluded.access_scope, owner=excluded.owner, description=excluded.description
            """,
            (
                source["source_id"],
                source["name"],
                source["domain"],
                source["file_path"],
                source["access_scope"],
                source.get("owner"),
                source.get("description"),
                _now(),
            ),
        )


def load_registry(data_dir: Path, db_path: Path) -> int:
    data_dir = Path(data_dir)
    items = json.loads((data_dir / "registry.json").read_text(encoding="utf-8"))
    for item in items:
        src = dict(item)
        src["file_path"] = str((data_dir / item["file"]).resolve())
        register_source(db_path, src)
    return len(items)


def scan_all_sources(db_path: Path) -> dict[str, int]:
    """Scan semua sumber terdaftar, simpan temuan TANPA nilai mentah, evaluasi policy."""
    init_db(db_path)
    now = _now()
    stats = {"sources_scanned": 0, "findings": 0, "violations": 0}

    with connect(db_path) as conn:
        sources = conn.execute("SELECT * FROM sources ORDER BY source_id").fetchall()
        conn.execute("DELETE FROM policy_violations")

        for src in sources:
            path = Path(src["file_path"])
            if not path.exists():
                log.warning("File sumber tidak ditemukan untuk %s", src["source_id"])
                continue
            with path.open("r", newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                rows = list(reader)
                fieldnames = reader.fieldnames or []

            stats["sources_scanned"] += 1
            col_claims: list[dict] = []
            for col in fieldnames:
                vals = [r.get(col, "") for r in rows]
                col_claims.extend(classify_column(src["domain"], col, vals))

            # Deteksi kombinasi quasi-identifier (birth_date + home_city)
            types_present = {c["pii_type"] for c in col_claims}
            if {"birth_date", "home_city"}.issubset(types_present):
                col_claims.append(
                    {
                        "column_name": "birth_date+home_city",
                        "pii_type": "quasi_identifier_combo",
                        "sensitivity": "confidential",
                        "confidence": 0.70,
                        "match_count": len(rows),
                        "row_count": len(rows),
                        "null_rate": 0.0,
                        "distinct_count": len(rows),
                        "masked_pattern": _mask_shape("quasi_identifier_combo"),
                        "freetext_leak": False,
                        "reason": "Kombinasi tanggal lahir + kota dapat mengidentifikasi individu bila digabung.",
                    }
                )

            saved_findings = []
            for c in col_claims:
                existing = conn.execute(
                    "SELECT finding_id, review_status, assigned_action FROM findings WHERE source_id = ? AND column_name = ? AND pii_type = ?",
                    (src["source_id"], c["column_name"], c["pii_type"]),
                ).fetchone()
                if existing:
                    fid = existing["finding_id"]
                    conn.execute(
                        """
                        UPDATE findings SET sensitivity=?, confidence=?, match_count=?, row_count=?,
                          null_rate=?, distinct_count=?, masked_pattern=?, reason=?, updated_at=?
                        WHERE finding_id=?
                        """,
                        (
                            c["sensitivity"], c["confidence"], c["match_count"], c["row_count"],
                            c["null_rate"], c["distinct_count"], c["masked_pattern"], c["reason"], now, fid,
                        ),
                    )
                    review_status = existing["review_status"]
                else:
                    fid = f"FND-{uuid.uuid4().hex[:8].upper()}"
                    conn.execute(
                        """
                        INSERT INTO findings (
                            finding_id, source_id, column_name, pii_type, sensitivity, confidence,
                            match_count, row_count, null_rate, distinct_count, masked_pattern,
                            reason, review_status, assigned_action, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', NULL, ?)
                        """,
                        (
                            fid, src["source_id"], c["column_name"], c["pii_type"], c["sensitivity"],
                            c["confidence"], c["match_count"], c["row_count"], c["null_rate"],
                            c["distinct_count"], c["masked_pattern"], c["reason"], now,
                        ),
                    )
                    review_status = "OPEN"
                stats["findings"] += 1
                saved_findings.append((fid, c, review_status))

            # Evaluasi policy dasar (abaikan temuan yang sudah ditandai FALSE_POSITIVE)
            def _add_violation(fid: str | None, code: str, severity: str, summary: str):
                vid = f"VIO-{uuid.uuid4().hex[:8].upper()}"
                conn.execute(
                    "INSERT INTO policy_violations (violation_id, source_id, finding_id, policy_code, severity, summary, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (vid, src["source_id"], fid, code, severity, summary, now),
                )
                stats["violations"] += 1

            has_sensitive = False
            for fid, c, rstatus in saved_findings:
                if rstatus == "FALSE_POSITIVE":
                    continue
                if c["sensitivity"] in ("confidential", "restricted"):
                    has_sensitive = True
                if c["sensitivity"] == "restricted" and src["access_scope"] == "all_staff":
                    _add_violation(fid, "POL-ACCESS-RESTRICTED", "CRITICAL", f"Klaim restricted ({c['pii_type']}) di kolom {c['column_name']} dapat diakses all_staff.")
                if c["sensitivity"] == "confidential" and src["access_scope"] == "all_staff":
                    _add_violation(fid, "POL-PII-OPEN-LOGS", "HIGH", f"Klaim PII ({c['pii_type']}) di kolom {c['column_name']} berada di sumber all_staff.")
                if c.get("freetext_leak"):
                    _add_violation(fid, "POL-FREETEXT-LEAK", "HIGH", f"Kemungkinan kebocoran {c['pii_type']} di kolom free-text {c['column_name']}.")

            if has_sensitive and (not src["owner"] or not src["description"]):
                missing = []
                if not src["owner"]:
                    missing.append("owner")
                if not src["description"]:
                    missing.append("description")
                _add_violation(None, "POL-MISSING-METADATA", "MEDIUM", f"Metadata belum lengkap ({', '.join(missing)}) pada sumber dengan klaim data sensitif.")

    log.info("Scan selesai: %s", stats)
    return stats


def review_finding(
    db_path: Path,
    finding_id: str,
    decision: str,
    actor: str,
    action: str | None = None,
    note: str = "",
) -> dict:
    """Catat keputusan review manusia (CONFIRMED / FALSE_POSITIVE / REMEDIATION_ASSIGNED)."""
    valid = ("CONFIRMED", "FALSE_POSITIVE", "REMEDIATION_ASSIGNED")
    if decision not in valid:
        raise ValueError(f"Keputusan tidak valid: {decision} (pilih {valid})")
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM findings WHERE finding_id = ?", (finding_id,)).fetchone()
        if not row:
            raise LookupError(f"Finding tidak ditemukan: {finding_id}")
        old = row["review_status"]
        conn.execute(
            "UPDATE findings SET review_status = ?, assigned_action = ?, updated_at = ? WHERE finding_id = ?",
            (decision, (action or "").strip() or row["assigned_action"], _now(), finding_id),
        )
        conn.execute(
            "INSERT INTO audit_trail (finding_id, actor, action, old_status, new_status, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (finding_id, actor or "reviewer", "REVIEW_UPDATED", old, decision, note or (action or ""), _now()),
        )
        updated = dict(conn.execute("SELECT * FROM findings WHERE finding_id = ?", (finding_id,)).fetchone())
    log.info("Finding %s diperbarui oleh %s: %s -> %s", finding_id, actor, old, decision)
    return updated


def get_overview(db_path: Path) -> dict:
    with connect(db_path) as conn:
        sources = [dict(r) for r in conn.execute("SELECT * FROM sources ORDER BY source_id")]
        findings = [dict(r) for r in conn.execute("SELECT * FROM findings ORDER BY confidence DESC, source_id, column_name")]
        violations = [dict(r) for r in conn.execute("SELECT * FROM policy_violations ORDER BY severity, source_id")]
        audit = [dict(r) for r in conn.execute("SELECT * FROM audit_trail ORDER BY id DESC LIMIT 100")]
    return {
        "disclaimer": "Klasifikasi adalah klaim dengan tingkat keyakinan, bukan pernyataan bahwa sumber 'compliant'. Nilai mentah sensitif tidak disimpan.",
        "sources": sources,
        "findings": findings,
        "violations": violations,
        "audit": audit,
    }
