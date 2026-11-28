from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.config import get_settings
from app.models import Notification, Product, Retailer, User, Watch
from app.services import mailer, tokens
from app.services.auth import ALGORITHM

REGISTER = "/api/v1/auth/register"
SEND = "/api/v1/auth/verify-email/send"
CONFIRM = "/api/v1/auth/verify-email"
UNSUB = "/api/v1/email/unsubscribe"
ME = "/api/v1/auth/me"
CSRF = {"X-CSRF-Token": "c"}


@pytest.fixture
def outbox(monkeypatch):
    sent: list = []
    monkeypatch.setattr(mailer, "send_email", lambda *a, **k: sent.append((a, k)))
    return sent


@pytest.fixture
def cookie_client(client, user_token):
    client.cookies.set("pw_access", user_token, path="/api")
    client.cookies.set("pw_csrf", "c")
    return client


@pytest.fixture
def watch(db_session, user):
    r = Retailer(name="R", domain="r.mock", scraper_key="shopalpha", active=True)
    db_session.add(r)
    db_session.flush()
    p = Product(retailer_id=r.id, url="http://r.mock/1", title="Widget")
    db_session.add(p)
    db_session.flush()
    w = Watch(user_id=user.id, product_id=p.id, notify_by_email=True)
    db_session.add(w)
    db_session.flush()
    return w


# --- /me and register -------------------------------------------------------


def test_me_reports_flags(client, auth_headers):
    body = client.get(ME, headers=auth_headers).json()
    assert body["email_verified"] is False
    assert body["email_alerts_available"] is False


def test_me_reports_available_and_verified(client, auth_headers, email_on, user, db_session):
    user.email_verified_at = datetime.now(UTC)
    db_session.flush()
    body = client.get(ME, headers=auth_headers).json()
    assert body["email_verified"] is True
    assert body["email_alerts_available"] is True


def test_register_does_not_send_when_disabled(client, outbox):
    r = client.post(REGISTER, json={"email": "a@example.com", "password": "password123"})
    assert r.status_code == 201
    assert r.json()["email_verified"] is False and outbox == []


def test_register_sends_verification_when_enabled(client, email_on, fake_smtp):
    r = client.post(REGISTER, json={"email": "a@example.com", "password": "password123"})
    assert r.status_code == 201
    msg = fake_smtp.log[0].messages[0]
    assert msg["To"] == "a@example.com"
    assert msg["Subject"] == "Verify your email for PriceWatch"


def test_register_survives_send_failure_and_counts_toward_limit(client, email_on, fake_smtp):
    fake_smtp.fail_on = "connect"
    r = client.post(REGISTER, json={"email": "a@example.com", "password": "password123"})
    assert r.status_code == 201
    user_id = r.json()["id"]
    from app.services.auth_limits import verify_email_sends

    assert verify_email_sends._hits[str(user_id)]


# --- send -------------------------------------------------------------------


def test_send_requires_auth_and_csrf(client, user_token, email_on, outbox):
    assert client.post(SEND).status_code == 401
    client.cookies.set("pw_access", user_token, path="/api")
    assert client.post(SEND).status_code == 403
    assert outbox == []


def test_send_204(cookie_client, email_on, outbox, user):
    assert cookie_client.post(SEND, headers=CSRF).status_code == 204
    assert len(outbox) == 1 and outbox[0][0][0] == user.email


def test_send_409_when_verified(cookie_client, email_on, outbox, user, db_session):
    user.email_verified_at = datetime.now(UTC)
    db_session.flush()
    r = cookie_client.post(SEND, headers=CSRF)
    assert r.status_code == 409 and r.json()["detail"] == "Email already verified"
    assert outbox == []


def test_send_503_when_disabled(cookie_client, outbox):
    r = cookie_client.post(SEND, headers=CSRF)
    assert r.status_code == 503
    assert r.json()["detail"] == "Email is not configured on this server"


def test_send_429_after_three(cookie_client, email_on, outbox):
    for _ in range(3):
        assert cookie_client.post(SEND, headers=CSRF).status_code == 204
    r = cookie_client.post(SEND, headers=CSRF)
    assert r.status_code == 429
    assert r.json()["detail"] == "Too many verification emails. Try again in 60 minutes."
    assert int(r.headers["Retry-After"]) > 0
    assert len(outbox) == 3


def test_send_502_on_smtp_failure(cookie_client, email_on, fake_smtp):
    fake_smtp.fail_on = "send"
    r = cookie_client.post(SEND, headers=CSRF)
    assert r.status_code == 502
    assert r.json()["detail"] == "Could not send the verification email. Try again later."


# --- confirm ----------------------------------------------------------------

INVALID = "This verification link is invalid or has expired."


def test_confirm_verifies_and_is_idempotent(client, user, db_session):
    token = tokens.create_verify_token(user)
    assert client.post(CONFIRM, json={"token": token}).status_code == 204
    db_session.refresh(user)
    first = user.email_verified_at
    assert first is not None
    assert client.post(CONFIRM, json={"token": token}).status_code == 204
    db_session.refresh(user)
    assert user.email_verified_at == first


