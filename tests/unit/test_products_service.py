import pytest

from app.services.products import normalize_url


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("http://shopalpha.mock:8080/items/1", "http://shopalpha.mock:8080/items/1"),
        ("HTTP://ShopAlpha.MOCK:8080/items/1", "http://shopalpha.mock:8080/items/1"),
        ("http://shopalpha.mock:8080/items/1/", "http://shopalpha.mock:8080/items/1"),
        ("http://shopalpha.mock:8080/items/1#reviews", "http://shopalpha.mock:8080/items/1"),
        ("http://shopalpha.mock/", "http://shopalpha.mock"),
        ("http://shopalpha.mock", "http://shopalpha.mock"),
        ("http://shopalpha.mock/Items/A?x=1&y=2", "http://shopalpha.mock/Items/A?x=1&y=2"),
        ("  http://shopalpha.mock/items/1/#top ", "http://shopalpha.mock/items/1"),
        ("http://u:p@shopalpha.mock/a", "http://u:p@shopalpha.mock/a"),
        ("http://[::1]:80/a", "http://[::1]:80/a"),
    ],
)
def test_normalize_url(raw, expected):
    assert normalize_url(raw) == expected


def test_add_product_race_reuses_existing(db_session, user, seed_retailers, monkeypatch):
    from decimal import Decimal

    from sqlalchemy import select

    from app.models import Product, Retailer
    from app.scrapers.base import ScrapeResult
    from app.services import products as svc

    url = "http://shopalpha.mock:8080/items/race"

    def racing_scrape(u, scraper, **kwargs):
        retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "shopalpha.mock"))
        db_session.add(Product(retailer=retailer, url=u, title="Winner"))
        db_session.flush()
        return ScrapeResult(Decimal("5.00"), True, "Loser", "X")

    monkeypatch.setattr(svc, "scrape", racing_scrape)
    product, watch, created = svc.add_product_for_user(db_session, user, url)
    assert created is False
    assert product.title == "Winner"
    assert watch.product_id == product.id


def test_unknown_scraper_key_is_unsupported(db_session, user):
    from app.models import Retailer
    from app.services import products as svc

    db_session.add(
        Retailer(
            name="Ghost",
            domain="ghost.mock",
            scraper_key="nonexistent",
            active=True,
            rate_limit_seconds=1,
        )
    )
    db_session.flush()
    with pytest.raises(svc.AddProductError) as info:
        svc.add_product_for_user(db_session, user, "http://ghost.mock/items/1")
    assert info.value.code == "unsupported_retailer"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("http://a.example/p?utm_source=x&utm_medium=y", "http://a.example/p"),
        ("http://a.example/p?variant=123&utm_campaign=z", "http://a.example/p?variant=123"),
        ("http://a.example/p?fbclid=1&gclid=2&ref=3&ref_=4&tag=5&id=9", "http://a.example/p?id=9"),
        ("http://a.example/p?UTM_Source=x&Ref=1&color=red", "http://a.example/p?color=red"),
        ("http://a.example/p?references=1&tagline=2", "http://a.example/p?references=1&tagline=2"),
        ("http://a.example/p", "http://a.example/p"),
    ],
)
def test_strip_tracking_params(raw, expected):
    from app.services.products import strip_tracking_params

    assert strip_tracking_params(raw) == expected


def test_domain_of_and_find_retailer(db_session, seed_retailers):
    from app.models import Retailer
    from app.services.products import domain_of, find_retailer

    assert domain_of("https://WWW.BestBuy.com/site/x") == "bestbuy.com"
    assert find_retailer(db_session, "bestbuy.com").scraper_key == "bestbuy"
    assert find_retailer(db_session, "m.bestbuy.com").scraper_key == "bestbuy"
    assert find_retailer(db_session, "notbestbuy.com") is None
    db_session.add(
        Retailer(
            name="Deep", domain="shop.bestbuy.com", scraper_key="generic", rate_limit_seconds=5
        )
    )
    db_session.flush()
    assert find_retailer(db_session, "shop.bestbuy.com").name == "Deep"  # longest domain wins


def _stub_scrape(monkeypatch, svc, result=None, error=None):
    from decimal import Decimal

    from app.scrapers.base import ScrapeResult

    def fake(url, scraper, **kwargs):
        if error:
            raise error
        return result or ScrapeResult(Decimal("5.00"), True, "T", "X")

    monkeypatch.setattr(svc, "scrape", fake)


