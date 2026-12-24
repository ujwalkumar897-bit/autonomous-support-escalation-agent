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
