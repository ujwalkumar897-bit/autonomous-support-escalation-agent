from app.database import Database
from app.models import Ticket, ToolExecutionLog, TriageResult
from app.store import SupportStore
from app.triage import triage


def test_sqlite_persistence_across_restarts(tmp_path):
    db_file = str(tmp_path / "test_triageops.db")

    db1 = Database(db_path=db_file)
    store1 = SupportStore(db1)
    ticket = Ticket(ticket_id="DB-101", subject="Account hacked", message="Unauthorized login detected")
    result = TriageResult.model_validate(triage(ticket))
    store1.save_triage("org_default", "agent", ticket, result)
    store1.log_tool(
        ToolExecutionLog(
            org_id="org_default",
            actor="agent",
            tool_name="lookup_order",
            arguments={"order_id": "ORD-1"},
            result={"ok": True},
            duration_ms=1.2,
        )
    )
    db1.close()

    db2 = Database(db_path=db_file)
    store2 = SupportStore(db2)
    tickets, total = store2.list_tickets("org_default")
    assert total == 1
    assert tickets[0].ticket.ticket_id == "DB-101"
    assert tickets[0].status == "escalated"

    resolved = store2.resolve_ticket("org_default", "agent", "DB-101", "Verified with user")
    assert resolved.status == "resolved"
    assert resolved.resolution_note == "Verified with user"

    logs = store2.list_tool_logs("org_default")
    assert len(logs) == 1
    assert logs[0].tool_name == "lookup_order"

    analytics = store2.analytics("org_default")
    assert analytics["total_tickets"] == 1
    assert analytics["resolved_tickets"] == 1
    assert analytics["tool_executions"] == 1
    db2.close()