def test_unknown_domain_uses_detect_and_creates_retailer(db_session, user, monkeypatch):
    from decimal import Decimal

    from sqlalchemy import select

    from app.models import Retailer
    from app.scrapers.base import ScrapeResult
    from app.scrapers.registry import Detection, get_scraper_by_key
    from app.services import products as svc

    seen = {}

    def fake_detect(url, *, domain, rate_limit_seconds):
        seen.update(url=url, domain=domain, rate=rate_limit_seconds)
        return Detection(
            get_scraper_by_key("shopalpha"), ScrapeResult(Decimal("9"), None, "T", None)
        )

    monkeypatch.setattr(svc, "detect", fake_detect)
    product, _, created = svc.add_product_for_user(
        db_session, user, "https://www.new-store.example/p/1?utm_source=a#frag"
    )
    assert created and product.in_stock is None
    assert seen == {
        "url": "https://www.new-store.example/p/1",
        "domain": "new-store.example",
        "rate": 5,
    }
    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "new-store.example"))
    assert (retailer.name, retailer.scraper_key, retailer.rate_limit_seconds) == (
        "new-store.example",
        "shopalpha",
        5,
    )
    assert product.retailer_id == retailer.id


def test_detect_failure_persists_nothing(db_session, user, monkeypatch):
    from sqlalchemy import func, select

    from app.models import Product, Retailer
    from app.scrapers.base import ParseError
    from app.services import products as svc

    def boom(url, **kwargs):
        raise ParseError("variants", code="variant_required")

    monkeypatch.setattr(svc, "detect", boom)
    with pytest.raises(svc.AddProductError) as info:
        svc.add_product_for_user(db_session, user, "https://x.example/p")
    assert (info.value.code, info.value.status) == ("variant_required", 400)
    assert db_session.scalar(select(func.count()).select_from(Retailer)) == 0
    assert db_session.scalar(select(func.count()).select_from(Product)) == 0


@pytest.mark.parametrize(
    ("exc", "code", "status"),
    [
        ("fetch:blocked", "blocked", 502),
        ("fetch:fetch_failed", "fetch_failed", 502),
        ("fetch:not_found", "fetch_failed", 502),
        ("fetch:rate_limited", "fetch_failed", 502),
        ("fetch:disallowed_by_robots", "disallowed_by_robots", 400),
        ("fetch:offsite_redirect", "offsite_redirect", 400),
        ("fetch:unsafe_url", "unsafe_url", 400),
        ("fetch:invalid_url", "invalid_url", 400),
        ("parse:no_product_data", "no_product_data", 400),
        ("parse:no_price", "no_price", 400),
        ("parse:ambiguous_price", "ambiguous_price", 400),
        ("parse:variant_required", "variant_required", 400),
        ("parse:unsupported_currency", "unsupported_currency", 400),
        ("parse:parse_failed", "no_product_data", 400),
        ("unsupported:api_key_required", "api_key_required", 400),
    ],
)
def test_map_scrape_error(exc, code, status):
    from app.scrapers.base import ParseError, UnsupportedURLError
    from app.services.fetcher import FetchError
    from app.services.products import map_scrape_error

    kind, value = exc.split(":")
    err = {
        "fetch": lambda: FetchError(value, "raw detail"),
        "parse": lambda: ParseError("raw detail", code=value),
        "unsupported": lambda: UnsupportedURLError("Best Buy needs an API key; see README"),
    }[kind]()
    mapped = map_scrape_error(err)
    assert (mapped.code, mapped.status) == (code, status)
    assert mapped.message and "raw detail" not in mapped.message


def test_map_scrape_error_reraises_unknown():
    from app.services.products import map_scrape_error

    with pytest.raises(RuntimeError):
        map_scrape_error(RuntimeError("x"))


