from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.models import Retailer
from app.scrapers.base import ParseError, ScrapeResult
from app.scrapers.registry import Detection
from app.services import discovery as svc
from app.services.fetcher import FetchError, FetchResponse


class Clock:
    def __init__(self, now: float = 0.0):
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_deadline_allows_only_with_spacing_plus_one_second():
    clock = Clock()
    deadline = svc.Deadline(20, clock)
    assert deadline.allows(5)
    clock.now = 14
    assert deadline.allows(5) and deadline.remaining() == 6
    clock.now = 14.5
    assert not deadline.allows(5)
    clock.now = 19.5
    assert deadline.allows(0) is False
    clock.now = 25
    assert deadline.remaining() < 0


def record(user_id=1, url="https://a.example/", rid="r1", expires=None):
    now = datetime.now(UTC)
    return svc.DiscoveryRecord(
        id=rid,
        user_id=user_id,
        source_url=url,
        domain="a.example",
        strategy=None,
        total_found=0,
        created_at=now,
        expires_at=expires or now + timedelta(minutes=15),
        items=(),
    )


def test_cache_get_find_and_ownership():
    cache = svc.DiscoveryCache()
    cache.put(record())
    assert cache.get("r1", 1).id == "r1"
    assert cache.get("r1", 2) is None
    assert cache.get("nope", 1) is None
    assert cache.find(1, "https://a.example/").id == "r1"
    assert cache.find(2, "https://a.example/") is None


def test_cache_expiry_uses_the_clock():
    now = [datetime(2026, 1, 1, tzinfo=UTC)]
    cache = svc.DiscoveryCache(clock=lambda: now[0])
    cache.put(record(expires=now[0] + timedelta(minutes=15)))
    now[0] += timedelta(minutes=14, seconds=59)
    assert cache.get("r1", 1) is not None
    now[0] += timedelta(seconds=2)
    assert cache.get("r1", 1) is None
    assert cache.find(1, "https://a.example/") is None


def test_cache_put_purges_expired_entries():
    now = [datetime(2026, 1, 1, tzinfo=UTC)]
    cache = svc.DiscoveryCache(clock=lambda: now[0])
    cache.put(record(rid="old", url="https://old.example/", expires=now[0] + timedelta(minutes=1)))
    now[0] += timedelta(minutes=2)
    cache.put(record(rid="new", expires=now[0] + timedelta(minutes=15)))
    assert cache.find(1, "https://old.example/") is None
    assert cache.get("new", 1) is not None


def test_cache_lru_eviction_keeps_recently_used():
    cache = svc.DiscoveryCache(max_entries=2)
    cache.put(record(rid="a", url="https://a.example/1"))
    cache.put(record(rid="b", url="https://a.example/2"))
    assert cache.get("a", 1) is not None  # touch a
    cache.put(record(rid="c", url="https://a.example/3"))
    assert cache.get("b", 1) is None
    assert cache.get("a", 1) is not None and cache.get("c", 1) is not None
    assert cache.find(1, "https://a.example/2") is None


def test_cache_url_index_points_at_latest_record():
    cache = svc.DiscoveryCache()
    cache.put(record(rid="one"))
    cache.put(record(rid="two"))
    assert cache.find(1, "https://a.example/").id == "two"
    cache.clear()
    assert cache.get("two", 1) is None


# --- pipeline with a fake clock and fake fetch ---------------------------------------------

LIST_URL = "https://shop.example/shop"


def html_response(url, body):
    return FetchResponse(url=url, status=200, headers={}, text=body)


def url_only_listing(count):
    import json

    elements = [{"@type": "ListItem", "url": f"/products/{n}"} for n in range(count)]
    data = {"@type": "ItemList", "itemListElement": elements}
    return f'<script type="application/ld+json">{json.dumps(data)}</script>'


@pytest.fixture
def fake_net(monkeypatch):
    """fetch() serves the listing page (1s per call); detect() costs its spacing (5s)."""
    clock = Clock()
    calls = []

    def fake_fetch(url, *, domain, rate_limit_seconds, expect="html", check_robots=True):
        calls.append(url)
        clock.now += 1
        if url == LIST_URL:
            return html_response(url, url_only_listing(40))
        raise FetchError("not_found", "nope")

    def fake_detect(url, *, domain, rate_limit_seconds):
        calls.append(url)
        clock.now += rate_limit_seconds
        scraper = svc.get_scraper_by_key("generic")
        return Detection(scraper, ScrapeResult(Decimal("5.00"), True, f"P {url[-2:]}", None))

    monkeypatch.setattr(svc, "fetch", fake_fetch)
    monkeypatch.setattr(svc, "detect", fake_detect)
    monkeypatch.setattr(svc.robots_cache, "sitemaps", lambda *a, **k: [])
    return clock, calls


