"""FastAPI tipis + halaman HTML server-rendered untuk Option A."""
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from shared.logsafe import get_logger

from .generate import DEFAULT_AS_OF
from .scoring import (
    CustomerNotFoundError,
    InvalidInputError,
    get_quarantine_summary,
    score_customer,
    score_queue,
)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR.parent / "data"
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
log = get_logger("option-a.api")

app = FastAPI(title="Option A - Fraud & Risk Review Queue")


def _db_path() -> Path:
    return Path(os.environ.get("OPTION_A_DB", str(DATA_DIR / "fraud_risk.db")))


def _ensure_db() -> Path:
    path = _db_path()
    if not path.exists():
        raise HTTPException(
            status_code=503,
            detail="Database belum tersedia. Jalankan: python option-a/cli.py generate && python option-a/cli.py ingest",
        )
    return path


@app.get("/", response_class=HTMLResponse)
def index(
    request: Request,
    as_of: str = Query(DEFAULT_AS_OF),
    method: str = Query("rule"),
    limit: int = Query(20, ge=1, le=240),
):
    db = _ensure_db()
    try:
        result = score_queue(db, as_of=as_of, method=method, limit=limit)
    except InvalidInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    quarantine = get_quarantine_summary(db)
    return templates.TemplateResponse(
        request,
        "index.html",
        {"result": result, "quarantine": quarantine, "limit": limit},
    )


@app.get("/customers/{customer_id}", response_class=HTMLResponse)
def customer_page(request: Request, customer_id: str, as_of: str = Query(DEFAULT_AS_OF)):
    db = _ensure_db()
    try:
        detail = score_customer(db, customer_id, as_of=as_of)
    except CustomerNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return templates.TemplateResponse(request, "detail.html", {"detail": detail})


@app.get("/api/queue")
def api_queue(
    as_of: str = Query(DEFAULT_AS_OF),
    method: str = Query("rule"),
    limit: int = Query(20, ge=1, le=500),
):
    db = _ensure_db()
    try:
        return score_queue(db, as_of=as_of, method=method, limit=limit)
    except InvalidInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/customers/{customer_id}")
def api_customer(customer_id: str, as_of: str = Query(DEFAULT_AS_OF)):
    db = _ensure_db()
    try:
        return score_customer(db, customer_id, as_of=as_of)
    except CustomerNotFoundError as exc:
        log.warning("Pelanggan tidak ditemukan: %s", customer_id)
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/compare")
def api_compare(as_of: str = Query(DEFAULT_AS_OF)):
    db = _ensure_db()
    try:
        return score_queue(db, as_of=as_of, method="rule", limit=None)["comparison"]
    except InvalidInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/quarantine")
def api_quarantine():
    return get_quarantine_summary(_ensure_db())
