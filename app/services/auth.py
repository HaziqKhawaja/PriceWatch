import secrets
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Response
from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import User

ALGORITHM = "HS256"
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

ACCESS_COOKIE = "pw_access"
CSRF_COOKIE = "pw_csrf"
CSRF_HEADER = "X-CSRF-Token"


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return pwd_context.verify(password, hashed)


def create_access_token(
    user: User,
    expires_delta: timedelta | None = None,
    session_started_at: datetime | None = None,
) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    delta = expires_delta or timedelta(minutes=settings.JWT_EXPIRE_MINUTES)
    sat = int((session_started_at or now).timestamp())
    cap = sat + settings.SESSION_MAX_HOURS * 3600
    exp = min(int((now + delta).timestamp()), cap)
    claims = {"sub": str(user.id), "role": user.role, "sat": sat, "exp": exp}
    return jwt.encode(claims, settings.JWT_SECRET, algorithm=ALGORITHM)


def set_session_cookies(response: Response, token: str, csrf: str | None = None) -> str:
    """Attach the httpOnly access cookie and the readable CSRF cookie; returns the CSRF value."""
    settings = get_settings()
    csrf = csrf or secrets.token_urlsafe(32)
    max_age = settings.JWT_EXPIRE_MINUTES * 60
    response.set_cookie(
        ACCESS_COOKIE,
        token,
        max_age=max_age,
        path="/api",
        httponly=True,
        samesite="lax",
        secure=settings.COOKIE_SECURE,
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf,
        max_age=max_age,
        path="/",
        httponly=False,
        samesite="lax",
        secure=settings.COOKIE_SECURE,
    )
    return csrf


def clear_session_cookies(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        ACCESS_COOKIE,
        path="/api",
        httponly=True,
        samesite="lax",
        secure=settings.COOKIE_SECURE,
    )
    response.delete_cookie(
        CSRF_COOKIE, path="/", httponly=False, samesite="lax", secure=settings.COOKIE_SECURE
    )


def decode_access_token(token: str) -> dict:
    """Return the token claims; raises jwt.InvalidTokenError (incl. expiry) if invalid."""
    return jwt.decode(
        token,
        get_settings().JWT_SECRET,
        algorithms=[ALGORITHM],
        options={"require": ["exp", "sub"]},
    )


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.strip().lower()))


def authenticate(db: Session, email: str, password: str) -> User | None:
    user = get_user_by_email(db, email)
    if user is None or not verify_password(password, user.hashed_password):
        return None
    return user


def create_user(db: Session, email: str, password: str, role: str = "user") -> User:
    user = User(
        email=email.strip().lower(),
        hashed_password=hash_password(password),
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user
