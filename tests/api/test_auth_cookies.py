from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.config import get_settings
from app.models import Notification, Product, Retailer, Watch
from app.services.auth import (
    ACCESS_COOKIE,
    ALGORITHM,
    CSRF_COOKIE,
    CSRF_HEADER,
    create_access_token,
    decode_access_token,
)

LOGIN = "/api/v1/auth/login"
LOGOUT = "/api/v1/auth/logout"
ME = "/api/v1/auth/me"
CSRF = "csrf-value"


@pytest.fixture
def product(db_session):
    retailer = Retailer(
        name="R", domain="r.mock", scraper_key="shopalpha", active=True, rate_limit_seconds=1
    )
    db_session.add(retailer)
    db_session.flush()
    p = Product(retailer_id=retailer.id, url="http://r.mock/1", title="Widget")
    db_session.add(p)
    db_session.flush()
    return p


@pytest.fixture
def watch(db_session, user, product):
    w = Watch(user_id=user.id, product_id=product.id)
    db_session.add(w)
    db_session.flush()
    return w


@pytest.fixture
def notification(db_session, watch):
    n = Notification(watch_id=watch.id, type="price_drop", message="m")
    db_session.add(n)
    db_session.flush()
    return n


def use_cookies(client, token, csrf=CSRF):
    client.cookies.clear()
    client.cookies.set(ACCESS_COOKIE, token)
    if csrf is not None:
        client.cookies.set(CSRF_COOKIE, csrf)


def set_cookie_headers(resp) -> list[str]:
    return resp.headers.get_list("set-cookie")


def cookie_header(resp, name):
    matches = [h for h in set_cookie_headers(resp) if h.startswith(f"{name}=")]
    assert matches, f"no Set-Cookie for {name}"
    return matches[0]


def cookie_value(resp, name):
    return cookie_header(resp, name).split(";", 1)[0].split("=", 1)[1]


def login(client):
    client.cookies.clear()
    return client.post(LOGIN, data={"username": "user@example.com", "password": "user-password"})


def test_login_sets_cookies_and_body(client, user):
    resp = login(client)
    assert resp.status_code == 200
    assert resp.json()["access_token"]
    access = cookie_header(resp, ACCESS_COOKIE).lower()
    csrf = cookie_header(resp, CSRF_COOKIE).lower()
    max_age = get_settings().JWT_EXPIRE_MINUTES * 60
    assert "httponly" in access and "samesite=lax" in access and "path=/api" in access
    assert f"max-age={max_age}" in access and "secure" not in access
    assert "httponly" not in csrf and "samesite=lax" in csrf and "path=/;" in csrf + ";"
    assert f"max-age={max_age}" in csrf and "secure" not in csrf
    assert len(cookie_value(resp, CSRF_COOKIE)) >= 40
    assert decode_access_token(cookie_value(resp, ACCESS_COOKIE))["sat"]


def test_cookies_secure_flag(client, user, monkeypatch):
    monkeypatch.setenv("COOKIE_SECURE", "true")
    get_settings.cache_clear()
    try:
        resp = login(client)
    finally:
        monkeypatch.delenv("COOKIE_SECURE")
        get_settings.cache_clear()
    assert "secure" in cookie_header(resp, ACCESS_COOKIE).lower()
    assert "secure" in cookie_header(resp, CSRF_COOKIE).lower()


def test_me_with_cookie_only(client, user):
    login(client)
    resp = client.get(ME)
    assert resp.status_code == 200
    assert resp.json()["email"] == "user@example.com"


def test_me_with_bearer_only(client, auth_headers):
    client.cookies.clear()
    assert client.get(ME, headers=auth_headers).status_code == 200


def test_no_credentials_401(client):
    client.cookies.clear()
    resp = client.get(ME)
    assert resp.status_code == 401
    assert resp.headers["www-authenticate"] == "Bearer"


def test_expired_cookie_401(client, user):
    use_cookies(client, create_access_token(user, expires_delta=timedelta(seconds=-10)))
    assert client.get(ME).status_code == 401


def test_garbled_cookie_401(client):
    use_cookies(client, "not-a-jwt")
    assert client.get(ME).status_code == 401


@pytest.mark.parametrize("headers", [{}, {CSRF_HEADER: "wrong"}])
def test_cookie_mutation_bad_csrf_403(client, user, notification, headers):
    use_cookies(client, create_access_token(user))
    resp = client.post(f"/api/v1/notifications/{notification.id}/read", headers=headers)
    assert resp.status_code == 403
    assert resp.json() == {"detail": "CSRF token missing or invalid"}


def test_cookie_mutation_missing_csrf_cookie_403(client, user, notification):
    use_cookies(client, create_access_token(user), csrf=None)
    resp = client.post(f"/api/v1/notifications/{notification.id}/read", headers={CSRF_HEADER: CSRF})
    assert resp.status_code == 403


def test_cookie_mutation_good_csrf_ok(client, user, notification, watch):
    use_cookies(client, create_access_token(user))
    h = {CSRF_HEADER: CSRF}
    assert (
        client.post(f"/api/v1/notifications/{notification.id}/read", headers=h).status_code == 200
    )
    assert client.patch(f"/api/v1/watches/{watch.id}", json={}, headers=h).status_code == 200
    assert client.delete(f"/api/v1/watches/{watch.id}", headers=h).status_code == 204