def test_deadline_stops_enrichment_before_overshooting(db_session, user, fake_net):
    clock, calls = fake_net
    record = svc.discover(db_session, user, LIST_URL, clock=clock)
    # budget 20s: page fetch (1s) leaves 19; each enrichment costs 5s and needs 6s of headroom.
    # Starts at t=1,6,11 (remaining 19,14,9); a 4th at t=16 (remaining 4 < 6) is refused.
    # The rest stay in the result, unpriced, after the three priced ones.
    assert len(record.items) == 40
    assert clock.now <= 20
    assert [i.price for i in record.items[:3]] == [Decimal("5.00")] * 3
    assert all(i.price is None for i in record.items[3:])
    assert record.items[3].title == "3"  # URL-derived
    assert record.total_found == 40 and record.truncated is False
    assert record.strategy == "structured_data"
    assert [c for c in calls if c != LIST_URL][0].endswith("/products/0")
    assert len([c for c in calls if c != LIST_URL]) == 3


def test_deadline_before_any_enrichment_keeps_everything_unpriced(
    db_session, user, fake_net, monkeypatch
):
    clock, calls = fake_net
    monkeypatch.setenv("DISCOVERY_BUDGET_SECONDS", "3")
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        record = svc.discover(db_session, user, LIST_URL, clock=clock)
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert len(record.items) == 40 and record.strategy == "structured_data"
    assert all(i.price is None for i in record.items)
    assert calls == [LIST_URL]


def test_enrichment_keeps_failures_unpriced_and_drops_foreign_currency(
    db_session, user, monkeypatch, fake_net
):
    clock, calls = fake_net
    outcomes = iter(
        [
            ParseError("x", code="no_product_data"),
            ParseError("x", code="unsupported_currency"),
            ScrapeResult(Decimal("5.00"), None, "Ok", "e", currency="EUR"),
            ScrapeResult(Decimal("7.00"), None, "Fine", "e", currency=None),
        ]
    )

    def detect(url, *, domain, rate_limit_seconds):
        outcome = next(outcomes)
        if isinstance(outcome, Exception):
            raise outcome
        return Detection(svc.get_scraper_by_key("generic"), outcome)

    monkeypatch.setattr(svc, "detect", detect)
    monkeypatch.setattr(svc, "fetch", lambda url, **k: html_response(url, url_only_listing(4)))
    record = svc.discover(db_session, user, LIST_URL, clock=lambda: 0.0)
    assert [(i.title, i.currency, i.price) for i in record.items] == [
        ("Fine", "USD", Decimal("7.00")),
        ("0", "USD", None),
    ]


def test_known_retailer_enrichment_marks_cooldown_on_block(db_session, user, monkeypatch):
    retailer = Retailer(
        name="Known",
        domain="shop.example",
        scraper_key="generic",
        active=True,
        rate_limit_seconds=2,
    )
    db_session.add(retailer)
    db_session.flush()
    seen = {}

    calls = []

    def fake_scrape(url, scraper, *, domain, rate_limit_seconds):
        calls.append(url)
        seen["spacing"] = rate_limit_seconds
        raise FetchError("blocked", "captcha", block_reason="px")

    monkeypatch.setattr(svc, "scrape", fake_scrape)
    monkeypatch.setattr(svc, "fetch", lambda url, **k: html_response(url, url_only_listing(3)))
    monkeypatch.setattr(svc.robots_cache, "sitemaps", lambda *a, **k: [])
    record = svc.discover(db_session, user, LIST_URL)
    assert [i.price for i in record.items] == [None] * 3  # unpriced, and enrichment stopped
    assert seen["spacing"] == 2
    assert retailer.blocked_until is not None and retailer.block_reason == "px"
    assert len(calls) == 1  # the block ended the run


def test_known_retailer_without_scraper_leaves_items_unpriced(db_session, user, monkeypatch):
    retailer = Retailer(
        name="Known",
        domain="shop.example",
        scraper_key="generic",
        active=True,
        rate_limit_seconds=1,
    )
    db_session.add(retailer)
    db_session.flush()
    real, lookups = svc.get_scraper_by_key, []

    def flaky(key):  # the preflight finds it; enrichment does not
        lookups.append(key)
        return real(key) if len(lookups) == 1 else None

    monkeypatch.setattr(svc, "get_scraper_by_key", flaky)
    monkeypatch.setattr(svc, "fetch", lambda url, **k: html_response(url, url_only_listing(2)))
    monkeypatch.setattr(svc.robots_cache, "sitemaps", lambda *a, **k: [])
    record = svc.discover(db_session, user, LIST_URL)
    assert [i.price for i in record.items] == [None, None]
