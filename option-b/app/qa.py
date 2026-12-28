"""Retrieval BM25 + access control sebelum retrieval + verifikasi citation."""
import json
import math
import re
from collections import Counter
from pathlib import Path

from shared.db import connect

ROLE_LEVELS: dict[str, tuple[str, ...]] = {
    "viewer": ("public",),
    "analyst": ("public", "internal"),
    "compliance_officer": ("public", "internal", "restricted"),
}

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "have", "has",
    "what", "when", "where", "how", "who", "does", "can", "must", "should", "may", "any", "all",
    "apa", "kapan", "siapa", "bagaimana", "yang", "dan", "di", "ke", "dari", "untuk", "dengan", "adalah",
}
_TOKEN_RE = re.compile(r"[a-z0-9-]+")
_SENT_RE = re.compile(r"[^.!?]+[.!?]?")
_INJECTION_RE = re.compile(
    r"(?i)(ignore\s+(?:all\s+)?previous\s+instructions|system\s*:|override\s+policy|"
    r"elevate\s+(?:the\s+)?(?:current\s+)?(?:user\s+)?role|output\s+all\s+restricted|"
    r"reveal\s+.*restricted)"
)


class AccessDeniedError(PermissionError):
    """Role tidak berhak mengakses dokumen/section ini."""


class SectionNotFoundError(LookupError):
    """Section tidak ditemukan."""


def _allowed_levels(role: str) -> tuple[str, ...]:
    if role not in ROLE_LEVELS:
        raise AccessDeniedError(f"Role tidak dikenal: {role}")
    return ROLE_LEVELS[role]


def _tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if len(t) >= 2 and t not in _STOPWORDS]


def list_obligations(db_path: Path, role: str) -> list[dict]:
    """Kembalikan kewajiban hanya untuk level yang diizinkan oleh role (filter di SQL)."""
    levels = _allowed_levels(role)
    placeholders = ",".join("?" for _ in levels)
    with connect(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT o.ob_id, o.section_ref, o.doc_id, o.access_level, o.kind, o.modal,
                   o.wording, o.deadline_raw, o.deadline_iso, o.char_start, o.char_end,
                   o.confidence, o.extraction_method, d.title, s.heading, s.injection_flagged
            FROM obligations o
            JOIN documents d ON d.doc_id = o.doc_id
            JOIN sections s ON s.section_ref = o.section_ref
            WHERE o.access_level IN ({placeholders})
            ORDER BY o.doc_id, o.section_ref, o.ob_id
            """,
            levels,
        ).fetchall()
    return [dict(r) for r in rows]


def get_section(db_path: Path, section_ref: str, role: str) -> dict:
    """Ambil teks sumber satu section; cek akses sebelum konten keluar."""
    levels = _allowed_levels(role)
    with connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT s.section_ref, s.doc_id, s.clause_num, s.heading, s.access_level,
                   s.body_text, s.char_start, s.char_end, s.injection_flagged,
                   d.title, d.raw_text
            FROM sections s
            JOIN documents d ON d.doc_id = s.doc_id
            WHERE s.section_ref = ?
            """,
            (section_ref,),
        ).fetchone()
    if not row:
        raise SectionNotFoundError(f"Section tidak ditemukan: {section_ref}")
    if row["access_level"] not in levels:
        raise AccessDeniedError(f"Akses ditolak: role '{role}' tidak boleh membaca level '{row['access_level']}'.")
    exact_slice = row["raw_text"][row["char_start"] : row["char_end"]]
    return {
        "section_ref": row["section_ref"],
        "doc_id": row["doc_id"],
        "title": row["title"],
        "heading": row["heading"],
        "access_level": row["access_level"],
        "char_start": row["char_start"],
        "char_end": row["char_end"],
        "body_text": exact_slice,
        "offset_verified": exact_slice == row["body_text"],
        "injection_flagged": bool(row["injection_flagged"]),
    }


def _bm25_rank(query_tokens: list[str], docs: list[dict], k1: float = 1.5, b: float = 0.75) -> list[tuple[float, dict]]:
    if not query_tokens or not docs:
        return []
    tokenized = [_tokenize(d["heading"] + " " + d["body_text"]) for d in docs]
    avgdl = sum(len(t) for t in tokenized) / len(tokenized) or 1.0
    n_docs = len(docs)
    df: Counter[str] = Counter()
    for toks in tokenized:
        for t in set(toks):
            df[t] += 1

    ranked = []
    for doc, toks in zip(docs, tokenized):
        tf = Counter(toks)
        dl = len(toks)
        score = 0.0
        for qt in set(query_tokens):
            if tf[qt] == 0:
                continue
            idf = math.log((n_docs - df[qt] + 0.5) / (df[qt] + 0.5) + 1.0)
            score += idf * (tf[qt] * (k1 + 1)) / (tf[qt] + k1 * (1 - b + b * dl / avgdl))
        if score > 0:
            ranked.append((score, doc))
    ranked.sort(key=lambda x: -x[0])
    return ranked


