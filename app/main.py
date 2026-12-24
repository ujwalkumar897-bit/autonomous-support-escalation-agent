from pathlib import Path
import time
from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from app.auth import (
    LoginRequest,
    RegisterRequest,
    UserPublic,
    auth_store,
    create_access_token,
    get_current_user,
    require_roles,
    security_scheme,
)
from app.knowledge import ARTICLES, retrieve
from app.models import (
    BatchTriageRequest,
    ResolveTicketRequest,
    Ticket,
    ToolExecutionLog,
    TriageResult,
)
from app.store import SupportStore
from app.tools import ToolRegistry
from app.triage import triage

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="TriageOps AI — Autonomous Support & Escalation Agent",
    version="2.1.0",
    description="Enterprise-grade confidence-aware support triage, KB grounding, RBAC/JWT auth, and allow-listed tool execution.",
)

tools = ToolRegistry()
store = SupportStore()

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
def serve_ui():
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        return {"message": "UI not found. Visit /docs for API documentation."}
    return FileResponse(str(index_path))


@app.get("/health")
def health():
    return {"status": "ok", "version": app.version, "metrics": store.analytics()}


# --- Authentication & RBAC ---

@app.post("/auth/login")
def login(payload: LoginRequest):
    user = auth_store.authenticate(payload.username, payload.password)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")
    token = create_access_token(user)
    return {"access_token": token, "token_type": "bearer", "user": user}


@app.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest):
    try:
        user = auth_store.register(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    token = create_access_token(user)
    return {"access_token": token, "token_type": "bearer", "user": user}


@app.get("/auth/me", response_model=UserPublic)
def me(user: UserPublic = Depends(get_current_user)):
    return user


@app.post("/auth/logout")
def logout(
    credentials: HTTPAuthorizationCredentials | None = Depends(security_scheme),
    user: UserPublic = Depends(get_current_user),
):
    if credentials and credentials.credentials:
        auth_store.revoke_token(credentials.credentials)
    return {"message": f"Logged out {user.username}"}


# --- Triage & Escalation Queue ---

@app.post("/tickets/triage", response_model=TriageResult)
def triage_ticket(
    ticket: Ticket,
    threshold: float = Query(default=0.65, ge=0.1, le=0.99),
    user: UserPublic = Depends(require_roles("admin", "agent")),
):
    raw = triage(ticket, threshold=threshold)
    result = TriageResult.model_validate(raw)
    store.save_triage(ticket, result)
    return result


@app.post("/tickets/triage/batch")
def triage_batch(
    payload: BatchTriageRequest,
    user: UserPublic = Depends(require_roles("admin", "agent")),
):
    results = []
    for ticket in payload.tickets:
        raw = triage(ticket, threshold=payload.threshold)
        result = TriageResult.model_validate(raw)
        store.save_triage(ticket, result)
        results.append(result)
    return {"count": len(results), "results": results}


@app.get("/tickets")
def list_tickets(
    category: str | None = None,
    escalated: bool | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    user: UserPublic = Depends(get_current_user),
):
    return {"tickets": store.list_tickets(category=category, escalated=escalated, status=status_filter)}


@app.patch("/tickets/{ticket_id}/resolve")
def resolve_ticket(
    ticket_id: str,
    payload: ResolveTicketRequest,
    user: UserPublic = Depends(require_roles("admin", "agent")),
):
    try:
        record = store.resolve_ticket(ticket_id, f"{payload.resolution_note} (by {user.username})")
        return {"ticket": record}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# --- Knowledge Base, Tools & Analytics ---

@app.get("/knowledge")
def list_knowledge(q: str | None = None, user: UserPublic = Depends(get_current_user)):
    if q:
        hits = retrieve(q, limit=5)
        return {
            "query": q,
            "articles": [
                {"id": a.id, "title": a.title, "text": a.text, "category": a.category, "score": score}
                for a, score in hits
            ],
        }
    return {
        "articles": [
            {"id": a.id, "title": a.title, "text": a.text, "category": a.category, "score": 1.0}
            for a in ARTICLES
        ]
    }


@app.get("/tools")
def list_tools(user: UserPublic = Depends(get_current_user)):
    return {"tools": tools.list_tools()}


@app.post("/tools/{name}")
def run_tool(
    name: str,
    arguments: dict,
    user: UserPublic = Depends(require_roles("admin", "agent")),
):
    start = time.perf_counter()
    try:
        result = tools.invoke(name, arguments)
        elapsed = round((time.perf_counter() - start) * 1000, 2)
        store.log_tool(ToolExecutionLog(tool_name=name, arguments=arguments, result=result, duration_ms=elapsed))
        return {"result": result, "duration_ms": elapsed, "executed_by": user.username}
    except (ValueError, ValidationError) as exc:
        elapsed = round((time.perf_counter() - start) * 1000, 2)
        store.log_tool(ToolExecutionLog(tool_name=name, arguments=arguments, error=str(exc), duration_ms=elapsed))
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/analytics")
def get_analytics(user: UserPublic = Depends(get_current_user)):
    return {
        "summary": store.analytics(),
        "recent_tool_logs": store.list_tool_logs(limit=15),
    }
