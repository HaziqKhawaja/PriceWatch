import logging
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, DbSession, verify_csrf
from app.config import get_settings
from app.models import User
from app.schemas.auth import Token, UserCreate, UserRead, VerifyEmail
from app.services.auth import (
    ACCESS_COOKIE,
    authenticate,
    clear_session_cookies,
    create_access_token,
    create_user,
    get_user_by_email,
    set_session_cookies,
)
from app.services.auth_limits import (
    login_email_failures,
    login_ip_attempts,
    register_ip_attempts,
    too_many,
    verify_email_sends,
)
from app.services.email_alerts import send_verification_email
from app.services.mailer import MailError
from app.services.tokens import InvalidToken, read_verify_token

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register(payload: UserCreate, db: DbSession, request: Request):
    if not get_settings().REGISTRATION_ENABLED:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Registration is closed")
    ip = _client_ip(request)
    wait = register_ip_attempts.retry_after(ip)
    if wait is not None:
        raise too_many("sign-up", wait)
    register_ip_attempts.hit(ip)
    conflict = HTTPException(
        status_code=status.HTTP_409_CONFLICT, detail="Email already registered"
    )
    if get_user_by_email(db, payload.email) is not None:
        raise conflict
    try:
        user = create_user(db, payload.email, payload.password, role="user")
    except IntegrityError:
        db.rollback()
        raise conflict from None
    if get_settings().email_enabled:
        # Best-effort: a mail failure never fails sign-up, but the send counts toward the limit.
        verify_email_sends.hit(str(user.id))
        try:
            send_verification_email(user)
        except Exception:
            logger.exception("Could not send verification email to user %s", user.id)
    return user


@router.post("/login", response_model=Token)
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: DbSession,
    response: Response,
    request: Request,
):
    ip = _client_ip(request)
    email = form.username.strip().lower()
    waits = [
        w
        for w in (login_ip_attempts.retry_after(ip), login_email_failures.retry_after(email))
        if w is not None
    ]
    if waits:
        raise too_many("login", max(waits))
    login_ip_attempts.hit(ip)
    user = authenticate(db, form.username, form.password)
    if user is None:
        login_email_failures.hit(email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    login_email_failures.reset(email)
    token = create_access_token(user)
    set_session_cookies(response, token)
    return Token(access_token=token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request) -> Response:
    if request.cookies.get(ACCESS_COOKIE) is not None:
        verify_csrf(request)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookies(response)
    return response


@router.get("/me", response_model=UserRead)
def me(user: CurrentUser):
    return user


@router.post("/verify-email/send", status_code=status.HTTP_204_NO_CONTENT)
def send_verification(user: CurrentUser) -> Response:
    if user.email_verified:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already verified")
    if not get_settings().email_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Email is not configured on this server",
        )
    key = str(user.id)
    wait = verify_email_sends.retry_after(key)
    if wait is not None:
        raise too_many("verification email", wait)
    verify_email_sends.hit(key)
    try:
        send_verification_email(user)
    except MailError:
        logger.exception("Could not send verification email to user %s", user.id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not send the verification email. Try again later.",
        ) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/verify-email", status_code=status.HTTP_204_NO_CONTENT)
def verify_email(payload: VerifyEmail, db: DbSession) -> Response:
    invalid = HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="This verification link is invalid or has expired.",
    )
    try:
        user_id, email = read_verify_token(payload.token)
    except InvalidToken:
        raise invalid from None
    user = db.get(User, user_id)
    if user is None or user.email != email:
        raise invalid
    if user.email_verified_at is None:
        user.email_verified_at = datetime.now(UTC)
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
