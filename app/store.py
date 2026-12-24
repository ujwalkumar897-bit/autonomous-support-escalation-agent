import json
import os
import sqlite3
from datetime import datetime, timezone
from threading import Lock
from app.models import Ticket, TicketRecord, TriageResult, ToolExecutionLog


class SupportStore:
    """Thread-safe SQLite-backed store for triaged tickets and tool audit logs."""

    def __init__(self, db_path: str | None = None) -> None:
        self._lock = Lock()
        self._db_path = db_path or os.getenv("TRIAGEOPS_DB_PATH", "triageops.db")
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tickets (
                    ticket_id TEXT PRIMARY KEY,
                    ticket_json TEXT NOT NULL,
                    triage_json TEXT NOT NULL,
                    category TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    escalate INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    resolved_at TEXT,
                    resolution_note TEXT
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tool_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tool_name TEXT NOT NULL,
                    arguments_json TEXT NOT NULL,
                    result_json TEXT,
                    error TEXT,
                    duration_ms REAL NOT NULL,
                    timestamp TEXT NOT NULL
                )
                """
            )

    def save_triage(self, ticket: Ticket, result: TriageResult) -> TicketRecord:
        status = "escalated" if result.escalate else "open"
        record = TicketRecord(ticket=ticket, triage=result, status=status)
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO tickets (
                    ticket_id, ticket_json, triage_json, category, priority,
                    confidence, escalate, status, created_at, resolved_at, resolution_note
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ticket.ticket_id,
                    ticket.model_dump_json(),
                    result.model_dump_json(),
                    result.category,
                    result.priority,
                    result.confidence,
                    1 if result.escalate else 0,
                    status,
                    record.created_at,
                    None,
                    None,
                ),
            )
        return record

    def list_tickets(
        self,
        category: str | None = None,
        escalated: bool | None = None,
        status: str | None = None,
    ) -> list[TicketRecord]:
        query = "SELECT * FROM tickets WHERE 1=1"
        params: list = []
        if category:
            query += " AND category = ?"
            params.append(category)
        if escalated is not None:
            query += " AND escalate = ?"
            params.append(1 if escalated else 0)
        if status:
            query += " AND status = ?"
            params.append(status)
        query += " ORDER BY created_at DESC"

        with self._lock:
            rows = self._conn.execute(query, params).fetchall()

        return [
            TicketRecord(
                ticket=Ticket.model_validate_json(row["ticket_json"]),
                triage=TriageResult.model_validate_json(row["triage_json"]),
                status=row["status"],
                created_at=row["created_at"],
                resolved_at=row["resolved_at"],
                resolution_note=row["resolution_note"],
            )
            for row in rows
        ]

    def resolve_ticket(self, ticket_id: str, note: str) -> TicketRecord:
        resolved_at = datetime.now(timezone.utc).isoformat()
        with self._lock, self._conn:
            row = self._conn.execute("SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)).fetchone()
            if not row:
                raise KeyError(f"Ticket '{ticket_id}' not found")
            self._conn.execute(
                "UPDATE tickets SET status = 'resolved', resolved_at = ?, resolution_note = ? WHERE ticket_id = ?",
                (resolved_at, note, ticket_id),
            )
            updated = self._conn.execute("SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)).fetchone()

        return TicketRecord(
            ticket=Ticket.model_validate_json(updated["ticket_json"]),
            triage=TriageResult.model_validate_json(updated["triage_json"]),
            status=updated["status"],
            created_at=updated["created_at"],
            resolved_at=updated["resolved_at"],
            resolution_note=updated["resolution_note"],
        )

    def log_tool(self, entry: ToolExecutionLog) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO tool_logs (tool_name, arguments_json, result_json, error, duration_ms, timestamp)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.tool_name,
                    json.dumps(entry.arguments),
                    json.dumps(entry.result) if entry.result is not None else None,
                    entry.error,
                    entry.duration_ms,
                    entry.timestamp,
                ),
            )

    def list_tool_logs(self, limit: int = 25) -> list[ToolExecutionLog]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM tool_logs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()

        return [
            ToolExecutionLog(
                tool_name=row["tool_name"],
                arguments=json.loads(row["arguments_json"]),
                result=json.loads(row["result_json"]) if row["result_json"] else None,
                error=row["error"],
                duration_ms=row["duration_ms"],
                timestamp=row["timestamp"],
            )
            for row in rows
        ]

    def analytics(self) -> dict:
        with self._lock:
            rows = self._conn.execute("SELECT category, priority, confidence, escalate, status FROM tickets").fetchall()
            tool_count = self._conn.execute("SELECT COUNT(*) FROM tool_logs").fetchone()[0]

        total = len(rows)
        escalated = sum(1 for r in rows if r["escalate"] == 1)
        resolved = sum(1 for r in rows if r["status"] == "resolved")
        critical = sum(1 for r in rows if r["priority"] == "critical")
        avg_conf = round(sum(r["confidence"] for r in rows) / total, 2) if total else 0.0

        by_category: dict[str, int] = {}
        by_priority: dict[str, int] = {}
        for r in rows:
            by_category[r["category"]] = by_category.get(r["category"], 0) + 1
            by_priority[r["priority"]] = by_priority.get(r["priority"], 0) + 1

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
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM tickets")
            self._conn.execute("DELETE FROM tool_logs")
