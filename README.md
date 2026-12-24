# Autonomous Support & Escalation Agent

A self-contained support-ticket triage API demonstrating retrieval-style grounding, deterministic routing, confidence-aware escalation, and allow-listed tool execution. It runs without paid model APIs; an LLM adapter can be added later behind the same interface.

## Features
- Ticket classification from explicit signals and keyword evidence.
- Confidence score with a configurable escalation threshold.
- Knowledge-base retrieval using transparent token overlap.
- Safe tool registry with argument validation and no arbitrary execution.
- FastAPI endpoints and unit tests.

## Quick start
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000/docs.

## Safety and scope
This implementation uses deterministic local logic, not a hosted LLM. It makes no measured accuracy or latency claims. Do not put real customer data or secrets in this public repository. Add authentication, persistence, monitoring, privacy review, and human approval before production use.
