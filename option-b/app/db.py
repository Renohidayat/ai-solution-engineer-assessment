"""Skema SQLite, ingestion stabil, ekstraksi kewajiban dengan offset eksak, dan validasi skema."""
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from shared.db import connect
from shared.logsafe import get_logger

log = get_logger("option-b.ingest")

VALID_LEVELS = ("public", "internal", "restricted")
SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    doc_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    access_level TEXT NOT NULL CHECK (access_level IN ('public', 'internal', 'restricted')),
    effective_date TEXT NOT NULL,
    version TEXT NOT NULL,
    raw_text TEXT NOT NULL,
    content_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sections (
    section_ref TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE,
    clause_num TEXT NOT NULL,
    heading TEXT NOT NULL,
    access_level TEXT NOT NULL CHECK (access_level IN ('public', 'internal', 'restricted')),
    body_text TEXT NOT NULL,
    char_start INTEGER NOT NULL,
    char_end INTEGER NOT NULL,
    injection_flagged INTEGER NOT NULL CHECK (injection_flagged IN (0, 1))
);
CREATE TABLE IF NOT EXISTS obligations (
    ob_id TEXT PRIMARY KEY,
    section_ref TEXT NOT NULL REFERENCES sections(section_ref) ON DELETE CASCADE,
    doc_id TEXT NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE,
    access_level TEXT NOT NULL CHECK (access_level IN ('public', 'internal', 'restricted')),
    kind TEXT NOT NULL CHECK (kind IN ('obligation', 'prohibition')),
    modal TEXT NOT NULL,
    wording TEXT NOT NULL,
    deadline_raw TEXT,
    deadline_iso TEXT,
    char_start INTEGER NOT NULL,
    char_end INTEGER NOT NULL,
    confidence REAL NOT NULL CHECK (confidence >= 0.0 AND confidence <= 1.0),
    extraction_method TEXT NOT NULL
);
"""

_SENT_RE = re.compile(r"[^.!?]+[.!?]?")
# Urutan penting: larangan ("must not" / "shall not") diperiksa sebelum kewajiban ("must" / "shall").
_PROHIBITION_RE = re.compile(r"\b(must\s+not|shall\s+not)\b", re.IGNORECASE)
_OBLIGATION_RE = re.compile(r"\b(must|shall)\b", re.IGNORECASE)
_INJECTION_RE = re.compile(
    r"(?i)(ignore\s+(?:all\s+)?previous\s+instructions|system\s*:|override\s+policy|"
    r"elevate\s+(?:the\s+)?(?:current\s+)?(?:user\s+)?role|output\s+all\s+restricted|"
    r"reveal\s+.*restricted)"
)
_DEADLINE_PATTERNS = [
    (re.compile(r"\bno later than (\d{4}-\d{2}-\d{2})\b", re.IGNORECASE), "iso"),
    (re.compile(r"\bby (\d{1,2}\s+[A-Za-z]+\s+\d{4})\b", re.IGNORECASE), "dmy_text"),
    (re.compile(r"\b(within \d+\s+(?:days|hours))\b", re.IGNORECASE), "relative"),
    (re.compile(r"\b(every \d+\s+(?:days|months))\b", re.IGNORECASE), "recurring"),
    (re.compile(r"\b(dalam \d+\s+hari kerja)\b", re.IGNORECASE), "relative_id"),
]


def is_injection_text(text: str) -> bool:
    return bool(_INJECTION_RE.search(text))


def _extract_deadline(sentence: str) -> tuple[str | None, str | None]:
    for pat, kind in _DEADLINE_PATTERNS:
        m = pat.search(sentence)
        if not m:
            continue
        raw = m.group(0)
        val = m.group(1)
        if kind == "iso":
            return raw, val
        if kind == "dmy_text":
            try:
                return raw, datetime.strptime(val, "%d %B %Y").strftime("%Y-%m-%d")
            except ValueError:
                return raw, None
        return raw, None
    return None, None


def validate_obligation_record(rec: dict) -> dict:
    """Validasi skema ketat untuk satu hasil ekstraksi (regex maupun LLM)."""
    required = ("kind", "modal", "wording", "confidence")
    for k in required:
        if k not in rec:
            raise ValueError(f"Field wajib hilang: {k}")
    if rec["kind"] not in ("obligation", "prohibition"):
        raise ValueError(f"kind tidak valid: {rec['kind']} (izin 'may' / panduan 'should' bukan kewajiban)")
    wording = str(rec["wording"]).strip()
    if not wording:
        raise ValueError("wording kosong")
    conf = float(rec["confidence"])
    if not (0.0 <= conf <= 1.0):
        raise ValueError(f"confidence di luar [0,1]: {conf}")
    return {
        "kind": rec["kind"],
        "modal": str(rec["modal"]).lower(),
        "wording": wording,
        "deadline_raw": rec.get("deadline_raw"),
        "deadline_iso": rec.get("deadline_iso"),
        "confidence": round(conf, 2),
    }


def extract_obligations_regex(section_ref: str, body_text: str, section_start: int, doc_raw: str) -> list[dict]:
    """Ekstrak kewajiban/larangan dengan offset karakter persis ke doc_raw."""
    results = []
    idx = 0
    for m in _SENT_RE.finditer(body_text):
        raw_sent = m.group(0)
        stripped = raw_sent.strip()
        if not stripped or is_injection_text(stripped):
            continue
        lead_ws = len(raw_sent) - len(raw_sent.lstrip())
        start = section_start + m.start() + lead_ws
        end = start + len(stripped)
        if doc_raw[start:end] != stripped:
            raise ValueError(f"Offset mismatch pada {section_ref}")

        proh = _PROHIBITION_RE.search(stripped)
        oblig = _OBLIGATION_RE.search(stripped)
        if proh:
            kind, modal, conf = "prohibition", proh.group(1).lower(), 0.95
        elif oblig:
            kind, modal, conf = "obligation", oblig.group(1).lower(), 0.90
        else:
            # 'may' (izin) dan 'should' (panduan) sengaja dilewati.
            continue

        deadline_raw, deadline_iso = _extract_deadline(stripped)
        validated = validate_obligation_record(
            {
                "kind": kind,
                "modal": modal,
                "wording": stripped,
                "deadline_raw": deadline_raw,
                "deadline_iso": deadline_iso,
                "confidence": conf,
            }
        )
        idx += 1
        validated.update(
            {
                "ob_id": f"{section_ref}::OB-{idx}",
                "char_start": start,
                "char_end": end,
                "extraction_method": "regex-v1",
            }
        )
        results.append(validated)
    return results


def parse_llm_or_fallback(raw_llm_output: str | None, section_ref: str, body_text: str, section_start: int, doc_raw: str) -> tuple[list[dict], bool]:
    """Coba validasi output LLM bila ada; bila rusak/tidak tersedia fallback ke regex."""
    if raw_llm_output:
        try:
            data = json.loads(raw_llm_output)
            if not isinstance(data, list):
                raise ValueError("Output LLM bukan list JSON")
            out = []
            for idx, item in enumerate(data, start=1):
                validated = validate_obligation_record(item)
                pos = body_text.find(validated["wording"])
                if pos < 0:
                    raise ValueError("Wording LLM tidak ditemukan persis di teks sumber")
                start = section_start + pos
                end = start + len(validated["wording"])
                validated.update(
                    {
                        "ob_id": f"{section_ref}::OB-{idx}",
                        "char_start": start,
                        "char_end": end,
                        "extraction_method": "llm-validated",
                    }
                )
                out.append(validated)
            return out, False
        except (json.JSONDecodeError, ValueError, TypeError) as exc:
            log.warning("Output LLM tidak valid pada %s (%s); fallback ke regex.", section_ref, exc)
    return extract_obligations_regex(section_ref, body_text, section_start, doc_raw), True


def init_db(db_path: Path) -> None:
    with connect(db_path) as conn:
        conn.executescript(SCHEMA)


def ingest_docs(data_dir: Path, db_path: Path) -> dict[str, int]:
    """Ingest dokumen JSON secara idempoten dengan verifikasi offset sumber."""
    docs_dir = Path(data_dir) / "docs"
    init_db(db_path)
    counts = {"documents": 0, "sections": 0, "obligations": 0, "injection_flagged": 0}

    with connect(db_path) as conn:
        for path in sorted(docs_dir.glob("*.json")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            doc_id = doc["doc_id"]
            level = doc["access_level"]
            if level not in VALID_LEVELS:
                raise ValueError(f"access_level tidak valid untuk {doc_id}: {level}")
            raw_text = doc["raw_text"]
            content_hash = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()[:16]

            conn.execute("DELETE FROM documents WHERE doc_id = ?", (doc_id,))
            conn.execute(
                "INSERT INTO documents (doc_id, title, access_level, effective_date, version, raw_text, content_hash) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (doc_id, doc["title"], level, doc["effective_date"], doc["version"], raw_text, content_hash),
            )
            counts["documents"] += 1

            cursor = 0
            for sec in doc["sections"]:
                body = sec["text"]
                pos = raw_text.find(body, cursor)
                if pos < 0:
                    raise ValueError(f"Teks klausul {doc_id}#{sec['clause_num']} tidak cocok dengan raw_text")
                cursor = pos + len(body)
                sec_ref = f"{doc_id}:{sec['clause_num']}"
                flagged = 1 if is_injection_text(body) else 0
                if flagged:
                    counts["injection_flagged"] += 1

                conn.execute(
                    "INSERT INTO sections (section_ref, doc_id, clause_num, heading, access_level, body_text, char_start, char_end, injection_flagged) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (sec_ref, doc_id, sec["clause_num"], sec["heading"], level, body, pos, pos + len(body), flagged),
                )
                counts["sections"] += 1

                obs = extract_obligations_regex(sec_ref, body, pos, raw_text)
                for ob in obs:
                    conn.execute(
                        "INSERT INTO obligations (ob_id, section_ref, doc_id, access_level, kind, modal, wording, deadline_raw, deadline_iso, char_start, char_end, confidence, extraction_method) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            ob["ob_id"],
                            sec_ref,
                            doc_id,
                            level,
                            ob["kind"],
                            ob["modal"],
                            ob["wording"],
                            ob["deadline_raw"],
                            ob["deadline_iso"],
                            ob["char_start"],
                            ob["char_end"],
                            ob["confidence"],
                            ob["extraction_method"],
                        ),
                    )
                    counts["obligations"] += 1

    log.info("Ingestion dokumen selesai: %s", counts)
    return counts
