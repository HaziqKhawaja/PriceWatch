from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.models import PriceSnapshot, Product, Retailer
from app.seed_history import main, seed_history
from app.services.analytics import build_trends, snapshots_to_frame

NOW = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)


@pytest.fixture
def retailer(db_session: Session) -> Retailer:
    r = Retailer(name="R", domain="r.mock", scraper_key="r", active=True, rate_limit_seconds=1)
    db_session.add(r)
    db_session.flush()
    return r


def make_product(db: Session, retailer: Retailer, n: int, price: str | None = "100.00") -> Product:
    p = Product(
        retailer_id=retailer.id,
        url=f"https://r.mock/p/{n}",
        title=f"Product {n}",
        current_price=Decimal(price) if price else None,
        in_stock=True,
    )
    db.add(p)
    db.flush()
    return p


def snaps(db: Session, product: Product) -> list[PriceSnapshot]:
    return list(
        db.scalars(
            select(PriceSnapshot)
            .where(PriceSnapshot.product_id == product.id)
            .order_by(PriceSnapshot.scraped_at)
        )
    )


def test_adds_days_ending_day_before_earliest(db_session: Session, retailer: Retailer):
    p = make_product(db_session, retailer, 1)
    first = NOW - timedelta(days=3)
    db_session.add(
        PriceSnapshot(product_id=p.id, price=Decimal("100.00"), in_stock=True, scraped_at=first)
    )
    db_session.flush()
    result = seed_history(db_session, days=30, now=NOW)
    assert result == {p.id: 30}
    rows = snaps(db_session, p)
    assert len(rows) == 31
    seeded = rows[:-1]
    assert seeded[-1].scraped_at.date() == first.date() - timedelta(days=1)
    assert seeded[0].scraped_at.date() == first.date() - timedelta(days=30)
    assert len({r.scraped_at.date() for r in seeded}) == 30
    assert all(r.scraped_at.tzinfo is not None for r in seeded)


def test_no_snapshots_starts_before_today(db_session: Session, retailer: Retailer):
    p = make_product(db_session, retailer, 1)
    seed_history(db_session, days=10, now=NOW)
    rows = snaps(db_session, p)
    assert rows[-1].scraped_at.date() == NOW.date() - timedelta(days=1)


def test_idempotent(db_session: Session, retailer: Retailer):
    p = make_product(db_session, retailer, 1)
    assert seed_history(db_session, days=20, now=NOW) == {p.id: 20}
    assert seed_history(db_session, days=20, now=NOW) == {p.id: 0}
    assert len(snaps(db_session, p)) == 20


def test_product_ids_filter(db_session: Session, retailer: Retailer):
    a = make_product(db_session, retailer, 1)
    b = make_product(db_session, retailer, 2)
    assert seed_history(db_session, days=5, product_ids=[b.id], now=NOW) == {b.id: 5}
    assert snaps(db_session, a) == []


def test_null_price_skipped(db_session: Session, retailer: Retailer):
    p = make_product(db_session, retailer, 1, price=None)
    assert seed_history(db_session, days=5, now=NOW) == {}
    assert snaps(db_session, p) == []


def test_price_properties_and_product_untouched(db_session: Session, retailer: Retailer):
    p = make_product(db_session, retailer, 1, price="49.99")
    seed_history(db_session, days=90, now=NOW)
    for r in snaps(db_session, p):
        assert r.price > 0
        assert Decimal("49.99") * Decimal("0.7") <= r.price <= Decimal("49.99") * Decimal("1.3")
        assert r.price == r.price.quantize(Decimal("0.01"))
        assert isinstance(r.in_stock, bool)
    db_session.refresh(p)
    assert p.current_price == Decimal("49.99")
    assert p.in_stock is True
    assert p.last_scraped_at is None


def test_deterministic_per_product_id(db_session: Session, retailer: Retailer):
    p = make_product(db_session, retailer, 1)
    seed_history(db_session, days=30, now=NOW)
    first = [(r.price, r.in_stock) for r in snaps(db_session, p)]
    for r in snaps(db_session, p):
        db_session.delete(r)
    db_session.flush()
    seed_history(db_session, days=30, now=NOW)
    assert [(r.price, r.in_stock) for r in snaps(db_session, p)] == first


def test_survives_outlier_filtering(db_session: Session, retailer: Retailer):
    products = [
        make_product(db_session, retailer, n, price=f"{20 + n * 13}.99") for n in range(1, 9)
    ]
    seed_history(db_session, days=90, now=NOW + timedelta(days=90))
    for p in products:
        rows = snaps(db_session, p)
        frame = snapshots_to_frame((r.scraped_at, r.price, r.in_stock) for r in rows)
        trends = build_trends(frame, days=90, now=NOW + timedelta(days=90))
        assert len(trends.series) >= 80


def test_main_refuses_when_cookie_secure(db_session: Session, monkeypatch, capsys):
    monkeypatch.setattr(get_settings(), "COOKIE_SECURE", True)
    called = []
    monkeypatch.setattr("app.seed_history.seed_history", lambda *a, **k: called.append(1) or {})
    assert main([]) == 1
    assert "Refusing" in capsys.readouterr().err
    assert called == []


def test_main_force_and_args(db_session: Session, retailer: Retailer, monkeypatch, capsys):
    monkeypatch.setattr(get_settings(), "COOKIE_SECURE", True)
    factory = sessionmaker(bind=db_session.get_bind(), join_transaction_mode="create_savepoint")
    monkeypatch.setattr("app.seed_history.SessionLocal", factory)
    p = make_product(db_session, retailer, 1)
    other = make_product(db_session, retailer, 2)
    assert main(["--force", "--days", "7", "--product-id", str(p.id)]) == 0
    assert len(snaps(db_session, p)) == 7
    assert snaps(db_session, other) == []
    assert "Seeded 7 snapshots" in capsys.readouterr().out


def test_main_runs_in_dev_config(db_session: Session, monkeypatch, capsys):
    monkeypatch.setattr(get_settings(), "COOKIE_SECURE", False)
    factory = sessionmaker(bind=db_session.get_bind(), join_transaction_mode="create_savepoint")
    monkeypatch.setattr("app.seed_history.SessionLocal", factory)
    assert main(["--days", "3"]) == 0
    assert "Seeded 0 snapshots" in capsys.readouterr().out


def test_main_rejects_bad_days():
    with pytest.raises(SystemExit):
        main(["--days", "0"])
