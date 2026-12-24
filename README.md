# TriageOps AI — Autonomous Support & Escalation Platform

**TriageOps AI** is a production-ready, confidence-aware customer support triage and escalation platform built with **FastAPI**, **Pydantic v2**, **SQLite**, **JWT/RBAC**, and a **Command Center Web UI**. It combines deterministic multi-signal routing, knowledge-base grounding, human-in-the-loop (HITL) escalation queues, and allow-listed tool execution—with zero external LLM API costs.

---

## Architecture

```mermaid
flowchart LR
    UI["Command Center UI (JWT Auth + RBAC)"] --> API["FastAPI Gateway"]
    API --> AUTH["JWT & RBAC Guard"]
    API --> TRIAGE["Triage Engine (Signals + SLA + Confidence)"]
    TRIAGE --> KB["Knowledge Base Retriever"]
    API --> TOOLS["Allow-Listed Tool Registry"]
    API --> DB[("SQLite Store (Tickets + Audit Logs)")]
```

## Core Capabilities
- **Enterprise Auth & RBAC (`app/auth.py`)**: PBKDF2-SHA256 password hashing, HMAC-SHA256 JWT tokens, server-side logout revocation, and 3-tier role-based access (`admin`, `agent`, `viewer`).
- **Confidence-Aware Triage (`app/triage.py`)**: Multi-signal classification (`security`, `compliance`, `technical`, `billing`, `account`, `general`), urgency elevation, SLA targets (`P1 - 15m` to `P4 - 24h`), and explainable `decision_trace`.
- **Knowledge Base Grounding (`app/knowledge.py`)**: Weighted token-overlap retrieval with category boosting across 9+ support articles (`KB-101` to `KB-501`).
- **Allow-Listed Safe Tool Registry (`app/tools.py`)**: 5 Pydantic-validated tools (`lookup_order`, `check_service_status`, `verify_account_status`, `create_escalation_ticket`, `draft_refund_request`) with execution audit logging.
- **SQLite Persistence (`app/store.py`)**: Thread-safe relational storage for triaged tickets, HITL resolutions, and tool execution logs.
- **Docker & CI/CD Ready**: Includes `Dockerfile`, `docker-compose.yml`, and GitHub Actions CI (`.github/workflows/ci.yml`).

---

## Quick Start

### Option A: Local Python
```powershell
cd autonomous-support-escalation-agent
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### Option B: Docker Compose
```bash
docker compose up --build
```

- **Command Center UI**: http://127.0.0.1:8000/
- **Swagger API Docs**: http://127.0.0.1:8000/docs

### Demo Credentials (RBAC)
| Role | Username | Password | Permissions |
| :--- | :--- | :--- | :--- |
| **Admin** | `admin` | `admin123` | Full access (triage, resolve, tools, analytics) |
| **Agent** | `agent` | `agent123` | Triage, resolve queue, execute safe tools |
| **Viewer** | `viewer` | `viewer123` | Read-only access to tickets, KB, analytics |

---

## Testing
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
Includes **22 automated tests** covering unit logic, JWT/RBAC security, SQLite persistence, tool validation, and end-to-end API integration.

## License
MIT License — see [LICENSE](LICENSE).
