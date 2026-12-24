from fastapi.testclient import TestClient

from app.deps import store
from app.main import app

client = TestClient(app)


def setup_function():
    store.clear()


def _login(username: str, password: str) -> dict[str, str]:
    res = client.post("/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_cross_organization_isolation():
    acme_headers = _login("admin", "admin123")
    beta_headers = _login("beta_admin", "beta123")

    # Acme creates a ticket
    res = client.post(
        "/tickets/triage",
        headers=acme_headers,
        json={"ticket_id": "ACME-1", "subject": "Account hacked", "message": "Unauthorized login"},
    )
    assert res.status_code == 200

    # Beta cannot see Acme's ticket in list, detail, assign, or resolve
    beta_list = client.get("/tickets", headers=beta_headers).json()["tickets"]
    assert len(beta_list) == 0

    assert client.get("/tickets/ACME-1", headers=beta_headers).status_code == 404
    assert (
        client.patch(
            "/tickets/ACME-1/resolve",
            headers=beta_headers,
            json={"resolution_note": "Cross-tenant attempt"},
        ).status_code
        == 404
    )

    # Beta analytics only reflects Beta's data
    beta_analytics = client.get("/analytics", headers=beta_headers).json()["summary"]
    assert beta_analytics["total_tickets"] == 0


def test_tenant_scoped_ticket_ids_and_idempotency_mismatch():
    acme_headers = _login("admin", "admin123")
    beta_headers = _login("beta_admin", "beta123")

    # Both orgs can independently use the same ticket_id
    r1 = client.post(
        "/tickets/triage",
        headers=acme_headers,
        json={"ticket_id": "SHARED-1", "subject": "Password reset", "message": "Login link expired"},
    )
    r2 = client.post(
        "/tickets/triage",
        headers=beta_headers,
        json={"ticket_id": "SHARED-1", "subject": "Account hacked", "message": "Unauthorized login"},
    )
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert client.get("/tickets/SHARED-1", headers=acme_headers).json()["ticket"]["triage"]["category"] == "account"
    assert client.get("/tickets/SHARED-1", headers=beta_headers).json()["ticket"]["triage"]["category"] == "security"

    # Idempotency key reuse with different payload is rejected
    ok = client.post(
        "/tools/lookup_order",
        headers={**acme_headers, "Idempotency-Key": "idem-mismatch"},
        json={"order_id": "ORD-100"},
    )
    assert ok.status_code == 200
    mismatch = client.post(
        "/tools/lookup_order",
        headers={**acme_headers, "Idempotency-Key": "idem-mismatch"},
        json={"order_id": "ORD-200"},
    )
    assert mismatch.status_code == 400


def test_invitation_onboarding_and_deactivated_user_rejected():
    import uuid

    uname = f"invited_{uuid.uuid4().hex[:8]}"
    acme_headers = _login("admin", "admin123")
    inv_res = client.post("/invitations", headers=acme_headers, json={"role": "agent", "expires_hours": 24})
    assert inv_res.status_code == 201
    token = inv_res.json()["invitation"]["token"]

    reg_res = client.post(
        "/auth/register",
        json={
            "username": uname,
            "full_name": "Invited Agent",
            "password": "strongPassword1",
            "invitation_token": token,
        },
    )
    assert reg_res.status_code == 201
    user_jwt = reg_res.json()["access_token"]
    user_headers = {"Authorization": f"Bearer {user_jwt}"}
    assert client.get("/auth/me", headers=user_headers).json()["org_id"] == "org_default"

    # Reusing the same invitation token fails
    reuse_res = client.post(
        "/auth/register",
        json={
            "username": "invited_agent_2",
            "full_name": "Invited Agent 2",
            "password": "strongPassword2",
            "invitation_token": token,
        },
    )
    assert reuse_res.status_code == 400

    # Deactivating the user immediately revokes access even with valid JWT
    deact = client.patch(
        f"/users/{uname}",
        headers=acme_headers,
        json={"role": "agent", "is_active": False},
    )
    assert deact.status_code == 200
    assert client.get("/auth/me", headers=user_headers).status_code == 401
