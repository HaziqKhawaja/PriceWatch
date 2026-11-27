from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event

from app.models import PriceSnapshot, Product, Retailer, Watch
from app.services.auth import create_user

URL = "/api/v1/watches/summary"


@pytest.fixture
def retailer(db_session):
    r = Retailer(name="ShopAlpha", domain="shopalpha.mock", scraper_key="shopalpha", active=True)
    db_session.add(r)
    db_session.flush()
    return r


def make_product(db, retailer, n, prices=None, scraped=True):
    product = Product(
        retailer_id=retailer.id,
        url=f"http://shopalpha.mock/items/{n}",
        title=f"Thing {n}",
        last_scraped_at=datetime.now(UTC) if scraped else None,
    )
    db.add(product)
    db.flush()
    now = datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0)
    prices = prices or []
    for i, price in enumerate(prices):
        db.add(
            PriceSnapshot(
                product_id=product.id,
                price=Decimal(str(price)),
                in_stock=True,
                scraped_at=now - timedelta(days=len(prices) - 1 - i),
            )
        )
    db.flush()
    return product


def watch(db, user, product):
    w = Watch(user_id=user.id, product_id=product.id)
    db.add(w)
    db.flush()
    return w


def test_requires_auth(client):
    assert client.get(URL).status_code == 401


@pytest.mark.parametrize("days", [0, 91])
def test_days_bounds_rejected(client, auth_headers, days):
    assert client.get(f"{URL}?days={days}", headers=auth_headers).status_code == 422


@pytest.mark.parametrize("days", [1, 90])
def test_days_bounds_accepted(client, auth_headers, days):
    assert client.get(f"{URL}?days={days}", headers=auth_headers).status_code == 200


def test_user_scoping(client, auth_headers, db_session, user, retailer):
    other = create_user(db_session, "other@example.com", "other-password")
    mine = watch(db_session, user, make_product(db_session, retailer, 1, [10, 11]))
    watch(db_session, other, make_product(db_session, retailer, 2, [10, 11]))
    body = client.get(URL, headers=auth_headers).json()
    assert body["total"] == 1
    assert [i["id"] for i in body["items"]] == [mine.id]


def test_pagination(client, auth_headers, db_session, user, retailer):
    ws = [watch(db_session, user, make_product(db_session, retailer, n, [5, 6])) for n in range(5)]
    body = client.get(f"{URL}?limit=2&offset=1", headers=auth_headers).json()
    assert body["total"] == 5
    assert body["limit"] == 2
    assert body["offset"] == 1
    assert [i["id"] for i in body["items"]] == [ws[1].id, ws[2].id]


def test_empty_history(client, auth_headers, db_session, user, retailer):
    watch(db_session, user, make_product(db_session, retailer, 1, scraped=False))
    item = client.get(URL, headers=auth_headers).json()["items"][0]
    assert item["trend"] == {"days": 30, "points": [], "pct_change": None, "is_all_time_low": None}
    assert item["last_scraped_at"] is None


def test_single_point(client, auth_headers, db_session, user, retailer):
    watch(db_session, user, make_product(db_session, retailer, 1, [20]))
    trend = client.get(URL, headers=auth_headers).json()["items"][0]["trend"]
    assert len(trend["points"]) == 1
    assert trend["pct_change"] is None
    assert trend["is_all_time_low"] is True


def test_fields_and_pct_change(client, auth_headers, db_session, user, retailer):
    w = watch(db_session, user, make_product(db_session, retailer, 1, [50, 40]))
    item = client.get(URL, headers=auth_headers).json()["items"][0]
    assert item["id"] == w.id
    assert item["product"]["id"] == w.product_id
    assert item["retailer"] == {"id": retailer.id, "name": "ShopAlpha", "domain": "shopalpha.mock"}
    assert item["last_scraped_at"] is not None
    assert item["trend"]["pct_change"] == -20.0
    assert item["trend"]["is_all_time_low"] is True


@pytest.mark.parametrize("days", [7, 30])
def test_matches_trends(client, auth_headers, db_session, user, retailer, days):
    prices = [50 + i % 5 for i in range(40)]
    prices[10] = 5000  # outlier
    product = make_product(db_session, retailer, 1, prices)
    watch(db_session, user, product)
    trend = client.get(f"{URL}?days={days}", headers=auth_headers).json()["items"][0]["trend"]
    expected = client.get(
        f"/api/v1/products/{product.id}/trends?days={days}", headers=auth_headers
    ).json()
    assert trend["days"] == days
    assert [p["price"] for p in trend["points"]] == [s["price"] for s in expected["series"]]
    assert [p["date"] for p in trend["points"]] == [s["date"] for s in expected["series"]]
    assert trend["pct_change"] == expected["stats"]["pct_change"]
    assert trend["is_all_time_low"] == expected["stats"]["is_all_time_low"]
    assert all(p["price"] < 1000 for p in trend["points"])


def _count_queries(client, db_session, auth_headers):
    bind = db_session.get_bind()
    statements: list[str] = []

    def on_execute(conn, cursor, statement, *args):
        statements.append(statement)

    event.listen(bind, "before_cursor_execute", on_execute)
    try:
        db_session.expire_all()
        assert client.get(URL, headers=auth_headers).status_code == 200
    finally:
        event.remove(bind, "before_cursor_execute", on_execute)
    return len(statements)


def test_constant_query_count(client, auth_headers, db_session, user, retailer):
    watch(db_session, user, make_product(db_session, retailer, 0, [10, 11, 12]))
    one = _count_queries(client, db_session, auth_headers)
    for n in range(1, 5):
        watch(db_session, user, make_product(db_session, retailer, n, [10, 11, 12]))
    five = _count_queries(client, db_session, auth_headers)
    assert one == five
