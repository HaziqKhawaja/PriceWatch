import secrets
from datetime import UTC, datetime
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import User
from app.services.auth import (
    ACCESS_COOKIE,
    CSRF_COOKIE,
    CSRF_HEADER,
    create_access_token,
    decode_access_token,
)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)

DbSession = Annotated[Session, Depends(get_db)]


UNSAFE_METHODS = frozenset({"POST", "PATCH", "PUT", "DELETE"})


def verify_csrf(request: Request) -> None:
    """Double-submit check: X-CSRF-Token header must equal the pw_csrf cookie."""
    header = request.headers.get(CSRF_HEADER, "")
    cookie = request.cookies.get(CSRF_COOKIE, "")
    if not header or not cookie or not secrets.compare_digest(header.encode(), cookie.encode()):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="CSRF token missing or invalid"
        )


def get_current_user(
    request: Request,
    token: Annotated[str | None, Depends(oauth2_scheme)],
    db: DbSession,
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    from_cookie = False
    if token is None:
        token = request.cookies.get(ACCESS_COOKIE)
        from_cookie = token is not None
    if token is None:
        raise unauthorized
    try:
        claims = decode_access_token(token)
        user_id = int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError):
        raise unauthorized from None
    user = db.get(User, user_id)
    if user is None:
        raise unauthorized
    if from_cookie:
        if request.method in UNSAFE_METHODS:
            verify_csrf(request)
        _maybe_renew(request, user, claims)
    return user


def _maybe_renew(request: Request, user: User, claims: dict) -> None:
    """Sliding renewal: stash a fresh token on request.state for the HTTP middleware."""
    sat = claims.get("sat")
    if not isinstance(sat, int):
        return
    settings = get_settings()
    now = datetime.now(UTC)
    remaining = claims["exp"] - now.timestamp()
    within_cap = now.timestamp() < sat + settings.SESSION_MAX_HOURS * 3600
    if remaining < settings.JWT_EXPIRE_MINUTES * 60 / 2 and within_cap:
        request.state.renewed_token = create_access_token(
            user, session_started_at=datetime.fromtimestamp(sat, UTC)
        )
        request.state.renewed_csrf = request.cookies.get(CSRF_COOKIE)


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_admin(user: CurrentUser) -> User:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Admin privileges required"
        )
    return user


AdminUser = Annotated[User, Depends(require_admin)]
