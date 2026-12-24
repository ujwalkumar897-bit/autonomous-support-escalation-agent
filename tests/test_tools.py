import pytest
from pydantic import ValidationError

from app.tools import ToolRegistry


def test_tool_allowlist_and_validation():
    registry = ToolRegistry()
    assert registry.invoke("lookup_order", {"order_id": "ORD-123"})["status"] == "demo_only"
    with pytest.raises(ValueError):
        registry.invoke("shell", {"cmd": "whoami"})


def test_all_allowlisted_tools_succeed_with_valid_args():
    registry = ToolRegistry()
    assert registry.invoke("check_service_status", {"service_name": "api"})["status"] == "degraded_performance"
    assert registry.invoke("verify_account_status", {"account_email": "alice@example.com"})["mfa_enabled"] is True
    esc = registry.invoke(
        "create_escalation_ticket",
        {"ticket_id": "T-99", "team": "security", "severity": "P1", "summary": "Account takeover"},
    )
    assert esc["escalation_id"] == "ESC-T-99"
    rfd = registry.invoke(
        "draft_refund_request",
        {"order_id": "ORD-55", "amount_usd": 25.0, "reason": "Duplicate billing"},
    )
    assert rfd["requires_human_approval"] is True


def test_tool_rejects_invalid_arguments():
    registry = ToolRegistry()
    with pytest.raises(ValidationError):
        registry.invoke("lookup_order", {"order_id": "bad id with spaces!"})
    with pytest.raises(ValidationError):
        registry.invoke("draft_refund_request", {"order_id": "ORD-1", "amount_usd": -10, "reason": "Invalid"})
