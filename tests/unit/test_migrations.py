from alembic import command
from sqlalchemy import Engine, inspect

from tests.conftest import alembic_config

EXPECTED_TABLES = {
    "users",
    "retailers",
    "products",
    "price_snapshots",
    "watches",
    "notifications",
    "scrape_runs",
}


def test_downgrade_base_then_upgrade_head(engine: Engine) -> None:
    config = alembic_config(engine.url.render_as_string(hide_password=False))
    engine.dispose()
    try:
        command.downgrade(config, "base")
        assert not EXPECTED_TABLES & set(inspect(engine).get_table_names())
    finally:
        command.upgrade(config, "head")
        engine.dispose()

    assert EXPECTED_TABLES <= set(inspect(engine).get_table_names())


def test_0003_downgrade_fills_null_stock_and_upgrades_again(engine: Engine) -> None:
    from sqlalchemy import text

    config = alembic_config(engine.url.render_as_string(hide_password=False))
    engine.dispose()
    try:
        command.upgrade(config, "head")
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO retailers (name, domain, scraper_key) "
                    "VALUES ('M', 'mig.mock', 'x')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO products (retailer_id, url, title) "
                    "SELECT id, 'http://mig.mock/1', 'T' FROM retailers WHERE domain = 'mig.mock'"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO price_snapshots (product_id, price, in_stock) "
                    "SELECT id, 1, NULL FROM products WHERE url = 'http://mig.mock/1'"
                )
            )
        command.downgrade(config, "0002")
        engine.dispose()
        cols = {c["name"] for c in inspect(engine).get_columns("products")}
        assert "next_scrape_at" not in cols
        with engine.connect() as conn:
            stock = conn.execute(text("SELECT in_stock FROM price_snapshots WHERE price = 1"))
            assert stock.scalar() is False
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM products WHERE url = 'http://mig.mock/1'"))
            conn.execute(text("DELETE FROM retailers WHERE domain = 'mig.mock'"))
        command.upgrade(config, "head")
        engine.dispose()

    cols = {c["name"] for c in inspect(engine).get_columns("products")}
    assert {"scrape_status", "next_scrape_at", "consecutive_failures"} <= cols


def test_0004_adds_currency_with_usd_default_and_check(engine: Engine) -> None:
    import pytest
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO retailers (name, domain, scraper_key) VALUES ('C', 'cur.mock', 'x')")
        )
        conn.execute(
            text(
                "INSERT INTO products (retailer_id, url, title) "
                "SELECT id, 'http://cur.mock/1', 'T' FROM retailers WHERE domain = 'cur.mock'"
            )
        )
        assert conn.scalar(text("SELECT currency FROM products WHERE title = 'T'")) == "USD"
        conn.execute(text("DELETE FROM products WHERE title = 'T'"))
        conn.execute(text("DELETE FROM retailers WHERE domain = 'cur.mock'"))
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(
            text("INSERT INTO retailers (name, domain, scraper_key) VALUES ('C', 'cur2.mock', 'x')")
        )
        conn.execute(
            text(
                "INSERT INTO products (retailer_id, url, title, currency) "
                "SELECT id, 'http://cur2.mock/1', 'T', 'EUR' FROM retailers "
                "WHERE domain = 'cur2.mock'"
            )
        )
