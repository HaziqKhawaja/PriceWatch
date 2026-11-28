from decimal import Decimal

import pytest

from app import cli
from app.scrapers.base import BaseScraper, ParseError, ScrapeResult, UnsupportedURLError
from app.scrapers.registry import Detection
from app.services.fetcher import FetchError
from app.services.robots import RobotsDecision

URL = "https://shop.example.com/products/widget"


class FakeScraper(BaseScraper):
    key = "fake"
    domain = None

    def parse(self, html):  # pragma: no cover - never fetched
        raise NotImplementedError


@pytest.fixture
def robots(monkeypatch):
    state = {"decision": RobotsDecision(allowed=True, crawl_delay=2.0)}
    monkeypatch.setattr(cli.robots_cache, "check", lambda *a, **k: state["decision"])
    return state


@pytest.fixture(autouse=True)
def no_db_retailer(monkeypatch):
    monkeypatch.setattr(cli, "_known_retailer", lambda domain: None)


def result(in_stock=True):
    return ScrapeResult(Decimal("19.99"), in_stock, "Widget", "W-1")


def test_detect_success(monkeypatch, robots, capsys):
    monkeypatch.setattr(cli, "get_scraper_for_url", lambda url: None)
    seen = {}

    def fake_detect(url, *, domain, rate_limit_seconds):
        seen.update(url=url, domain=domain, rate=rate_limit_seconds)
        return Detection(FakeScraper(), result())

    monkeypatch.setattr(cli, "detect", fake_detect)
    assert cli.main(["check_url", URL + "?utm_source=x"]) == 0
    out = capsys.readouterr().out
    assert seen == {"url": URL, "domain": "shop.example.com", "rate": 5}
    assert "strategy: fake" in out
    assert "robots: allowed (crawl delay: 2s)" in out
    assert "price: 19.99 USD" in out and "in_stock: yes" in out
    assert "title: Widget" in out and "external_id: W-1" in out


@pytest.mark.parametrize(
    ("url", "currency", "expected"),
    [
        (URL, "CAD", "CAD"),
        (URL, None, "USD"),
        ("https://shop.example.ca/p/1", None, "CAD"),
    ],
)
def test_currency_resolved(monkeypatch, robots, capsys, url, currency, expected):
    monkeypatch.setattr(cli, "get_scraper_for_url", lambda u: None)
    res = ScrapeResult(Decimal("19.99"), True, "Widget", "W-1", currency)
    monkeypatch.setattr(cli, "detect", lambda *a, **k: Detection(FakeScraper(), res))
    assert cli.main(["check_url", url]) == 0
    assert f"price: 19.99 {expected}" in capsys.readouterr().out


@pytest.mark.parametrize(("stock", "text"), [(None, "unknown"), (False, "no")])
def test_stock_rendering(monkeypatch, robots, capsys, stock, text):
    monkeypatch.setattr(cli, "get_scraper_for_url", lambda url: None)
    monkeypatch.setattr(
        cli,
        "detect",
        lambda *a, **k: Detection(FakeScraper(), ScrapeResult(Decimal(5), stock, "T", None)),
    )
    robots["decision"] = RobotsDecision(allowed=True)
    assert cli.check_url(URL) == 0
    out = capsys.readouterr().out
    assert f"in_stock: {text}" in out
    assert "crawl delay: none" in out and "external_id: -" in out


def test_domain_bound_scraper_used_without_detect(monkeypatch, robots, capsys):
    scraper = FakeScraper()
    monkeypatch.setattr(cli, "get_scraper_for_url", lambda url: scraper)
    monkeypatch.setattr(cli, "detect", lambda *a, **k: pytest.fail("detect must not run"))
    calls = {}

    def fake_scrape(url, s, **kwargs):
        calls.update(kwargs)
        return result()

    monkeypatch.setattr(cli, "scrape", fake_scrape)
    assert cli.check_url(URL) == 0
    assert calls == {"domain": "shop.example.com", "rate_limit_seconds": 5}


def test_known_retailer_uses_its_scraper_and_rate_limit(monkeypatch, robots, capsys):
    class R:
        domain = "example.com"
        rate_limit_seconds = 9
        scraper_key = "fake"

    monkeypatch.setattr(cli, "_known_retailer", lambda domain: R())
    monkeypatch.setattr(cli, "get_scraper_by_key", lambda key: FakeScraper())
    calls = {}
    monkeypatch.setattr(cli, "scrape", lambda url, s, **kw: calls.update(kw) or result())
    assert cli.check_url(URL) == 0
    assert calls == {"domain": "example.com", "rate_limit_seconds": 9}


def test_known_retailer_with_missing_scraper(monkeypatch, robots, capsys):
    class R:
        domain = "example.com"
        rate_limit_seconds = 9
        scraper_key = "gone"

    monkeypatch.setattr(cli, "_known_retailer", lambda domain: R())
    assert cli.check_url(URL) == 1
    assert "unsupported_retailer" in capsys.readouterr().out


def test_robots_disallowed(monkeypatch, robots, capsys):
    robots["decision"] = RobotsDecision(allowed=False)
    monkeypatch.setattr(cli, "get_scraper_for_url", lambda url: None)
    monkeypatch.setattr(cli, "detect", lambda *a, **k: pytest.fail("must not fetch"))
    assert cli.check_url(URL) == 1
    out = capsys.readouterr().out
    assert "robots: disallowed" in out and "error: disallowed_by_robots" in out


@pytest.mark.parametrize(
    ("exc", "code"),
    [
        (ParseError("x", code="no_price"), "no_price"),
        (FetchError("blocked", "403"), "blocked"),
        (UnsupportedURLError("Best Buy needs an API key; see README"), "api_key_required"),
    ],
)
def test_rejections_exit_1(monkeypatch, robots, capsys, exc, code):
    monkeypatch.setattr(cli, "get_scraper_for_url", lambda url: None)

    def boom(*a, **k):
        raise exc

    monkeypatch.setattr(cli, "detect", boom)
    assert cli.check_url(URL) == 1
    assert f"error: {code}:" in capsys.readouterr().out


def test_unexpected_errors_propagate(monkeypatch, robots):
    monkeypatch.setattr(cli, "get_scraper_for_url", lambda url: None)
    monkeypatch.setattr(cli, "detect", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("bug")))
    with pytest.raises(RuntimeError):
        cli.check_url(URL)


@pytest.mark.parametrize(
    ("url", "code"),
    [("ftp://x.example/p", "invalid_url"), ("http://localhost/p", "unsafe_url")],
)
def test_url_validation(capsys, url, code):
    assert cli.check_url(url) == 1
    assert f"error: {code}:" in capsys.readouterr().out


def test_known_retailer_lookup_reads_db(db_session, seed_retailers, monkeypatch):
    from sqlalchemy.orm import sessionmaker

    factory = sessionmaker(bind=db_session.get_bind(), join_transaction_mode="create_savepoint")
    monkeypatch.setattr(cli, "SessionLocal", factory)
    monkeypatch.undo()  # drop the autouse stub for _known_retailer
    monkeypatch.setattr(cli, "SessionLocal", factory)
    found = cli._known_retailer("bestbuy.com")
    assert found.scraper_key == "bestbuy"
    assert cli._known_retailer("nope.example") is None


def test_known_retailer_lookup_tolerates_missing_db(monkeypatch):
    from sqlalchemy.exc import OperationalError

    monkeypatch.undo()

    class Broken:
        def __enter__(self):
            raise OperationalError("x", {}, Exception("down"))

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(cli, "SessionLocal", lambda: Broken())
    assert cli._known_retailer("bestbuy.com") is None
