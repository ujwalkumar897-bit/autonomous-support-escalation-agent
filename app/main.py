from fastapi import FastAPI, HTTPException
from pydantic import ValidationError
from app.models import Ticket
from app.triage import triage
from app.tools import ToolRegistry

app = FastAPI(title="Support Triage Agent", version="1.0.0", description="Local, confidence-aware support triage demo")
tools = ToolRegistry()

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/tickets/triage")
def triage_ticket(ticket: Ticket):
    return triage(ticket)

@app.post("/tools/{name}")
def run_tool(name: str, arguments: dict):
    try:
        return {"result": tools.invoke(name, arguments)}
    except (ValueError, ValidationError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