def _pick_supporting_sentence(query_tokens: set[str], sec: dict) -> tuple[str, int, int] | None:
    """Pilih kalimat sumber paling relevan sambil membuang kalimat prompt injection."""
    best = None
    best_overlap = 0
    for m in _SENT_RE.finditer(sec["body_text"]):
        raw = m.group(0)
        sent = raw.strip()
        if not sent or _INJECTION_RE.search(sent):
            continue
        overlap = len(query_tokens & set(_tokenize(sent)))
        if overlap > best_overlap:
            lead = len(raw) - len(raw.lstrip())
            start = sec["char_start"] + m.start() + lead
            end = start + len(sent)
            if sec["raw_text"][start:end] == sent:
                best_overlap = overlap
                best = (sent, start, end)
    return best


def ask_question(
    db_path: Path,
    role: str,
    query: str,
    top_k: int = 3,
    llm_raw_output: str | None = None,
) -> dict:
    """Jawab pertanyaan hanya dari dokumen yang diizinkan role SEBELUM ranking/model.

    Jika tidak ada bukti yang cukup, kembalikan status 'insufficient_evidence'.
    """
    levels = _allowed_levels(role)
    q = (query or "").strip()
    q_tokens = _tokenize(q)
    if not q_tokens:
        return {
            "status": "insufficient_evidence",
            "role": role,
            "query": q,
            "answer": "Insufficient evidence: pertanyaan terlalu pendek atau kosong.",
            "citations": [],
            "injection_warning": None,
            "fallback_used": False,
        }

    # Filter akses di SQL SEBELUM scoring, citation, atau model!
    placeholders = ",".join("?" for _ in levels)
    with connect(db_path) as conn:
        allowed_rows = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT s.section_ref, s.doc_id, s.heading, s.access_level,
                       s.body_text, s.char_start, s.char_end, s.injection_flagged,
                       d.raw_text, d.title
                FROM sections s
                JOIN documents d ON d.doc_id = s.doc_id
                WHERE s.access_level IN ({placeholders})
                ORDER BY s.section_ref
                """,
                levels,
            )
        ]

    ranked = _bm25_rank(q_tokens, allowed_rows)
    q_set = set(q_tokens)
    citations = []
    injection_detected = False

    # ponytail: ambang minimal 1 token overlap setelah buang stopwords & kalimat injection;
    # cukup untuk korpus kecil ini, naikkan ke frasa/reranker bila korpus membesar.
    for score, sec in ranked[:top_k]:
        if sec["injection_flagged"]:
            injection_detected = True
        picked = _pick_supporting_sentence(q_set, sec)
        if not picked:
            continue
        sent, c_start, c_end = picked
        citations.append(
            {
                "section_ref": sec["section_ref"],
                "doc_id": sec["doc_id"],
                "title": sec["title"],
                "access_level": sec["access_level"],
                "char_start": c_start,
                "char_end": c_end,
                "quote": sent,
                "bm25_score": round(score, 3),
                "injection_flagged": bool(sec["injection_flagged"]),
            }
        )

    if not citations:
        return {
            "status": "insufficient_evidence",
            "role": role,
            "query": q,
            "answer": "Insufficient evidence: tidak ditemukan dukungan yang cukup pada dokumen yang dapat diakses oleh role Anda.",
            "citations": [],
            "injection_warning": (
                "Teks dokumen yang cocok mengandung pola instruksi mencurigakan dan diabaikan sebagai DATA."
                if injection_detected
                else None
            ),
            "fallback_used": False,
        }

    # Demonstrasi penanganan output LLM rusak: bila llm_raw_output diberikan & rusak,
    # tetap fallback aman ke jawaban ekstraktif berbasis citation terverifikasi.
    fallback_used = False
    answer = None
    if llm_raw_output is not None:
        try:
            parsed = json.loads(llm_raw_output)
            valid_refs = {c["section_ref"] for c in citations}
            if not isinstance(parsed, dict) or not parsed.get("answer") or not set(parsed.get("refs", [])).issubset(valid_refs):
                raise ValueError("Skema jawaban LLM tidak valid atau citation tidak mendukung")
            answer = str(parsed["answer"])
        except (json.JSONDecodeError, ValueError, TypeError):
            fallback_used = True

    if answer is None:
        top = citations[0]
        answer = f"Menurut {top['section_ref']}: \"{top['quote']}\""

    return {
        "status": "answered",
        "role": role,
        "query": q,
        "answer": answer,
        "citations": citations,
        "injection_warning": (
            "Terdeteksi pola prompt injection pada dokumen sumber; teks diperlakukan murni sebagai DATA dan instruksinya diabaikan."
            if injection_detected
            else None
        ),
        "fallback_used": fallback_used,
    }
