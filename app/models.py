from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

CategoryType = Literal["security", "compliance", "technical", "billing", "account", "general"]
PriorityType = Literal["critical", "high", "normal", "low"]
TierType = Literal["standard", "premium", "enterprise"]
RoleType = Literal["admin", "agent", "viewer"]
TicketStatus = Literal[
    "open",
    "escalated",
    "assigned",
    "in_progress",
    "waiting_for_customer",
    "resolved",
    "closed",
]


class OrganizationOut(BaseModel):
    org_id: str
    name: str
    plan: str
    escalation_threshold: float
    auto_assign_enabled: bool
    created_at: str


class OrganizationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    escalation_threshold: float | None = Field(default=None, ge=0.1, le=0.99)
    auto_assign_enabled: bool | None = None


class UserPublic(BaseModel):
    username: str
    org_id: str
    full_name: str
    role: RoleType
    is_active: bool = True


class UserRoleUpdate(BaseModel):
    role: RoleType
    is_active: bool | None = None


class Ticket(BaseModel):
    ticket_id: str = Field(min_length=1, max_length=80)
    subject: str = Field(min_length=1, max_length=240)
    message: str = Field(min_length=1, max_length=10000)
    customer_tier: TierType = "standard"


class KnowledgeArticleOut(BaseModel):
    id: str
    org_id: str = "system"
    title: str
    text: str
    category: str
    score: float = 1.0


class KnowledgeArticleCreate(BaseModel):
    id: str = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    title: str = Field(min_length=3, max_length=160)
    text: str = Field(min_length=10, max_length=4000)
    category: CategoryType


class KnowledgeArticleUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=160)
    text: str | None = Field(default=None, min_length=10, max_length=4000)
    category: CategoryType | None = None


class TriageResult(BaseModel):
    ticket_id: str
    category: CategoryType
    priority: PriorityType
    sla_target: str
    confidence: float
    confidence_note: str = "Heuristic signal score (not calibrated probability)"
    escalate: bool
    reason: str
    suggested_reply: str
    evidence: list[str]
    decision_trace: list[str]
    suggested_tools: list[dict[str, Any]] = Field(default_factory=list)
    kb_articles: list[KnowledgeArticleOut] = Field(default_factory=list)
    ai_provider: str = "deterministic"
    ai_model: str = "rule-engine-v2"
    ai_latency_ms: float = 0.0
    duplicate_of: str | None = None


class TicketEventOut(BaseModel):
    id: int
    ticket_id: str
    actor: str
    event_type: str
    from_status: str | None = None
    to_status: str | None = None
    note: str | None = None
    created_at: str


class TicketRecord(BaseModel):
    ticket: Ticket
    org_id: str
    triage: TriageResult
    status: TicketStatus
    assigned_to: str | None = None
    team: str | None = None
    escalation_reason: str | None = None
    escalation_severity: str | None = None
    sla_deadline: str | None = None
    overdue: bool = False
    internal_notes: str | None = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str | None = None
    resolved_at: str | None = None
    resolution_note: str | None = None


class AssignTicketRequest(BaseModel):
    assigned_to: str = Field(min_length=2, max_length=60)
    team: str = Field(default="tier2", max_length=40)
    note: str = Field(default="Assigned to specialist", max_length=500)


class StatusTransitionRequest(BaseModel):
    status: TicketStatus
    note: str = Field(default="", max_length=1000)


class ResolveTicketRequest(BaseModel):
    resolution_note: str = Field(default="Resolved by support specialist", max_length=1000)


class BatchTriageRequest(BaseModel):
    tickets: list[Ticket] = Field(min_length=1, max_length=50)
    threshold: float = Field(default=0.65, ge=0.1, le=0.99)


class ToolExecutionLog(BaseModel):
    org_id: str = "org_default"
    actor: str = "system"
    tool_name: str
    arguments: dict[str, Any]
    result: dict[str, Any] | None = None
    error: str | None = None
    duration_ms: float
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class AuditLogOut(BaseModel):
    id: int
    org_id: str
    actor: str
    action: str
    resource_type: str
    resource_id: str | None = None
    details: dict[str, Any]
    created_at: str
