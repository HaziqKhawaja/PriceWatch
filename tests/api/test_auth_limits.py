import pytest
from fastapi.testclient import TestClient

from app.config import get_settings

REGISTER = "/api/v1/auth/register"
LOGIN = "/api/v1/auth/login"


def login(client: TestClient, email: str, password: str = "wrong-password"):
    return client.post(LOGIN, data={"username": email, "password": password})


def test_sixth_failed_login_for_email_is_limited(client: TestClient, user):
    for _ in range(5):
        assert login(client, "user@example.com").status_code == 401
    resp = login(client, " User@Example.com ")
    assert resp.status_code == 429
    assert resp.json()["detail"] == "Too many login attempts. Try again in 15 minutes."
    assert int(resp.headers["Retry-After"]) > 0
    # Even the right password is refused while limited.
    assert login(client, "user@example.com", "user-password").status_code == 429


def test_success_resets_failure_count(client: TestClient, user):
    for _ in range(4):
        assert login(client, "user@example.com").status_code == 401
    assert login(client, "user@example.com", "user-password").status_code == 200
    for _ in range(5):
        assert login(client, "user@example.com").status_code == 401
    assert login(client, "user@example.com").status_code == 429


def test_ip_limit_across_emails(client: TestClient):
    for i in range(20):
        assert login(client, f"u{i}@example.com").status_code == 401
    resp = login(client, "u21@example.com")
    assert resp.status_code == 429
    assert "Too many login attempts" in resp.json()["detail"]


def test_sixth_register_from_ip_is_limited(client: TestClient):
    for i in range(5):
        r = client.post(REGISTER, json={"email": f"n{i}@example.com", "password": "password123"})
        assert r.status_code == 201
    resp = client.post(REGISTER, json={"email": "n9@example.com", "password": "password123"})
    assert resp.status_code == 429
    assert resp.json()["detail"] == "Too many sign-up attempts. Try again in 60 minutes."
    assert resp.headers["Retry-After"]


@pytest.fixture
def registration_closed(monkeypatch):
    monkeypatch.setenv("REGISTRATION_ENABLED", "false")
    get_settings.cache_clear()
    yield
    monkeypatch.delenv("REGISTRATION_ENABLED")
    get_settings.cache_clear()


def test_registration_closed_not_counted(client: TestClient, registration_closed):
    from app.services.auth_limits import register_ip_attempts

    for _ in range(7):
        resp = client.post(REGISTER, json={"email": "c@example.com", "password": "password123"})
        assert resp.status_code == 403
        assert resp.json()["detail"] == "Registration is closed"
    assert register_ip_attempts.retry_after("testclient") is None
    assert register_ip_attempts._hits == {}


def test_docs_available_in_development(client: TestClient):
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200
