from threading import Lock
from datetime import datetime, timezone
from app.models import Ticket, TicketRecord, TriageResult, ToolExecutionLog


class SupportStore:
    """Thread-safe in-memory store for triaged tickets and tool audit logs."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._tickets: dict[str, TicketRecord] = {}
        self._tool_logs: list[ToolExecutionLog] = []

    def save_triage(self, ticket: Ticket, result: TriageResult) -> TicketRecord:
        status = "escalated" if result.escalate else "open"
        record = TicketRecord(ticket=ticket, triage=result, status=status)
        with self._lock:
            self._tickets[ticket.ticket_id] = record
        return record

    def list_tickets(
        self,
        category: str | None = None,
        escalated: bool | None = None,
        status: str | None = None,
    ) -> list[TicketRecord]:
        with self._lock:
            items = list(self._tickets.values())
        if category:
            items = [r for r in items if r.triage.category == category]
        if escalated is not None:
            items = [r for r in items if r.triage.escalate is escalated]
        if status:
            items = [r for r in items if r.status == status]
        return sorted(items, key=lambda r: r.created_at, reverse=True)

    def resolve_ticket(self, ticket_id: str, note: str) -> TicketRecord:
        with self._lock:
            if ticket_id not in self._tickets:
                raise KeyError(f"Ticket '{ticket_id}' not found")
            rec = self._tickets[ticket_id]
            rec.status = "resolved"
            rec.resolved_at = datetime.now(timezone.utc).isoformat()
            rec.resolution_note = note
            return rec

    def log_tool(self, entry: ToolExecutionLog) -> None:
        with self._lock:
            self._tool_logs.insert(0, entry)
            self._tool_logs = self._tool_logs[:100]

    def list_tool_logs(self, limit: int = 25) -> list[ToolExecutionLog]:
        with self._lock:
            return list(self._tool_logs[:limit])

    def analytics(self) -> dict:
        with self._lock:
            records = list(self._tickets.values())
            tool_count = len(self._tool_logs)

        total = len(records)
        escalated = sum(1 for r in records if r.triage.escalate)
        resolved = sum(1 for r in records if r.status == "resolved")
        critical = sum(1 for r in records if r.triage.priority == "critical")
        avg_conf = round(sum(r.triage.confidence for r in records) / total, 2) if total else 0.0

        by_category: dict[str, int] = {}
        by_priority: dict[str, int] = {}
        for r in records:
            by_category[r.triage.category] = by_category.get(r.triage.category, 0) + 1
            by_priority[r.triage.priority] = by_priority.get(r.triage.priority, 0) + 1

        return {
            "total_tickets": total,
            "escalated_tickets": escalated,
            "resolved_tickets": resolved,
            "critical_tickets": critical,
            "escalation_rate": round((escalated / total) * 100, 1) if total else 0.0,
            "avg_confidence": avg_conf,
            "tool_executions": tool_count,
            "by_category": by_category,
            "by_priority": by_priority,
        }

    def clear(self) -> None:
        with self._lock:
            self._tickets.clear()
            self._tool_logs.clear()
