"""FastAPI web dashboard and API for ApprovalQ."""

import hmac
import hashlib
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

import config
import database
import dispatcher
import ingest
import links
from masking import log_event
from schemas import CallUpdateInput, IncomingMessage

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

app = FastAPI(title="ApprovalQ", version="1.0.0")

# Simple in-memory sliding-window rate limiter: ip -> list of unix timestamps
_RATE_BUCKETS: dict[str, list[float]] = defaultdict(list)


@app.on_event("startup")
def on_startup() -> None:
    database.init_db()


def _sign_session(username: str) -> str:
    sig = hmac.new(
        config.APP_SECRET_KEY.encode("utf-8"),
        username.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{username}:{sig}"


def _read_session_user(request: Request) -> str | None:
    cookie = request.cookies.get("approvalq_session")
    if not cookie or ":" not in cookie:
        return None
    username, sig = cookie.split(":", 1)
    expected = _sign_session(username).split(":", 1)[1]
    if hmac.compare_digest(sig, expected):
        return username
    return None


def require_user(request: Request) -> str:
    user = _read_session_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user


def _check_rate_limit(client_ip: str) -> None:
    now = time.time()
    window_start = now - 60.0
    timestamps = [t for t in _RATE_BUCKETS[client_ip] if t >= window_start]
    if len(timestamps) >= config.RATE_LIMIT_PER_MINUTE:
        _RATE_BUCKETS[client_ip] = timestamps
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Try again in a minute.")
    timestamps.append(now)
    _RATE_BUCKETS[client_ip] = timestamps


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next: Any) -> Any:
    request_id = str(uuid.uuid4())[:8]
    request.state.request_id = request_id
    start = time.perf_counter()
    try:
        response = await call_next(request)
        duration_ms = (time.perf_counter() - start) * 1000
        log_event(
            "http_request",
            request_id=request_id,
            duration_ms=duration_ms,
            method=request.method,
            path=request.url.path,
            http_status=response.status_code,
        )
        response.headers["X-Request-ID"] = request_id
        return response
    except Exception as exc:
        duration_ms = (time.perf_counter() - start) * 1000
        log_event(
            "unhandled_exception",
            level="ERROR",
            request_id=request_id,
            duration_ms=duration_ms,
            path=request.url.path,
            error=type(exc).__name__,
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error.", "request_id": request_id},
        )


@app.get("/health")
def health() -> JSONResponse:
    """Verify live database connectivity."""
    try:
        ok = database.check_db_health()
    except Exception:
        ok = False
    if not ok:
        return JSONResponse(status_code=503, content={"status": "error", "database": "unreachable"})
    return JSONResponse(status_code=200, content={"status": "ok", "database": "connected"})


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "login.html", {"error": None})


@app.post("/login", response_model=None)
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
) -> HTMLResponse | RedirectResponse:
    valid_owner = username == config.OWNER_USERNAME and hmac.compare_digest(
        password, config.OWNER_PASSWORD
    )
    valid_admin = username == config.ADMIN_USERNAME and hmac.compare_digest(
        password, config.ADMIN_PASSWORD
    )
    if not (valid_owner or valid_admin):
        return templates.TemplateResponse(
            request,
            "login.html",
            {"error": "Invalid username or password."},
            status_code=401,
        )
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(
        key="approvalq_session",
        value=_sign_session(username),
        httponly=True,
        samesite="lax",
    )
    log_event("user_login", request_id=getattr(request.state, "request_id", ""), user=username)
    return response


@app.post("/logout")
def logout() -> RedirectResponse:
    response = RedirectResponse(url="/login", status_code=303)
    response.delete_cookie("approvalq_session")
    return response