def test_confirm_rejects_bad_tokens(client, user, db_session):
    past = int((datetime.now(UTC) - timedelta(seconds=5)).timestamp())
    expired = jwt.encode(
        {"sub": str(user.id), "email": user.email, "aud": tokens.VERIFY_AUD, "exp": past},
        get_settings().JWT_SECRET,
        algorithm=ALGORITHM,
    )
    mismatch = tokens.create_verify_token(User(id=user.id, email="other@example.com"))
    missing = tokens.create_verify_token(User(id=999_999, email=user.email))
    for token in ("garbage", expired, mismatch, missing, tokens.create_unsubscribe_token(1)):
        r = client.post(CONFIRM, json={"token": token})
        assert r.status_code == 400 and r.json()["detail"] == INVALID
    db_session.refresh(user)
    assert user.email_verified_at is None


def test_full_flow_send_then_confirm(cookie_client, email_on, fake_smtp, user, db_session):
    assert cookie_client.post(SEND, headers=CSRF).status_code == 204
    text = fake_smtp.log[0].messages[0].get_body(("plain",)).get_content()
    token = text.split("token=")[1].split()[0]
    assert cookie_client.post(CONFIRM, json={"token": token}).status_code == 204
    assert cookie_client.get(ME).json()["email_verified"] is True


# --- unsubscribe ------------------------------------------------------------


def test_unsubscribe_turns_off(client, watch, db_session):
    token = tokens.create_unsubscribe_token(watch.id)
    r = client.post(f"{UNSUB}?token={token}")
    assert r.status_code == 200 and r.json() == {"product_title": "Widget"}
    db_session.refresh(watch)
    assert watch.notify_by_email is False
    # Idempotent.
    assert client.post(f"{UNSUB}?token={token}").json() == {"product_title": "Widget"}


def test_unsubscribe_accepts_one_click_form_body(client, watch, db_session):
    token = tokens.create_unsubscribe_token(watch.id)
    r = client.post(
        f"{UNSUB}?token={token}",
        content=b"List-Unsubscribe=One-Click",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert r.status_code == 200
    db_session.refresh(watch)
    assert watch.notify_by_email is False


def test_unsubscribe_gone_watch(client, watch, db_session):
    token = tokens.create_unsubscribe_token(watch.id)
    db_session.delete(watch)
    db_session.flush()
    r = client.post(f"{UNSUB}?token={token}")
    assert r.status_code == 200 and r.json() == {"product_title": None}


@pytest.mark.parametrize("token", ["garbage", None])
def test_unsubscribe_bad_token(client, token, user):
    url = UNSUB if token is None else f"{UNSUB}?token={token}"
    r = client.post(url)
    if token is None:
        assert r.status_code == 422
    else:
        assert r.status_code == 400
        assert r.json()["detail"] == "This unsubscribe link is invalid."


def test_unsubscribe_rejects_verify_token(client, user):
    r = client.post(f"{UNSUB}?token={tokens.create_verify_token(user)}")
    assert r.status_code == 400


# --- watches and notifications ---------------------------------------------


def test_watch_notify_by_email_create_update_read(client, auth_headers, db_session):
    r = Retailer(name="R2", domain="r2.mock", scraper_key="shopalpha", active=True)
    db_session.add(r)
    db_session.flush()
    p = Product(retailer_id=r.id, url="http://r2.mock/1", title="W")
    db_session.add(p)
    db_session.flush()
    created = client.post("/api/v1/watches", json={"product_id": p.id}, headers=auth_headers)
    assert created.status_code == 201 and created.json()["notify_by_email"] is False
    wid = created.json()["id"]
    url = f"/api/v1/watches/{wid}"
    on = client.patch(url, json={"notify_by_email": True}, headers=auth_headers)
    assert on.json()["notify_by_email"] is True
    untouched = client.patch(url, json={"active": True}, headers=auth_headers)
    assert untouched.json()["notify_by_email"] is True
    null = client.patch(url, json={"notify_by_email": None}, headers=auth_headers)
    assert null.status_code == 422
    assert client.get(url.rsplit("/", 1)[0], headers=auth_headers).json()["items"][0][
        "notify_by_email"
    ]
    summary = client.get("/api/v1/watches/summary", headers=auth_headers).json()
    assert summary["items"][0]["notify_by_email"] is True


def test_notification_email_fields(client, auth_headers, watch, db_session):
    n = Notification(
        watch_id=watch.id, type="restock", message="m", email_status="failed", email_error="boom"
    )
    plain = Notification(watch_id=watch.id, type="restock", message="m2")
    db_session.add_all([n, plain])
    db_session.flush()
    items = client.get("/api/v1/notifications", headers=auth_headers).json()["items"]
    by_msg = {i["message"]: i for i in items}
    assert by_msg["m"]["email_status"] == "failed" and by_msg["m"]["email_error"] == "boom"
    assert by_msg["m2"]["email_status"] is None and by_msg["m2"]["email_error"] is None
    marked = client.post(f"/api/v1/notifications/{n.id}/read", headers=auth_headers).json()
    assert marked["email_status"] == "failed"
