from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.config import get_settings
from app.services import tokens
from app.services.auth import ALGORITHM, create_access_token, decode_access_token


def raw(claims: dict) -> str:
    return jwt.encode(claims, get_settings().JWT_SECRET, algorithm=ALGORITHM)


def test_verify_round_trip(user):
    assert tokens.read_verify_token(tokens.create_verify_token(user)) == (user.id, user.email)


def test_verify_expired(user):
    past = int((datetime.now(UTC) - timedelta(seconds=5)).timestamp())
    token = raw({"sub": str(user.id), "email": user.email, "aud": tokens.VERIFY_AUD, "exp": past})
    with pytest.raises(tokens.InvalidToken):
        tokens.read_verify_token(token)


def test_verify_wrong_audience_and_garbage(user):
    unsub = tokens.create_unsubscribe_token(5)
    with pytest.raises(tokens.InvalidToken):
        tokens.read_verify_token(unsub)
    with pytest.raises(tokens.InvalidToken):
        tokens.read_verify_token("garbage")
    with pytest.raises(tokens.InvalidToken):
        tokens.read_verify_token(create_access_token(user))


def test_verify_requires_email_claim(user):
    exp = int((datetime.now(UTC) + timedelta(hours=1)).timestamp())
    token = raw({"sub": str(user.id), "aud": tokens.VERIFY_AUD, "exp": exp})
    with pytest.raises(tokens.InvalidToken):
        tokens.read_verify_token(token)


def test_unsubscribe_round_trip_has_no_expiry():
    token = tokens.create_unsubscribe_token(42)
    assert "exp" not in jwt.decode(token, options={"verify_signature": False})
    assert tokens.read_unsubscribe_token(token) == 42


def test_unsubscribe_rejects_other_purposes(user):
    with pytest.raises(tokens.InvalidToken):
        tokens.read_unsubscribe_token(tokens.create_verify_token(user))
    with pytest.raises(tokens.InvalidToken):
        tokens.read_unsubscribe_token(raw({"sub": "nope", "aud": tokens.UNSUBSCRIBE_AUD}))


def test_purpose_tokens_are_not_access_tokens(user):
    for token in (tokens.create_verify_token(user), tokens.create_unsubscribe_token(user.id)):
        with pytest.raises(jwt.InvalidTokenError):
            decode_access_token(token)


def test_auth_dependency_rejects_purpose_tokens(client, user):
    verify = tokens.create_verify_token(user)
    unsub = tokens.create_unsubscribe_token(user.id)
    for token in (verify, unsub):
        bearer = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert bearer.status_code == 401
        client.cookies.set("pw_access", token, path="/api")
        cookie = client.get("/api/v1/auth/me")
        client.cookies.clear()
        assert cookie.status_code == 401
