from fastapi.testclient import TestClient

from app.deps import store
from app.main import app

client = TestClient(app)


def setup_function():
    store.clear()


def _auth_header(username: str, password: str) -> dict[str, str]:
    res = client.post("/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health_and_ui_served():
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    ui = client.get("/")
    assert ui.status_code == 200
    assert "TriageOps AI" in ui.text


def test_unauthenticated_requests_rejected():
    assert client.get("/tickets").status_code == 401
    assert client.post("/tickets/triage", json={"ticket_id": "1", "subject": "a", "message": "b"}).status_code == 401


def test_rbac_viewer_cannot_mutate():
    viewer_headers = _auth_header("viewer", "viewer123")
    assert client.get("/tickets", headers=viewer_headers).status_code == 200
    assert client.get("/analytics", headers=viewer_headers).status_code == 200
    assert client.get("/users", headers=viewer_headers).status_code == 403

    res_triage = client.post(
        "/tickets/triage",
        headers=viewer_headers,
        json={"ticket_id": "T-V1", "subject": "Help", "message": "Password reset"},
    )
    assert res_triage.status_code == 403

    res_tool = client.post("/tools/lookup_order", headers=viewer_headers, json={"order_id": "ORD-123"})
    assert res_tool.status_code == 403


def test_triage_lifecycle_assign_transition_and_resolution():
    agent_headers = _auth_header("agent", "agent123")
    res = client.post(
        "/tickets/triage",
        headers=agent_headers,
        json={
            "ticket_id": "T-API-1",
            "subject": "Account hacked",
            "message": "Unauthorized login detected",
            "customer_tier": "standard",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["escalate"] is True
    assert body["category"] == "security"

    # Duplicate ticket ID rejected with 409
    dup = client.post(
        "/tickets/triage",
        headers=agent_headers,
        json={"ticket_id": "T-API-1", "subject": "Dup", "message": "Dup"},
    )
    assert dup.status_code == 409

    # Assign ticket
    assigned = client.patch(
        "/tickets/T-API-1/assign",
        headers=agent_headers,
        json={"assigned_to": "agent", "team": "security", "note": "Investigating"},
    )
    assert assigned.status_code == 200
    assert assigned.json()["ticket"]["status"] == "assigned"

    # Transition status
    in_prog = client.patch(
        "/tickets/T-API-1/status",
        headers=agent_headers,
        json={"status": "in_progress", "note": "Rotating keys"},
    )
    assert in_prog.status_code == 200
    assert in_prog.json()["ticket"]["status"] == "in_progress"

    # Resolve
    resolved = client.patch(
        "/tickets/T-API-1/resolve",
        headers=agent_headers,
        json={"resolution_note": "Rotated keys"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["ticket"]["status"] == "resolved"

    # Detail endpoint includes events
    detail = client.get("/tickets/T-API-1", headers=agent_headers)
    assert detail.status_code == 200
    assert len(detail.json()["events"]) == 4


def test_batch_triage_and_analytics():
    admin_headers = _auth_header("admin", "admin123")
    res = client.post(
        "/tickets/triage/batch",
        headers=admin_headers,
        json={
            "tickets": [
                {"ticket_id": "B-1", "subject": "Password reset", "message": "Login link expired"},
                {"ticket_id": "B-2", "subject": "GDPR erasure", "message": "Delete my personal data under GDPR"},
            ]
        },
    )
    assert res.status_code == 200
    assert res.json()["count"] == 2

    analytics = client.get("/analytics", headers=admin_headers).json()
    assert analytics["summary"]["total_tickets"] == 2
    assert analytics["summary"]["escalated_tickets"] == 1
    assert analytics["evaluation"]["dataset_size"] >= 8


def test_tools_knowledge_admin_and_logout_revocation():
    admin_headers = _auth_header("admin", "admin123")
    tools_res = client.get("/tools", headers=admin_headers)
    assert tools_res.status_code == 200
    assert len(tools_res.json()["tools"]) == 5

    exec_res = client.post(
        "/tools/lookup_order",
        headers={**admin_headers, "Idempotency-Key": "idem-1"},
        json={"order_id": "ORD-777"},
    )
    assert exec_res.status_code == 200
    assert exec_res.json()["result"]["order_id"] == "ORD-777"

    replay_res = client.post(
        "/tools/lookup_order",
        headers={**admin_headers, "Idempotency-Key": "idem-1"},
        json={"order_id": "ORD-777"},
    )
    assert replay_res.status_code == 200
    assert replay_res.json()["result"]["idempotent_replay"] is True

    # KB CRUD
    kb_create = client.post(
        "/knowledge",
        headers=admin_headers,
        json={"id": "KB-999", "title": "Custom SLA", "text": "Enterprise SLA is 15 minutes.", "category": "general"},
    )
    assert kb_create.status_code == 201
    assert client.delete("/knowledge/KB-999", headers=admin_headers).status_code == 200

    # Org & User admin
    assert client.get("/organization", headers=admin_headers).status_code == 200
    assert client.get("/users", headers=admin_headers).status_code == 200
    assert client.get("/audit-logs", headers=admin_headers).status_code == 200

    logout_res = client.post("/auth/logout", headers=admin_headers)
    assert logout_res.status_code == 200
    assert client.get("/auth/me", headers=admin_headers).status_code == 401
