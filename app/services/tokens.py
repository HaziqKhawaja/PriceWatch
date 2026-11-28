"""Signed purpose tokens for emailed links (SPEC 18.4).

Each carries an `aud` claim, so it can never pass as a session token:
`decode_access_token` passes no audience and PyJWT rejects any token that has one.
"""

from datetime import UTC, datetime, timedelta

import jwt

from app.config import get_settings
from app.models import User

ALGORITHM = "HS256"
VERIFY_AUD = "pricewatch:verify-email"
UNSUBSCRIBE_AUD = "pricewatch:unsubscribe"
IMAGE_AUD = "pricewatch:image"
VERIFY_TTL = timedelta(hours=24)


class InvalidToken(Exception):
    """The token is malformed, expired, signed wrongly or has the wrong purpose."""


def _encode(claims: dict) -> str:
    return jwt.encode(claims, get_settings().JWT_SECRET, algorithm=ALGORITHM)


def _decode(token: str, audience: str, required: list[str]) -> dict:
    try:
        return jwt.decode(
            token,
            get_settings().JWT_SECRET,
            algorithms=[ALGORITHM],
            audience=audience,
            options={"require": required},
        )
    except jwt.InvalidTokenError as exc:
        raise InvalidToken(str(exc)) from None


def create_verify_token(user: User) -> str:
    return _encode(
        {
            "sub": str(user.id),
            "email": user.email,
            "aud": VERIFY_AUD,
            "exp": int((datetime.now(UTC) + VERIFY_TTL).timestamp()),
        }
    )


def read_verify_token(token: str) -> tuple[int, str]:
    claims = _decode(token, VERIFY_AUD, ["exp", "sub", "email", "aud"])
    try:
        return int(claims["sub"]), str(claims["email"])
    except ValueError:
        raise InvalidToken("bad subject") from None


def create_unsubscribe_token(watch_id: int) -> str:
    return _encode({"sub": str(watch_id), "aud": UNSUBSCRIBE_AUD})


def read_unsubscribe_token(token: str) -> int:
    claims = _decode(token, UNSUBSCRIBE_AUD, ["sub", "aud"])
    try:
        return int(claims["sub"])
    except ValueError:
        raise InvalidToken("bad subject") from None


def create_image_token(url: str) -> str:
    return _encode({"u": url, "aud": IMAGE_AUD})


def read_image_token(token: str) -> str:
    claims = _decode(token, IMAGE_AUD, ["u", "aud"])
    url = claims["u"]
    if not isinstance(url, str) or not url:
        raise InvalidToken("bad url")
    return url
