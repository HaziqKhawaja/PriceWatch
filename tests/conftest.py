import os
from argparse import Namespace
from collections.abc import Iterator
from pathlib import Path

os.environ["SCHEDULER_ENABLED"] = "false"
# Compose gives the api container SMTP_HOST=mailpit; tests run with email disabled
# unless a test enables it, and never open a real socket.
os.environ["SMTP_HOST"] = ""
os.environ["SMTP_PORT"] = "587"
os.environ["SMTP_SECURITY"] = "starttls"
os.environ["APP_BASE_URL"] = "http://localhost:5173"

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.main import app
from app.models import User
from app.services.auth import create_access_token, create_user

# Fake DNS for tests: no test may hit real DNS. Tests can add entries via the
# `fake_dns` fixture (dict of hostname -> list of IP strings).
PUBLIC_TEST_IP = "93.184.215.14"


@pytest.fixture(autouse=True)
def fake_dns(monkeypatch) -> dict[str, list[str]]:
    import ipaddress

    from app.services import url_safety

    table: dict[str, list[str]] = {"localhost": ["127.0.0.1", "::1"]}

    def resolve(host: str, port: int) -> list[str]:
        host = host.lower().rstrip(".")
        try:
            return [str(ipaddress.ip_address(host.strip("[]")))]
        except ValueError:
            pass
        if host in table:
            return table[host]
        if host.endswith(".invalid"):
            raise url_safety.UnsafeURLError(f"Host {host!r} could not be resolved")
        return [PUBLIC_TEST_IP]

    monkeypatch.setattr(url_safety, "resolve_host", resolve)
    return table


@pytest.fixture(autouse=True)
def _fetch_isolation(monkeypatch) -> Iterator[None]:
    """No real sleeping, and no robots.txt cache or rate-limit penalties leaking between tests."""
    from app.services import fetcher
    from app.services.rate_limit import rate_limiter
    from app.services.robots import robots_cache

    robots_cache.clear()
    rate_limiter.reset_penalties()
    monkeypatch.setattr(fetcher, "_sleep", lambda _s: None)
    monkeypatch.setattr(rate_limiter, "_sleep", lambda _s: None)
    yield
    robots_cache.clear()
    rate_limiter.reset_penalties()


@pytest.fixture(autouse=True)
def _auth_limits_isolation() -> Iterator[None]:
    from app.services import auth_limits

    limiters = (
        auth_limits.login_email_failures,
        auth_limits.login_ip_attempts,
        auth_limits.register_ip_attempts,
        auth_limits.verify_email_sends,
    )
    for limiter in limiters:
        limiter.clear()
    yield
    for limiter in limiters:
        limiter.clear()


@pytest.fixture(autouse=True)
def _discovery_isolation() -> Iterator[None]:
    from app.services import discovery

    discovery.discovery_cache.clear()
    discovery.discovery_hits.clear()
    yield
    discovery.discovery_cache.clear()
    discovery.discovery_hits.clear()


@pytest.fixture(autouse=True)
def _variants_isolation() -> Iterator[None]:
    from app.services import variants

    variants.variants_cache.clear()
    variants.variants_hits.clear()
    yield
    variants.variants_cache.clear()
    variants.variants_hits.clear()


@pytest.fixture(autouse=True)
def _site_suggest_isolation() -> Iterator[None]:
    from app.services import site_suggest

    site_suggest.suggest_cache.clear()
    site_suggest.suggest_hits.clear()
    yield
    site_suggest.suggest_cache.clear()
    site_suggest.suggest_hits.clear()


ALEMBIC_INI = Path(__file__).resolve().parent.parent / "alembic.ini"


def alembic_config(db_url: str) -> Config:
    config = Config(str(ALEMBIC_INI), cmd_opts=Namespace(x=[f"db_url={db_url}"]))
    config.set_main_option("script_location", str(ALEMBIC_INI.parent / "alembic"))
    return config


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    url = get_settings().TEST_DATABASE_URL
    command.upgrade(alembic_config(url), "head")
    test_engine = create_engine(url)
    yield test_engine
    test_engine.dispose()


@pytest.fixture
def db_session(engine: Engine) -> Iterator[Session]:
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def client(db_session: Session) -> Iterator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def user(db_session: Session) -> User:
    return create_user(db_session, "user@example.com", "user-password")


@pytest.fixture
def admin(db_session: Session) -> User:
    return create_user(db_session, "admin@example.com", "admin-password", role="admin")


@pytest.fixture
def user_token(user: User) -> str:
    return create_access_token(user)


@pytest.fixture
def admin_token(admin: User) -> str:
    return create_access_token(admin)


@pytest.fixture
def auth_headers(user_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {user_token}"}


@pytest.fixture
def admin_headers(admin_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture
def seed_retailers(db_session: Session) -> None:
    from app.seed import seed_retailers as _seed

    _seed(db_session)


@pytest.fixture
def email_on(monkeypatch) -> Iterator[None]:
    """Enable email (SMTP_HOST set) for one test; pair with `fake_smtp` or a send_email stub."""
    monkeypatch.setenv("SMTP_HOST", "smtp.test")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("APP_BASE_URL", "http://app.test")
    monkeypatch.setenv("SMTP_FROM", "PriceWatch <alerts@app.test>")
    get_settings.cache_clear()
    yield
    monkeypatch.undo()
    os.environ["SMTP_HOST"] = ""
    get_settings.cache_clear()


class FakeSMTP:
    """Stands in for smtplib.SMTP / SMTP_SSL; records calls in `FakeSMTP.log`."""

    log: list = []
    kind = "smtp"
    fail_on: str | None = None

    def __init__(self, host, port, **kwargs):
        self.calls: list = []
        FakeSMTP.log.append(self)
        self.calls.append(("connect", self.kind, host, port, kwargs.get("timeout")))
        self.messages: list = []
        if FakeSMTP.fail_on == "connect":
            raise OSError("connection refused")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, **kwargs):
        self.calls.append(("starttls",))

    def login(self, user, password):
        self.calls.append(("login", user, password))
        if FakeSMTP.fail_on == "login":
            import smtplib

            raise smtplib.SMTPAuthenticationError(535, b"bad credentials")

    def send_message(self, message):
        self.calls.append(("send",))
        if FakeSMTP.fail_on == "send":
            import smtplib

            raise smtplib.SMTPRecipientsRefused({"x": (550, b"no")})
        self.messages.append(message)


class FakeSMTPSSL(FakeSMTP):
    kind = "ssl"


@pytest.fixture
def fake_smtp(monkeypatch) -> type[FakeSMTP]:
    from app.services import mailer

    FakeSMTP.log = []
    FakeSMTP.fail_on = None
    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", FakeSMTPSSL)
    return FakeSMTP
