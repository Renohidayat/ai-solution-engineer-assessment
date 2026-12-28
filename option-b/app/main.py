"""FastAPI tipis + HTML server-rendered untuk Option B."""
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from shared.logsafe import get_logger

from .qa import (
    ROLE_LEVELS,
    AccessDeniedError,
    SectionNotFoundError,
    ask_question,
    get_section,
    list_obligations,
)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR.parent / "data"
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
log = get_logger("option-b.api")

app = FastAPI(title="Option B - Regulatory & Document Intelligence")


def _db_path() -> Path:
    return Path(os.environ.get("OPTION_B_DB", str(DATA_DIR / "regulatory.db")))


def _ensure_db() -> Path:
    path = _db_path()
    if not path.exists():
        raise HTTPException(
            status_code=503,
            detail="Database belum tersedia. Jalankan: python option-b/cli.py generate && python option-b/cli.py ingest",
        )
    return path


@app.get("/", response_class=HTMLResponse)
def index(
    request: Request,
    role: str = Query("viewer"),
    q: str = Query(""),
    ref: str = Query(""),
):
    db = _ensure_db()
    if role not in ROLE_LEVELS:
        raise HTTPException(status_code=403, detail=f"Role tidak dikenal: {role}")
    obligations = list_obligations(db, role)
    qa_result = ask_question(db, role, q) if q.strip() else None
    section = None
    section_error = None
    if ref.strip():
        try:
            section = get_section(db, ref.strip(), role)
        except AccessDeniedError as exc:
            section_error = str(exc)
        except SectionNotFoundError as exc:
            section_error = str(exc)
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "role": role,
            "roles": list(ROLE_LEVELS),
            "q": q,
            "obligations": obligations,
            "qa_result": qa_result,
            "section": section,
            "section_error": section_error,
        },
    )


@app.get("/api/obligations")
def api_obligations(role: str = Query("viewer")):
    db = _ensure_db()
    try:
        return {"role": role, "obligations": list_obligations(db, role)}
    except AccessDeniedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@app.get("/api/sections/{section_ref:path}")
def api_section(section_ref: str, role: str = Query("viewer")):
    db = _ensure_db()
    try:
        return get_section(db, section_ref, role)
    except AccessDeniedError as exc:
        log.warning("Akses section ditolak untuk role=%s", role)
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except SectionNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/ask")
def api_ask(role: str = Query("viewer"), q: str = Query("")):
    db = _ensure_db()
    try:
        return ask_question(db, role, q)
    except AccessDeniedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
