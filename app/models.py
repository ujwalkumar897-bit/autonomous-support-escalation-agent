from datetime import datetime, timezone
from typing import Any, Literal
from pydantic import BaseModel, Field


CategoryType = Literal["security", "billing", "account", "technical", "compliance", "general"]
PriorityType = Literal["critical", "high", "normal", "low"]
TierType = Literal["standard", "premium", "enterprise"]
TicketStatus = Literal["open", "escalated", "resolved"]


class Ticket(BaseModel):
    ticket_id: str = Field(min_length=1, max_length=80)
    subject: str = Field(min_length=1, max_length=240)
    message: str = Field(min_length=1, max_length=10000)
    customer_tier: TierType = "standard"


class KnowledgeArticleOut(BaseModel):
    id: str
    title: str
    text: str
    category: str
    score: float


class TriageResult(BaseModel):
    ticket_id: str
    category: CategoryType
    priority: PriorityType
    sla_target: str
    confidence: float
    escalate: bool
    reason: str
    suggested_reply: str
    evidence: list[str]
    decision_trace: list[str]
    suggested_tools: list[dict[str, Any]] = Field(default_factory=list)
    kb_articles: list[KnowledgeArticleOut] = Field(default_factory=list)


class TicketRecord(BaseModel):
    ticket: Ticket
    triage: TriageResult
    status: TicketStatus
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    resolved_at: str | None = None
    resolution_note: str | None = None


class ResolveTicketRequest(BaseModel):
    resolution_note: str = Field(default="Resolved by support specialist", max_length=1000)


class BatchTriageRequest(BaseModel):
    tickets: list[Ticket] = Field(min_length=1, max_length=50)
    threshold: float = Field(default=0.65, ge=0.1, le=0.99)


class ToolExecutionLog(BaseModel):
    tool_name: str
    arguments: dict[str, Any]
    result: dict[str, Any] | None = None
    error: str | None = None
    duration_ms: float
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
