import json
from datetime import datetime, timedelta, timezone

from app.database import Database
from app.models import (
    AuditLogOut,
    OrganizationOut,
    OrganizationUpdate,
    Ticket,
    TicketEventOut,
    TicketRecord,
    TicketStatus,
    ToolExecutionLog,
    TriageResult,
    UserPublic,
)
from app.triage import SLA_MINUTES


class SupportStore:
    """Multi-tenant SQLite-backed store for tickets, escalations, audit logs, and analytics."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def _row_to_ticket_record(self, row) -> TicketRecord:
        now_iso = datetime.now(timezone.utc).isoformat()
        deadline = row["sla_deadline"]
        overdue = bool(
            deadline
            and row["status"] not in {"resolved", "closed"}
            and deadline < now_iso
        )
        return TicketRecord(
            ticket=Ticket.model_validate_json(row["ticket_json"]),
            org_id=row["org_id"],
            triage=TriageResult.model_validate_json(row["triage_json"]),
            status=row["status"],
            assigned_to=row["assigned_to"],
            team=row["team"],
            escalation_reason=row["escalation_reason"],
            escalation_severity=row["escalation_severity"],
            sla_deadline=deadline,
            overdue=overdue,
            internal_notes=row["internal_notes"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            resolved_at=row["resolved_at"],
            resolution_note=row["resolution_note"],
        )

    def log_audit(
        self,
        org_id: str,
        actor: str,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        details: dict | None = None,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._db.lock, self._db.conn:
            self._db.conn.execute(
                """
                INSERT INTO audit_logs (org_id, actor, action, resource_type, resource_id, details_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (org_id, actor, action, resource_type, resource_id, json.dumps(details or {}), now),
            )

    def list_audit_logs(self, org_id: str, limit: int = 50) -> list[AuditLogOut]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT * FROM audit_logs WHERE org_id = ? ORDER BY id DESC LIMIT ?",
                (org_id, limit),
            ).fetchall()
        return [
            AuditLogOut(
                id=r["id"],
                org_id=r["org_id"],
                actor=r["actor"],
                action=r["action"],
                resource_type=r["resource_type"],
                resource_id=r["resource_id"],
                details=json.loads(r["details_json"]),
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def save_triage(self, org_id: str, actor: str, ticket: Ticket, result: TriageResult) -> TicketRecord:
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        sla_mins = SLA_MINUTES.get(result.priority, 240)
        sla_deadline = (now_dt + timedelta(minutes=sla_mins)).isoformat()
        status: TicketStatus = "escalated" if result.escalate else "open"
        team = "security" if result.category == "security" else "compliance" if result.category == "compliance" else "tier2" if result.escalate else None
        esc_sev = "P1" if result.priority == "critical" else "P2" if result.priority == "high" else "P3"

        with self._db.lock, self._db.conn:
            existing = self._db.conn.execute(
                "SELECT 1 FROM tickets WHERE org_id = ? AND ticket_id = ?",
                (org_id, ticket.ticket_id),
            ).fetchone()
            if existing:
                raise ValueError(f"Ticket '{ticket.ticket_id}' already exists in organization")

            self._db.conn.execute(
                """
                INSERT INTO tickets (
                    ticket_id, org_id, ticket_json, triage_json, category, priority,
                    confidence, escalate, status, team, escalation_reason, escalation_severity,
                    sla_deadline, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ticket.ticket_id,
                    org_id,
                    ticket.model_dump_json(),
                    result.model_dump_json(),
                    result.category,
                    result.priority,
                    result.confidence,
                    1 if result.escalate else 0,
                    status,
                    team,
                    result.reason if result.escalate else None,
                    esc_sev if result.escalate else None,
                    sla_deadline,
                    now,
                    now,
                ),
            )
            self._db.conn.execute(
                """
                INSERT INTO ticket_events (org_id, ticket_id, actor, event_type, from_status, to_status, note, created_at)
                VALUES (?, ?, ?, 'triage', NULL, ?, ?, ?)
                """,
                (org_id, ticket.ticket_id, actor, status, result.reason, now),
            )
            row = self._db.conn.execute(
                "SELECT * FROM tickets WHERE ticket_id = ? AND org_id = ?",
                (ticket.ticket_id, org_id),
            ).fetchone()

        self.log_audit(org_id, actor, "ticket.triaged", "ticket", ticket.ticket_id, {"category": result.category, "escalate": result.escalate})
        return self._row_to_ticket_record(row)

    def get_ticket(self, org_id: str, ticket_id: str) -> TicketRecord:
        with self._db.lock:
            row = self._db.conn.execute(
                "SELECT * FROM tickets WHERE ticket_id = ? AND org_id = ?",
                (ticket_id, org_id),
            ).fetchone()
        if not row:
            raise KeyError(f"Ticket '{ticket_id}' not found")
        return self._row_to_ticket_record(row)

    def list_ticket_events(self, org_id: str, ticket_id: str) -> list[TicketEventOut]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT * FROM ticket_events WHERE org_id = ? AND ticket_id = ? ORDER BY id ASC",
                (org_id, ticket_id),
            ).fetchall()
        return [
            TicketEventOut(
                id=r["id"],
                ticket_id=r["ticket_id"],
                actor=r["actor"],
                event_type=r["event_type"],
                from_status=r["from_status"],
                to_status=r["to_status"],
                note=r["note"],
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def list_tickets(
        self,
        org_id: str,
        category: str | None = None,
        escalated: bool | None = None,
        status: str | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[TicketRecord], int]:
        where = "WHERE org_id = ?"
        params: list = [org_id]
        if category:
            where += " AND category = ?"
            params.append(category)
        if escalated is not None:
            where += " AND escalate = ?"
            params.append(1 if escalated else 0)
        if status:
            where += " AND status = ?"
            params.append(status)
        if search:
            where += " AND (ticket_id LIKE ? OR ticket_json LIKE ?)"
            like = f"%{search}%"
            params.extend([like, like])

        with self._db.lock:
            total = self._db.conn.execute(f"SELECT COUNT(*) FROM tickets {where}", params).fetchone()[0]
            rows = self._db.conn.execute(
                f"SELECT * FROM tickets {where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()

        return [self._row_to_ticket_record(r) for r in rows], total

    def assign_ticket(self, org_id: str, actor: str, ticket_id: str, assigned_to: str, team: str, note: str) -> TicketRecord:
        now = datetime.now(timezone.utc).isoformat()
        with self._db.lock, self._db.conn:
            row = self._db.conn.execute(
                "SELECT * FROM tickets WHERE ticket_id = ? AND org_id = ?",
                (ticket_id, org_id),
            ).fetchone()
            if not row:
                raise KeyError(f"Ticket '{ticket_id}' not found")
            prev_status = row["status"]
            new_status = "assigned" if prev_status in {"open", "escalated"} else prev_status
            self._db.conn.execute(
                "UPDATE tickets SET assigned_to = ?, team = ?, status = ?, updated_at = ? WHERE ticket_id = ? AND org_id = ?",
                (assigned_to, team, new_status, now, ticket_id, org_id),
            )
            self._db.conn.execute(
                """
                INSERT INTO ticket_events (org_id, ticket_id, actor, event_type, from_status, to_status, note, created_at)
                VALUES (?, ?, ?, 'assignment', ?, ?, ?, ?)
                """,
                (org_id, ticket_id, actor, prev_status, new_status, f"Assigned to {assigned_to} ({team}): {note}", now),
            )
            updated = self._db.conn.execute(
                "SELECT * FROM tickets WHERE ticket_id = ? AND org_id = ?",
                (ticket_id, org_id),
            ).fetchone()
        self.log_audit(org_id, actor, "ticket.assigned", "ticket", ticket_id, {"assigned_to": assigned_to, "team": team})
        return self._row_to_ticket_record(updated)

    def transition_status(self, org_id: str, actor: str, ticket_id: str, new_status: TicketStatus, note: str) -> TicketRecord:
        now = datetime.now(timezone.utc).isoformat()
        with self._db.lock, self._db.conn:
            row = self._db.conn.execute(
                "SELECT * FROM tickets WHERE ticket_id = ? AND org_id = ?",
                (ticket_id, org_id),
            ).fetchone()
            if not row:
                raise KeyError(f"Ticket '{ticket_id}' not found")
            prev_status = row["status"]
            resolved_at = now if new_status in {"resolved", "closed"} else row["resolved_at"]
            res_note = note if new_status in {"resolved", "closed"} and note else row["resolution_note"]
            self._db.conn.execute(
                "UPDATE tickets SET status = ?, updated_at = ?, resolved_at = ?, resolution_note = ? WHERE ticket_id = ? AND org_id = ?",
                (new_status, now, resolved_at, res_note, ticket_id, org_id),
            )
            self._db.conn.execute(
                """
                INSERT INTO ticket_events (org_id, ticket_id, actor, event_type, from_status, to_status, note, created_at)
                VALUES (?, ?, ?, 'status_transition', ?, ?, ?, ?)
                """,
                (org_id, ticket_id, actor, prev_status, new_status, note or f"Status changed to {new_status}", now),
            )
            updated = self._db.conn.execute(
                "SELECT * FROM tickets WHERE ticket_id = ? AND org_id = ?",
                (ticket_id, org_id),
            ).fetchone()
        self.log_audit(org_id, actor, "ticket.status_changed", "ticket", ticket_id, {"from": prev_status, "to": new_status})
        return self._row_to_ticket_record(updated)

    def resolve_ticket(self, org_id: str, actor: str, ticket_id: str, note: str) -> TicketRecord:
        return self.transition_status(org_id, actor, ticket_id, "resolved", note)

    def log_tool(self, entry: ToolExecutionLog) -> None:
        with self._db.lock, self._db.conn:
            self._db.conn.execute(
                """
                INSERT INTO tool_logs (org_id, actor, tool_name, arguments_json, result_json, error, duration_ms, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.org_id,
                    entry.actor,
                    entry.tool_name,
                    json.dumps(entry.arguments),
                    json.dumps(entry.result) if entry.result is not None else None,
                    entry.error,
                    entry.duration_ms,
                    entry.timestamp,
                ),
            )
        self.log_audit(entry.org_id, entry.actor, "tool.executed", "tool", entry.tool_name, {"error": entry.error})

    def list_tool_logs(self, org_id: str, limit: int = 25) -> list[ToolExecutionLog]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT * FROM tool_logs WHERE org_id = ? ORDER BY id DESC LIMIT ?",
                (org_id, limit),
            ).fetchall()
        return [
            ToolExecutionLog(
                org_id=r["org_id"],
                actor=r["actor"],
                tool_name=r["tool_name"],
                arguments=json.loads(r["arguments_json"]),
                result=json.loads(r["result_json"]) if r["result_json"] else None,
                error=r["error"],
                duration_ms=r["duration_ms"],
                timestamp=r["timestamp"],
            )
            for r in rows
        ]

    def analytics(self, org_id: str) -> dict:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT category, priority, confidence, escalate, status, sla_deadline FROM tickets WHERE org_id = ?",
                (org_id,),
            ).fetchall()
            tool_count = self._db.conn.execute(
                "SELECT COUNT(*) FROM tool_logs WHERE org_id = ?",
                (org_id,),
            ).fetchone()[0]

        total = len(rows)
        open_count = sum(1 for r in rows if r["status"] in {"open", "assigned", "in_progress", "waiting_for_customer"})
        escalated = sum(1 for r in rows if r["escalate"] == 1)
        resolved = sum(1 for r in rows if r["status"] in {"resolved", "closed"})
        critical = sum(1 for r in rows if r["priority"] == "critical")
        sla_breaches = sum(
            1
            for r in rows
            if r["sla_deadline"] and r["status"] not in {"resolved", "closed"} and r["sla_deadline"] < now_iso
        )
        avg_conf = round(sum(r["confidence"] for r in rows) / total, 2) if total else 0.0

        by_category: dict[str, int] = {}
        by_priority: dict[str, int] = {}
        for r in rows:
            by_category[r["category"]] = by_category.get(r["category"], 0) + 1
            by_priority[r["priority"]] = by_priority.get(r["priority"], 0) + 1

        return {
            "org_id": org_id,
            "total_tickets": total,
            "open_tickets": open_count,
            "escalated_tickets": escalated,
            "resolved_tickets": resolved,
            "critical_tickets": critical,
            "sla_breaches": sla_breaches,
            "escalation_rate": round((escalated / total) * 100, 1) if total else 0.0,
            "resolution_rate": round((resolved / total) * 100, 1) if total else 0.0,
            "avg_confidence": avg_conf,
            "tool_executions": tool_count,
            "by_category": by_category,
            "by_priority": by_priority,
        }

    def get_organization(self, org_id: str) -> OrganizationOut:
        with self._db.lock:
            row = self._db.conn.execute("SELECT * FROM organizations WHERE org_id = ?", (org_id,)).fetchone()
        if not row:
            raise KeyError(f"Organization '{org_id}' not found")
        return OrganizationOut(
            org_id=row["org_id"],
            name=row["name"],
            plan=row["plan"],
            escalation_threshold=row["escalation_threshold"],
            auto_assign_enabled=bool(row["auto_assign_enabled"]),
            created_at=row["created_at"],
        )

    def update_organization(self, org_id: str, actor: str, req: OrganizationUpdate) -> OrganizationOut:
        current = self.get_organization(org_id)
        new_name = req.name if req.name is not None else current.name
        new_thresh = req.escalation_threshold if req.escalation_threshold is not None else current.escalation_threshold
        new_auto = req.auto_assign_enabled if req.auto_assign_enabled is not None else current.auto_assign_enabled
        with self._db.lock, self._db.conn:
            self._db.conn.execute(
                "UPDATE organizations SET name = ?, escalation_threshold = ?, auto_assign_enabled = ? WHERE org_id = ?",
                (new_name, new_thresh, 1 if new_auto else 0, org_id),
            )
        self.log_audit(org_id, actor, "organization.updated", "organization", org_id, {"name": new_name, "threshold": new_thresh})
        return self.get_organization(org_id)

    def list_users(self, org_id: str) -> list[UserPublic]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT username, org_id, full_name, role, is_active FROM users WHERE org_id = ? ORDER BY created_at ASC",
                (org_id,),
            ).fetchall()
        return [
            UserPublic(
                username=r["username"],
                org_id=r["org_id"],
                full_name=r["full_name"],
                role=r["role"],
                is_active=bool(r["is_active"]),
            )
            for r in rows
        ]

    def update_user_role(self, org_id: str, actor: str, username: str, role: str, is_active: bool | None) -> UserPublic:
        with self._db.lock, self._db.conn:
            row = self._db.conn.execute(
                "SELECT username, org_id, full_name, role, is_active FROM users WHERE username = ? AND org_id = ?",
                (username, org_id),
            ).fetchone()
            if not row:
                raise KeyError(f"User '{username}' not found in organization")
            new_active = (1 if is_active else 0) if is_active is not None else row["is_active"]
            self._db.conn.execute(
                "UPDATE users SET role = ?, is_active = ? WHERE username = ? AND org_id = ?",
                (role, new_active, username, org_id),
            )
        self.log_audit(org_id, actor, "user.role_updated", "user", username, {"role": role, "is_active": bool(new_active)})
        return UserPublic(
            username=username,
            org_id=org_id,
            full_name=row["full_name"],
            role=role,  # type: ignore[arg-type]
            is_active=bool(new_active),
        )

    def clear(self) -> None:
        with self._db.lock, self._db.conn:
            self._db.conn.execute("DELETE FROM ticket_events")
            self._db.conn.execute("DELETE FROM tickets")
            self._db.conn.execute("DELETE FROM tool_logs")
            self._db.conn.execute("DELETE FROM audit_logs")
