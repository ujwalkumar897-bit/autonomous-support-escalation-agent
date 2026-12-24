# Architecture — TriageOps AI

TriageOps AI follows a modular, layered FastAPI architecture:

- **API Routers (`app/routers/`)**: `auth_router.py`, `tickets_router.py`, `knowledge_router.py`, `tools_router.py`, `admin_router.py`.
- **Security & Auth (`app/auth.py`, `app/config.py`)**: Argon2 password hashing, HMAC-SHA256 JWT tokens with `org_id` and `jti` claims, DB-backed token revocation, and sliding-window rate limiting.
- **Triage & AI (`app/triage.py`, `app/llm_adapter.py`)**: Deterministic multi-signal classifier with SLA assignment, explainable `decision_trace`, and optional provider-independent LLM adapter with prompt-injection defense and automatic fallback.
- **Knowledge & Tools (`app/knowledge.py`, `app/tools.py`)**: Tenant-isolated KB retrieval/CRUD and 5 allow-listed Pydantic-validated tools with idempotency support.
- **Persistence (`app/database.py`, `app/store.py`)**: Thread-safe SQLite with foreign keys, additive migrations, and append-only `audit_logs` and `ticket_events`.