@app.get("/", response_class=HTMLResponse, response_model=None)
def dashboard(request: Request) -> HTMLResponse | RedirectResponse:
    user = _read_session_user(request)
    if not user:
        return RedirectResponse(url="/login", status_code=303)

    approvals = database.list_approvals()
    movements = database.list_movements()
    ledger = database.list_ledger()
    call_updates = database.list_call_updates()
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "user": user,
            "approvals": approvals,
            "movements": movements,
            "ledger": ledger,
            "call_updates": call_updates,
            "banner": request.query_params.get("msg"),
        },
    )


@app.post("/api/messages")
def ingest_single_message(
    payload: IncomingMessage,
    request: Request,
    user: str = Depends(require_user),
) -> dict[str, Any]:
    _check_rate_limit(request.client.host if request.client else "unknown")
    ts = payload.timestamp or datetime.now(timezone.utc).isoformat()
    return dispatcher.process_incoming_message(
        sender=payload.sender,
        text=payload.text,
        timestamp=ts,
        idempotency_key=payload.idempotency_key,
        request_id=getattr(request.state, "request_id", ""),
    )


@app.post("/dashboard/message")
def dashboard_submit_message(
    request: Request,
    sender: str = Form("Supervisor"),
    text: str = Form(...),
    user: str = Depends(require_user),
) -> RedirectResponse:
    _check_rate_limit(request.client.host if request.client else "unknown")
    cleaned = text.strip()
    if not cleaned:
        return RedirectResponse(url="/?msg=Message+cannot+be+blank", status_code=303)
    ts = datetime.now(timezone.utc).isoformat()
    result = dispatcher.process_incoming_message(
        sender=sender.strip() or "Supervisor",
        text=cleaned,
        timestamp=ts,
        request_id=getattr(request.state, "request_id", ""),
    )
    return RedirectResponse(url=f"/?msg=Processed+status+{result['status']}", status_code=303)


@app.post("/api/upload-whatsapp")
async def upload_whatsapp_export(
    request: Request,
    file: UploadFile = File(...),
    user: str = Depends(require_user),
) -> dict[str, Any]:
    _check_rate_limit(request.client.host if request.client else "unknown")
    raw_bytes = await file.read()
    text = raw_bytes.decode("utf-8", errors="replace")
    parsed = ingest.parse_whatsapp_export(text)
    results = [
        dispatcher.process_incoming_message(
            sender=item["sender"],
            text=item["text"],
            timestamp=item["timestamp"],
            idempotency_key=item["idempotency_key"],
            request_id=getattr(request.state, "request_id", ""),
        )
        for item in parsed
    ]
    return {"parsed_count": len(parsed), "results": results}


@app.post("/api/approvals/{approval_id}/decide")
def decide_via_api(
    approval_id: int,
    decision: str = Form(...),
    note: str = Form(""),
    override_reason: str = Form(""),
    user: str = Depends(require_user),
) -> dict[str, Any]:
    if user != config.OWNER_USERNAME:
        raise HTTPException(status_code=403, detail="Only the owner can approve or reject.")
    result = dispatcher.apply_owner_decision(
        approval_id=approval_id,
        decision=decision,
        actor=user,
        note=note,
    )
    if not result["ok"]:
        raise HTTPException(status_code=400, detail=result["error"])
    if override_reason.strip():
        database.record_override(
            approval_id=approval_id,
            field_name="owner_decision_note",
            old_value="flagged",
            new_value=decision,
            reason=override_reason.strip(),
            created_by=user,
        )
    return result


@app.post("/dashboard/decide/{approval_id}")
def decide_via_dashboard(
    approval_id: int,
    decision: str = Form(...),
    note: str = Form(""),
    user: str = Depends(require_user),
) -> RedirectResponse:
    if user != config.OWNER_USERNAME:
        return RedirectResponse(url="/?msg=Only+owner+can+approve+or+reject", status_code=303)
    result = dispatcher.apply_owner_decision(
        approval_id=approval_id,
        decision=decision,
        actor=user,
        note=note,
    )
    msg = f"Card+{approval_id}+{decision}" if result["ok"] else result["error"]
    return RedirectResponse(url=f"/?msg={msg}", status_code=303)


