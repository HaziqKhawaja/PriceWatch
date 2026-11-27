from datetime import UTC, datetime, timedelta

import jwt

from app.config import get_settings
from app.models import User
from app.services.auth import create_access_token, decode_access_token


def make_user() -> User:
    return User(id=7, email="u@example.com", hashed_password="x", role="user")


def test_token_has_sat_default_now():
    before = int(datetime.now(UTC).timestamp())
    claims = decode_access_token(create_access_token(make_user()))
    assert before <= claims["sat"] <= before + 2
    assert claims["role"] == "user"
    assert claims["exp"] - claims["sat"] == get_settings().JWT_EXPIRE_MINUTES * 60


def test_exp_capped_by_session_max():
    settings = get_settings()
    sat = datetime.now(UTC) - timedelta(hours=settings.SESSION_MAX_HOURS) + timedelta(minutes=5)
    token = create_access_token(make_user(), session_started_at=sat)
    claims = jwt.decode(token, options={"verify_signature": False, "verify_exp": False})
    assert claims["exp"] == int(sat.timestamp()) + settings.SESSION_MAX_HOURS * 3600


def test_explicit_expires_delta_and_sat_preserved():
    sat = datetime.now(UTC) - timedelta(hours=2)
    token = create_access_token(
        make_user(), expires_delta=timedelta(minutes=5), session_started_at=sat
    )
    claims = decode_access_token(token)
    assert claims["sat"] == int(sat.timestamp())
    assert claims["exp"] - int(datetime.now(UTC).timestamp()) <= 5 * 60