def test_cookie_delete_without_csrf_403(client, user, watch):
    use_cookies(client, create_access_token(user))
    assert client.delete(f"/api/v1/watches/{watch.id}").status_code == 403


def test_cookie_get_needs_no_csrf(client, user):
    use_cookies(client, create_access_token(user), csrf=None)
    assert client.get(ME).status_code == 200


def test_bearer_mutation_no_csrf(client, auth_headers, notification):
    client.cookies.clear()
    resp = client.post(f"/api/v1/notifications/{notification.id}/read", headers=auth_headers)
    assert resp.status_code == 200


def test_logout_clears_cookies_then_401(client, user):
    login(client)
    csrf = client.cookies.get(CSRF_COOKIE)
    resp = client.post(LOGOUT, headers={CSRF_HEADER: csrf})
    assert resp.status_code == 204
    assert "max-age=0" in cookie_header(resp, ACCESS_COOKIE).lower()
    assert "max-age=0" in cookie_header(resp, CSRF_COOKIE).lower()
    assert client.get(ME).status_code == 401


def test_logout_requires_csrf_with_cookie(client, user):
    login(client)
    resp = client.post(LOGOUT)
    assert resp.status_code == 403
    assert resp.json() == {"detail": "CSRF token missing or invalid"}


def test_logout_without_session_ok(client):
    client.cookies.clear()
    resp = client.post(LOGOUT)
    assert resp.status_code == 204
    assert "max-age=0" in cookie_header(resp, ACCESS_COOKIE).lower()


def test_logout_with_bearer_only_ok(client, auth_headers):
    client.cookies.clear()
    assert client.post(LOGOUT, headers=auth_headers).status_code == 204


# --- sliding renewal ---


def test_renewal_past_halfway(client, user):
    sat = datetime.now(UTC) - timedelta(hours=1)
    token = create_access_token(user, expires_delta=timedelta(minutes=10), session_started_at=sat)
    use_cookies(client, token)
    resp = client.get(ME)
    assert resp.status_code == 200
    new = cookie_value(resp, ACCESS_COOKIE)
    assert new != token
    claims = decode_access_token(new)
    assert claims["sat"] == int(sat.timestamp())
    assert claims["exp"] > datetime.now(UTC).timestamp() + 50 * 60
    assert cookie_value(resp, CSRF_COOKIE) == CSRF
    assert "httponly" in cookie_header(resp, ACCESS_COOKIE).lower()


def test_no_renewal_before_halfway(client, user):
    use_cookies(client, create_access_token(user))
    resp = client.get(ME)
    assert resp.status_code == 200
    assert set_cookie_headers(resp) == []


def test_no_renewal_for_bearer(client, user):
    client.cookies.clear()
    token = create_access_token(user, expires_delta=timedelta(minutes=10))
    resp = client.get(ME, headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert set_cookie_headers(resp) == []


def test_no_renewal_without_sat(client, user):
    claims = {
        "sub": str(user.id),
        "exp": int((datetime.now(UTC) + timedelta(minutes=10)).timestamp()),
    }
    use_cookies(client, jwt.encode(claims, get_settings().JWT_SECRET, algorithm=ALGORITHM))
    resp = client.get(ME)
    assert resp.status_code == 200
    assert set_cookie_headers(resp) == []


def test_renewal_on_streaming_csv(client, user, product):
    token = create_access_token(user, expires_delta=timedelta(minutes=10))
    use_cookies(client, token)
    resp = client.get(f"/api/v1/products/{product.id}/history.csv")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    assert cookie_value(resp, ACCESS_COOKIE) != token


def test_renewal_on_mutation(client, user, notification):
    use_cookies(client, create_access_token(user, expires_delta=timedelta(minutes=10)))
    resp = client.post(f"/api/v1/notifications/{notification.id}/read", headers={CSRF_HEADER: CSRF})
    assert resp.status_code == 200
    assert cookie_value(resp, ACCESS_COOKIE)


def test_renewed_exp_never_exceeds_cap(client, user):
    settings = get_settings()
    sat = datetime.now(UTC) - timedelta(hours=settings.SESSION_MAX_HOURS) + timedelta(minutes=20)
    token = create_access_token(user, session_started_at=sat)
    use_cookies(client, token)
    resp = client.get(ME)
    assert resp.status_code == 200
    cap = int(sat.timestamp()) + settings.SESSION_MAX_HOURS * 3600
    claims = decode_access_token(cookie_value(resp, ACCESS_COOKIE))
    assert claims["exp"] <= cap
    assert claims["sat"] == int(sat.timestamp())


def test_no_renewal_past_cap(client, user):
    settings = get_settings()
    sat = datetime.now(UTC) - timedelta(hours=settings.SESSION_MAX_HOURS + 1)
    token = create_access_token(user, session_started_at=sat)
    use_cookies(client, token)
    resp = client.get(ME)
    assert resp.status_code == 401
    assert not [h for h in set_cookie_headers(resp) if h.startswith(f"{ACCESS_COOKIE}=")]
