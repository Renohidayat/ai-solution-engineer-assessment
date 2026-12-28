"""FastAPI tipis + HTML server-rendered untuk Option D."""
import os
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from .scanner import get_overview, register_source, review_finding, scan_all_sources

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR.parent / "data"
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

app = FastAPI(title="Option D - Data Governance & Privacy")


def _db_path() -> Path:
    return Path(os.environ.get("OPTION_D_DB", str(DATA_DIR / "governance.db")))


def _ensure_db() -> Path:
    path = _db_path()
    if not path.exists():
        raise HTTPException(
            status_code=503,
            detail="Database belum tersedia. Jalankan: python option-d/cli.py generate && python option-d/cli.py scan",
        )
    return path


class ReviewPayload(BaseModel):
    decision: str
    actor: str = "privacy_reviewer"
    action: str | None = None
    note: str = ""


@app.get("/", response_class=HTMLResponse)
def index(request: Request, msg: str = "", err: str = ""):
    data = get_overview(_ensure_db())
    return templates.TemplateResponse(request, "index.html", {"data": data, "msg": msg, "err": err})


@app.post("/ui/scan")
def ui_scan():
    scan_all_sources(_ensure_db())
    return RedirectResponse(url="/?msg=Scan selesai tanpa menyimpan nilai mentah", status_code=303)


@app.post("/ui/findings/{finding_id}/review")
def ui_review(
    finding_id: str,
    decision: str = Form(...),
    actor: str = Form("privacy_reviewer"),
    action: str = Form(""),
    note: str = Form(""),
):
    try:
        review_finding(_ensure_db(), finding_id, decision, actor, action=action or None, note=note)
    except (ValueError, LookupError) as exc:
        return RedirectResponse(url=f"/?err={exc}", status_code=303)
    return RedirectResponse(url=f"/?msg={finding_id} -> {decision}", status_code=303)


@app.get("/api/overview")
def api_overview():
    return get_overview(_ensure_db())


@app.post("/api/scan")
def api_scan():
    return scan_all_sources(_ensure_db())


@app.post("/api/findings/{finding_id}/review")
def api_review(finding_id: str, payload: ReviewPayload):
    try:
        return review_finding(_ensure_db(), finding_id, payload.decision, payload.actor, payload.action, payload.note)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/sources")
def api_register_source(source: dict):
    required = ("source_id", "name", "domain", "file_path", "access_scope")
    for k in required:
        if not source.get(k):
            raise HTTPException(status_code=400, detail=f"Field wajib hilang: {k}")
    register_source(_db_path(), source)
    return {"registered": source["source_id"]}
