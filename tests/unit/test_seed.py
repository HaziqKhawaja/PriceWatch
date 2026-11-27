import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.models import Retailer, User
from app.seed import main, seed_admin, seed_retailers
from app.services.auth import verify_password


@pytest.fixture
def admin_env(monkeypatch: pytest.MonkeyPatch):
    def apply(email: str | None, password: str | None) -> None:
        settings = get_settings()
        monkeypatch.setattr(settings, "ADMIN_EMAIL", email)
        monkeypatch.setattr(settings, "ADMIN_PASSWORD", password)

    return apply


def count_users(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(User))


def test_seed_retailers_idempotent(db_session: Session):
    seed_retailers(db_session)
    seed_retailers(db_session)
    assert db_session.scalar(select(func.count()).select_from(Retailer)) == 7


def test_seed_real_retailers(db_session: Session):
    seed_retailers(db_session)
    rows = {r.domain: r for r in db_session.scalars(select(Retailer))}
    for domain, name, key in [
        ("bestbuy.com", "BestBuy", "bestbuy"),
        ("amazon.com", "Amazon", "amazon"),
        ("walmart.com", "Walmart", "walmart"),
        ("target.com", "Target", "target"),
    ]:
        assert (rows[domain].name, rows[domain].scraper_key) == (name, key)
        assert rows[domain].rate_limit_seconds == 5 and rows[domain].active
    assert rows["shopalpha.mock"].rate_limit_seconds == 1


def test_seed_keeps_admin_tuned_rate_limit(db_session: Session):
    seed_retailers(db_session)
    walmart = db_session.scalar(select(Retailer).where(Retailer.domain == "walmart.com"))
    walmart.rate_limit_seconds = 30
    walmart.active = False
    db_session.flush()
    seed_retailers(db_session)
    db_session.refresh(walmart)
    assert (walmart.rate_limit_seconds, walmart.active) == (30, False)


def test_seed_admin_creates_admin(db_session: Session, admin_env):
    admin_env("Root@Example.com", "root-password")
    seed_admin(db_session)
    created = db_session.scalar(select(User).where(User.email == "root@example.com"))
    assert created is not None
    assert created.role == "admin"
    assert verify_password("root-password", created.hashed_password)


def test_seed_admin_idempotent_keeps_password(db_session: Session, admin_env):
    admin_env("root@example.com", "root-password")
    seed_admin(db_session)
    admin_env("root@example.com", "different-password")
    seed_admin(db_session)
    assert count_users(db_session) == 1
    created = db_session.scalar(select(User))
    assert verify_password("root-password", created.hashed_password)


def test_seed_admin_skipped_when_unset(db_session: Session, admin_env):
    admin_env(None, None)
    seed_admin(db_session)
    admin_env("root@example.com", None)
    seed_admin(db_session)
    assert count_users(db_session) == 0


def test_main_seeds_retailers_and_admin(db_session: Session, admin_env, monkeypatch):
    admin_env("root@example.com", "root-password")
    factory = sessionmaker(bind=db_session.get_bind(), join_transaction_mode="create_savepoint")
    monkeypatch.setattr("app.seed.SessionLocal", factory)
    main()
    assert db_session.scalar(select(func.count()).select_from(Retailer)) == 7
    created = db_session.scalar(select(User).where(User.email == "root@example.com"))
    assert created is not None and created.role == "admin"
