import logging
from datetime import UTC, datetime, timedelta

import pytest
import requests
import responses

from app.config import get_settings
from app.models import Retailer
from app.services import site_suggest as svc
from app.services.site_suggest import (
    LogoDevProvider,
    NoneProvider,
    ProviderError,
    ProviderHit,
    SuggestCache,
    get_provider,
    looks_like_url_or_domain,
    registrable_domain,
)

DOCS_EXAMPLE = {
    "data": [
        {
            "object": "search_result",
            "name": "Sweetgreen",
            "domain": "sweetgreen.com",
            "logo_url": "https://img.logo.dev/sweetgreen.com?token=pk_abc",
        }
    ],
    "metadata": {"request_id": "req_1"},
}
KEY = "sk_supersecret"


@pytest.fixture
def provider():
    return LogoDevProvider(KEY)


@responses.activate
def test_adapter_parses_docs_example(provider):
    responses.get(svc.LOGODEV_SEARCH_URL, json=DOCS_EXAMPLE)
    assert provider.suggest("sweet") == [
        ProviderHit(
            "Sweetgreen", "sweetgreen.com", "https://img.logo.dev/sweetgreen.com?token=pk_abc"
        )
    ]
    request = responses.calls[0].request
    assert request.headers["Authorization"] == f"Bearer {KEY}"
    assert request.headers["User-Agent"] == "PriceWatch/1.0"
    assert "q=sweet" in request.url
    assert "method=typeahead" in request.url
    assert "limit=10" in request.url


@responses.activate
def test_adapter_empty_and_skips_bad_rows(provider):
    responses.get(svc.LOGODEV_SEARCH_URL, json={"data": []})
    assert provider.suggest("zzz") == []
    responses.replace(
        responses.GET,
        svc.LOGODEV_SEARCH_URL,
        json={"data": ["x", {"name": "A"}, {"name": "B", "domain": "b.com", "logo_url": 3}]},
    )
    assert provider.suggest("b") == [ProviderHit("B", "b.com", None)]


@pytest.mark.parametrize("status", [400, 401, 402, 429, 500])
@responses.activate
def test_adapter_errors(provider, status):
    responses.get(svc.LOGODEV_SEARCH_URL, json={"error": "x"}, status=status)
    with pytest.raises(ProviderError):
        provider.suggest("anker")


@pytest.mark.parametrize("body", ["not json", '{"data": "x"}', '{"nodata": 1}', "[1]"])
@responses.activate
def test_adapter_malformed(provider, body):
    responses.get(svc.LOGODEV_SEARCH_URL, body=body)
    with pytest.raises(ProviderError):
        provider.suggest("anker")


@responses.activate
def test_adapter_timeout_hides_query_and_key(provider):
    responses.get(svc.LOGODEV_SEARCH_URL, body=requests.Timeout(f"timeout for q=secretquery {KEY}"))
    with pytest.raises(ProviderError) as exc:
        provider.suggest("secretquery")
    assert "secretquery" not in str(exc.value)
    assert KEY not in str(exc.value)


def test_get_provider(monkeypatch, caplog):
    from app.config import Settings

    assert isinstance(get_provider(Settings(_env_file=None)), NoneProvider)
    with caplog.at_level(logging.WARNING):
        no_key = get_provider(Settings(_env_file=None, SITE_SUGGEST_PROVIDER="logodev"))
    assert isinstance(no_key, NoneProvider)
    assert "SITE_SUGGEST_API_KEY" in caplog.text
    keyed = Settings(_env_file=None, SITE_SUGGEST_PROVIDER="logodev", SITE_SUGGEST_API_KEY=KEY)
    assert isinstance(get_provider(keyed), LogoDevProvider)
    assert get_settings().SITE_SUGGEST_PROVIDER == "none"


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("anker", False),
        ("best buy", False),
        ("anker.com", True),
        ("Anker.COM/path", True),
        ("https://x", True),
        ("a b.com", False),
        ("st. jude", False),
    ],
)
def test_url_like(q, expected):
    assert looks_like_url_or_domain(q) is expected


@pytest.mark.parametrize(
    ("domain", "expected"),
    [
        ("anker.com", "anker.com"),
        ("shop.anker.com", "anker.com"),
        ("bbc.co.uk", "bbc.co.uk"),
        ("a.b.com.au", "b.com.au"),
        ("x.co.io", "x.co.io"),
    ],
)
def test_registrable_domain(domain, expected):
    assert registrable_domain(domain) == expected


def test_cache_ttl_and_lru():
    now = [0.0]
    cache = SuggestCache(max_entries=2, clock=lambda: now[0])
    hit = [ProviderHit("A", "a.com", None)]
    cache.put("a", hit, 10)
    cache.put("b", hit, 10)
    assert cache.get("a") == hit  # refreshes a
    cache.put("c", hit, 10)  # evicts b
    assert cache.get("b") is None
    assert cache.get("c") == hit
    now[0] = 11
    assert cache.get("a") is None
    cache.clear()
    assert cache.get("c") is None


def test_cache_ttl_uses_settings(db_session, user, monkeypatch):
    class Fake:
        name = "logodev"

        def suggest(self, query):
            return [ProviderHit("Anker", "anker.com", None)]

    monkeypatch.setattr(svc, "get_provider", lambda _s: Fake())
    svc.suggest(db_session, user, "Anker")
    assert svc.suggest_cache.get("anker") is not None


def test_retailer_usability(db_session):
    now = datetime.now(UTC)
    ok = Retailer(name="A", domain="a.com", scraper_key="generic", active=True)
    cooldown = Retailer(
        name="B",
        domain="b.com",
        scraper_key="generic",
        active=True,
        blocked_until=now + timedelta(days=1),
    )
    expired = Retailer(
        name="C",
        domain="c.com",
        scraper_key="generic",
        active=True,
        blocked_until=now - timedelta(days=1),
    )
    inactive = Retailer(name="D", domain="d.com", scraper_key="generic", active=False)
    unknown = Retailer(name="E", domain="e.com", scraper_key="nope", active=True)
    amazon = Retailer(name="F", domain="f.com", scraper_key="amazon", active=True)
    bestbuy = Retailer(name="G", domain="g.com", scraper_key="bestbuy", active=True)
    retailers = (ok, cooldown, expired, inactive, unknown, amazon, bestbuy)
    usable = [svc._is_usable(r) for r in retailers]
    assert usable == [True, False, True, False, False, False, False]
