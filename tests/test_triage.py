from app.models import Ticket
from app.triage import triage


def test_security_ticket_escalates():
    result = triage(Ticket(ticket_id="T-1", subject="Account hacked", message="Unauthorized access detected"))
    assert result["category"] == "security"
    assert result["escalate"] is True
    assert result["priority"] == "critical"
    assert result["sla_target"] == "P1 - 15m"
    assert "hacked" in result["evidence"]


def test_password_ticket_gets_account_category():
    result = triage(Ticket(ticket_id="T-2", subject="Password reset", message="My login link expired"))
    assert result["category"] == "account"
    assert result["escalate"] is False
    assert result["priority"] == "normal"


def test_enterprise_tier_always_escalates_and_boosts_confidence():
    result = triage(
        Ticket(
            ticket_id="T-3",
            subject="Invoice question",
            message="Please send my billing invoice",
            customer_tier="enterprise",
        )
    )
    assert result["category"] == "billing"
    assert result["escalate"] is True
    assert result["reason"] == "Enterprise-tier review"


def test_low_confidence_ambiguous_ticket_escalates():
    result = triage(
        Ticket(ticket_id="T-4", subject="Hello", message="Just checking on something general"),
        threshold=0.65,
    )
    assert result["category"] == "general"
    assert result["escalate"] is True
    assert result["reason"] == "Low classification confidence"


def test_urgency_elevates_priority_and_suggests_order_tool():
    result = triage(
        Ticket(
            ticket_id="T-5",
            subject="Urgent refund for ORD-9001",
            message="Duplicate charge on invoice, please fix ASAP!",
        )
    )
    assert result["category"] == "billing"
    assert result["priority"] == "high"
    assert any(t["name"] == "lookup_order" and t["arguments"]["order_id"] == "ORD-9001" for t in result["suggested_tools"])
