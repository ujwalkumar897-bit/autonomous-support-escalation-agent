from fastapi.testclient import TestClient
from app.main import app, store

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

    res_triage = client.post(
        "/tickets/triage",
        headers=viewer_headers,
        json={"ticket_id": "T-V1", "subject": "Help", "message": "Password reset"},
    )
    assert res_triage.status_code == 403

    res_tool = client.post("/tools/lookup_order", headers=viewer_headers, json={"order_id": "ORD-123"})
    assert res_tool.status_code == 403


def test_triage_lifecycle_and_resolution():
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

    queue = client.get("/tickets?status=escalated", headers=agent_headers).json()["tickets"]
    assert len(queue) == 1
    assert queue[0]["ticket"]["ticket_id"] == "T-API-1"

    resolved = client.patch(
        "/tickets/T-API-1/resolve",
        headers=agent_headers,
        json={"resolution_note": "Rotated keys"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["ticket"]["status"] == "resolved"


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

    analytics = client.get("/analytics", headers=admin_headers).json()["summary"]
    assert analytics["total_tickets"] == 2
    assert analytics["escalated_tickets"] == 1


def test_tools_knowledge_and_logout_revocation():
    agent_headers = _auth_header("agent", "agent123")
    tools_res = client.get("/tools", headers=agent_headers)
    assert tools_res.status_code == 200
    assert len(tools_res.json()["tools"]) == 5

    exec_res = client.post("/tools/lookup_order", headers=agent_headers, json={"order_id": "ORD-777"})
    assert exec_res.status_code == 200
    assert exec_res.json()["result"]["order_id"] == "ORD-777"

    bad_res = client.post("/tools/not_allowed", headers=agent_headers, json={})
    assert bad_res.status_code == 400

    kb_res = client.get("/knowledge?q=refund", headers=agent_headers)
    assert kb_res.status_code == 200
    assert len(kb_res.json()["articles"]) >= 1

    logout_res = client.post("/auth/logout", headers=agent_headers)
    assert logout_res.status_code == 200
    assert client.get("/auth/me", headers=agent_headers).status_code == 401