def test_blocked_known_retailer_sets_cooldown(db_session, user, seed_retailers, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select

    from app.models import Retailer
    from app.services import products as svc
    from app.services.fetcher import FetchError

    _stub_scrape(monkeypatch, svc, error=FetchError("blocked", "403", block_reason="HTTP 403"))
    with pytest.raises(svc.AddProductError) as info:
        svc.add_product_for_user(db_session, user, "http://shopalpha.mock:8080/items/b")
    assert (info.value.code, info.value.status) == ("blocked", 502)
    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "shopalpha.mock"))
    assert retailer.block_reason == "HTTP 403"
    assert retailer.blocked_until > datetime.now(UTC) + timedelta(days=6)
    # Later adds are refused without scraping.
    _stub_scrape(monkeypatch, svc, error=AssertionError("must not scrape"))
    with pytest.raises(svc.AddProductError) as again:
        svc.add_product_for_user(db_session, user, "http://shopalpha.mock:8080/items/c")
    assert again.value.code == "blocked" and "retry after" in again.value.message


def test_expired_cooldown_allows_scrape(db_session, user, seed_retailers, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select

    from app.models import Retailer
    from app.services import products as svc

    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "shopalpha.mock"))
    retailer.blocked_until = datetime.now(UTC) - timedelta(minutes=1)
    db_session.flush()
    _stub_scrape(monkeypatch, svc)
    _, _, created = svc.add_product_for_user(db_session, user, "http://shopalpha.mock:8080/items/d")
    assert created


def test_inactive_retailer_message(db_session, user, seed_retailers):
    from sqlalchemy import select

    from app.models import Retailer
    from app.services import products as svc

    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "shopalpha.mock"))
    retailer.active = False
    db_session.flush()
    with pytest.raises(svc.AddProductError) as info:
        svc.add_product_for_user(db_session, user, "http://shopalpha.mock:8080/items/e")
    assert info.value.code == "unsupported_retailer"


def test_integrity_error_without_winner_is_reraised(db_session, user, seed_retailers, monkeypatch):
    from decimal import Decimal

    from sqlalchemy.exc import IntegrityError

    from app.scrapers.base import ScrapeResult
    from app.services import products as svc

    # A NOT NULL violation (not a duplicate URL) leaves no existing row to reuse.
    monkeypatch.setattr(
        svc, "scrape", lambda url, scraper, **kwargs: ScrapeResult(Decimal("5.00"), True, None, "X")
    )
    with pytest.raises(IntegrityError):
        svc.add_product_for_user(db_session, user, "http://shopalpha.mock:8080/items/9")


def test_add_product_sets_schedule_and_passes_retailer(
    db_session, user, seed_retailers, monkeypatch
):
    from datetime import UTC, datetime, timedelta
    from decimal import Decimal

    from app.scrapers.base import ScrapeResult
    from app.services import products as svc
    from app.services import scrape_runs

    seen = {}

    def fake(url, scraper, **kwargs):
        seen.update(kwargs)
        return ScrapeResult(Decimal("5.00"), None, "T", "X")

    monkeypatch.setattr(svc, "scrape", fake)
    monkeypatch.setattr(scrape_runs._random, "uniform", lambda a, b: 0)
    before = datetime.now(UTC)
    product, _, created = svc.add_product_for_user(
        db_session, user, "http://shopalpha.mock:8080/items/sched"
    )
    assert created is True
    assert seen == {"domain": "shopalpha.mock", "rate_limit_seconds": 1}
    assert product.scrape_status == "ok"
    assert product.next_scrape_at - before >= timedelta(minutes=360)
    assert product.next_scrape_at - before < timedelta(minutes=361)
    assert product.snapshots[0].in_stock is None


def test_new_domain_race_reuses_the_winners_retailer(db_session, user, monkeypatch):
    """Another request creates the retailer for this domain while we are scraping."""
    from decimal import Decimal

    from sqlalchemy import func, select

    from app.models import Retailer
    from app.scrapers.base import ScrapeResult
    from app.scrapers.registry import Detection, get_scraper_by_key
    from app.services import products as svc

    def fake_detect(url, *, domain, rate_limit_seconds):
        db_session.add(Retailer(name=domain, domain=domain, scraper_key="generic"))
        db_session.flush()  # the concurrent winner's row
        return Detection(get_scraper_by_key("generic"), ScrapeResult(Decimal("9"), True, "T", None))

    monkeypatch.setattr(svc, "detect", fake_detect)
    product, _, created = svc.add_product_for_user(db_session, user, "https://race.example/p/1")
    winner = db_session.scalar(select(Retailer).where(Retailer.domain == "race.example"))
    assert created and product.retailer_id == winner.id
    count = db_session.scalar(
        select(func.count()).select_from(Retailer).where(Retailer.domain == "race.example")
    )
    assert count == 1
