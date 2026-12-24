import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.routers.admin_router import router as admin_router
from app.routers.auth_router import router as auth_router
from app.routers.knowledge_router import router as knowledge_router
from app.routers.tickets_router import router as tickets_router
from app.routers.tools_router import router as tools_router

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="TriageOps AI — Enterprise Support & Escalation Platform",
    version="3.0.0",
    description="Multi-tenant, confidence-aware support triage, KB grounding, RBAC/JWT auth, and allow-listed tool execution.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    response = await call_next(request)
    response.headers["X-Request-ID"] = req_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.include_router(auth_router)
app.include_router(tickets_router)
app.include_router(knowledge_router)
app.include_router(tools_router)
app.include_router(admin_router)


@app.get("/", include_in_schema=False)
def serve_ui():
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        return {"message": "UI not found. Visit /docs for API documentation."}
    return FileResponse(str(index_path))


@app.get("/health", tags=["System"])
def health():
    return {
        "status": "ok",
        "version": app.version,
        "env": settings.env,
        "ai_provider": settings.ai_provider,
    }


@app.get("/ready", tags=["System"])
def ready():
    from app.auth import db

    try:
        with db.lock:
            db.conn.execute("SELECT 1").fetchone()
        return {"status": "ready", "database": "connected"}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database not ready: {type(exc).__name__}")