@app.post("/api/call-updates")
def add_call_update_api(
    payload: CallUpdateInput,
    request: Request,
    user: str = Depends(require_user),
) -> dict[str, Any]:
    _check_rate_limit(request.client.host if request.client else "unknown")
    return dispatcher.process_call_update(
        spoken_with=payload.spoken_with,
        summary=payload.summary,
        actor=user,
        request_id=getattr(request.state, "request_id", ""),
    )


@app.post("/dashboard/call-update")
def add_call_update_dashboard(
    request: Request,
    spoken_with: str = Form(...),
    summary: str = Form(...),
    user: str = Depends(require_user),
) -> RedirectResponse:
    _check_rate_limit(request.client.host if request.client else "unknown")
    if not spoken_with.strip() or not summary.strip():
        return RedirectResponse(url="/?msg=Call+fields+cannot+be+blank", status_code=303)
    res = dispatcher.process_call_update(
        spoken_with=spoken_with.strip(),
        summary=summary.strip(),
        actor=user,
        request_id=getattr(request.state, "request_id", ""),
    )
    count = res["affected_count"]
    return RedirectResponse(
        url=f"/?msg=Call+update+saved;+{count}+affected+draft(s)+created",
        status_code=303,
    )


@app.post("/api/call-notifications/{notif_id}/decide")
def decide_call_notification_api(
    notif_id: int,
    decision: str = Form(...),
    user: str = Depends(require_user),
) -> dict[str, Any]:
    if user != config.OWNER_USERNAME:
        raise HTTPException(status_code=403, detail="Only the owner can approve drafts.")
    result = dispatcher.apply_call_notification_decision(
        notif_id=notif_id,
        decision=decision,
        actor=user,
    )
    if not result["ok"]:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@app.post("/dashboard/call-notification/{notif_id}/decide")
def decide_call_notification_dashboard(
    notif_id: int,
    decision: str = Form(...),
    user: str = Depends(require_user),
) -> RedirectResponse:
    if user != config.OWNER_USERNAME:
        return RedirectResponse(url="/?msg=Only+owner+can+approve+drafts", status_code=303)
    result = dispatcher.apply_call_notification_decision(
        notif_id=notif_id,
        decision=decision,
        actor=user,
    )
    msg = (
        f"Draft+for+{result['recipient']}+{decision}"
        if result["ok"]
        else result["error"]
    )
    return RedirectResponse(url=f"/?msg={msg}", status_code=303)


@app.get("/approve-link")
def decide_via_signed_link(
    token: str,
    user: str = Depends(require_user),
) -> JSONResponse:
    ok, reason, payload = links.verify_and_consume_link_token(token=token, current_user=user)
    if not ok or not payload:
        raise HTTPException(status_code=403, detail=reason)
    result = dispatcher.apply_owner_decision(
        approval_id=int(payload["aid"]),
        decision=payload["act"],
        actor=user,
        note="Decided via signed link",
    )
    return JSONResponse(status_code=200, content=result)


@app.get("/api/metrics")
def metrics_json(user: str = Depends(require_user)) -> dict[str, Any]:
    return database.get_metrics_summary()


@app.get("/admin/metrics", response_class=HTMLResponse, response_model=None)
def metrics_page(request: Request) -> HTMLResponse | RedirectResponse:
    user = _read_session_user(request)
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    summary = database.get_metrics_summary()
    return templates.TemplateResponse(
        request,
        "metrics.html",
        {"user": user, "metrics": summary, "app_env": config.APP_ENV},
    )


@app.post("/admin/reset")
def reset_demo_data(user: str = Depends(require_user)) -> dict[str, str]:
    """Reset local DB in development/test only; disabled in production."""
    if config.APP_ENV == "production":
        raise HTTPException(status_code=403, detail="Reset is disabled in production.")
    database.reset_db()
    return {"status": "reset_complete"}
