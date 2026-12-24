from app.models import Ticket
from app.triage import triage
from app.tools import ToolRegistry
import pytest

def test_security_ticket_escalates():
    result = triage(Ticket(ticket_id="T-1", subject="Account hacked", message="Unauthorized access detected"))
    assert result["category"] == "security"
    assert result["escalate"] is True
    assert result["priority"] == "critical"

def test_password_ticket_gets_account_category():
    result = triage(Ticket(ticket_id="T-2", subject="Password reset", message="My login link expired"))
    assert result["category"] == "account"

def test_tool_allowlist_and_validation():
    registry = ToolRegistry()
    assert registry.invoke("lookup_order", {"order_id": "ORD-123"})["status"] == "demo_only"
    with pytest.raises(ValueError): registry.invoke("shell", {"cmd": "whoami"})
