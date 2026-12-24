# Autonomous Support & Escalation Agent

A full-stack, confidence-aware support-ticket triage and escalation platform built with **FastAPI**, **Pydantic v2**, and a **Command Center Web UI**. It demonstrates retrieval-style knowledge-base grounding, deterministic multi-signal routing, SLA assignment, human-in-the-loop (HITL) escalation queues, and allow-listed tool execution with audit logging—without requiring paid LLM APIs.

## Key Features
- **Confidence-Aware Triage Engine (`app/triage.py`)**: Multi-signal classification (`security`, `compliance`, `technical`, `billing`, `account`, `general`), urgency detection, SLA target assignment (`P1 - 15m` to `P4 - 24h`), configurable confidence threshold, and step-by-step `decision_trace`.
- **Knowledge-Base Grounding (`app/knowledge.py`)**: Weighted token-overlap retrieval with category boosting across 9+ support articles (`KB-101` to `KB-501`).
- **Allow-Listed Safe Tool Registry (`app/tools.py`)**: 5 strictly validated tools (`lookup_order`, `check_service_status`, `verify_account_status`, `create_escalation_ticket`, `draft_refund_request`) with Pydantic schema enforcement and execution audit logs.
- **Interactive Command Center UI (`app/static/`)**: Dark-mode dashboard served at `/` with live ticket simulation, preset scenarios, escalation queue filtering, one-click HITL resolution, safe tool runner, KB search, and real-time analytics.
- **Comprehensive Test Suite (`tests/`)**: Unit and FastAPI `TestClient` integration tests covering triage, KB retrieval, tool allow-listing, and all API endpoints.

## Run Commands

### 1. Setup Virtual Environment & Install Dependencies
```powershell
cd C:\Users\HP\.gemini\antigravity\scratch\autonomous-support-escalation-agent
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Run the Application (Backend + Web UI)
```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
- **Web UI (Command Center)**: http://127.0.0.1:8000/
- **Interactive API Docs (Swagger)**: http://127.0.0.1:8000/docs

### 3. Run All Tests
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
