"""FastAPI tipis + HTML server-rendered untuk Option C."""
import os
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from .workflow import (
    InvalidTransitionError,
    RequestNotFoundError,
    UnauthorizedApproverError,
    approve_request,
    execute_request,
    list_state,
    load_policy,
    submit_request,
)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR.parent / "data"
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

app = FastAPI(title="Option C - Agentic Workforce Automation")


def _db_path() -> Path:
    return Path(os.environ.get("OPTION_C_DB", str(DATA_DIR / "workforce.db")))


def _ensure_db() -> Path:
    path = _db_path()
    if not path.exists():
        raise HTTPException(
            status_code=503,
            detail="Database belum tersedia. Jalankan: python option-c/cli.py generate && python option-c/cli.py seed",
        )
    return path


class SubmitPayload(BaseModel):
    idempotency_key: str
    requester_id: str
    channel: str = "portal"
    text: str


class ApprovePayload(BaseModel):
    approver_id: str
    decision: str = "approve"


class ExecutePayload(BaseModel):
    simulate_failure: str = "none"


@app.get("/", response_class=HTMLResponse)
def index(request: Request, msg: str = "", err: str = ""):
    state = list_state(_ensure_db())
    return templates.TemplateResponse(request, "index.html", {"state": state, "msg": msg, "err": err})


@app.post("/ui/submit")
def ui_submit(
    idempotency_key: str = Form(...),
    requester_id: str = Form(...),
    channel: str = Form("portal"),
    text: str = Form(...),
):
    db = _ensure_db()
    try:
        res = submit_request(db, load_policy(DATA_DIR), idempotency_key, requester_id, channel, text)
    except ValueError as exc:
        return RedirectResponse(url=f"/?err={exc}", status_code=303)
    note = "duplikat diabaikan" if res["deduplicated"] else f"dibuat ({res['request']['status']})"
    return RedirectResponse(url=f"/?msg=Request {res['request']['request_id']} {note}", status_code=303)


@app.post("/ui/approve/{request_id}")
def ui_approve(request_id: str, approver_id: str = Form(...), decision: str = Form("approve")):
    db = _ensure_db()
    try:
        req = approve_request(db, request_id, approver_id, decision)
    except (UnauthorizedApproverError, InvalidTransitionError, RequestNotFoundError, ValueError) as exc:
        return RedirectResponse(url=f"/?err={exc}", status_code=303)
    return RedirectResponse(url=f"/?msg={request_id} menjadi {req['status']}", status_code=303)


@app.post("/ui/execute/{request_id}")
def ui_execute(request_id: str, simulate_failure: str = Form("none")):
    db = _ensure_db()
    try:
        res = execute_request(db, request_id, simulate_failure=simulate_failure)
    except (InvalidTransitionError, RequestNotFoundError, ValueError) as exc:
        return RedirectResponse(url=f"/?err={exc}", status_code=303)
    if res["error"]:
        return RedirectResponse(url=f"/?err={request_id}: {res['error']}", status_code=303)
    extra = " (deduplicated dari ledger)" if res["deduplicated"] else ""
    return RedirectResponse(url=f"/?msg={request_id} COMPLETED{extra}", status_code=303)


@app.get("/api/state")
def api_state():
    return list_state(_ensure_db())


@app.post("/api/requests")
def api_submit(payload: SubmitPayload):
    db = _ensure_db()
    try:
        return submit_request(db, load_policy(DATA_DIR), payload.idempotency_key, payload.requester_id, payload.channel, payload.text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/requests/{request_id}/approve")
def api_approve(request_id: str, payload: ApprovePayload):
    db = _ensure_db()
    try:
        return approve_request(db, request_id, payload.approver_id, payload.decision)
    except UnauthorizedApproverError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except RequestNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (InvalidTransitionError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/requests/{request_id}/execute")
def api_execute(request_id: str, payload: ExecutePayload):
    db = _ensure_db()
    try:
        return execute_request(db, request_id, simulate_failure=payload.simulate_failure)
    except RequestNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (InvalidTransitionError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
