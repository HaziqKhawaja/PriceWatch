import logging
from datetime import UTC, datetime, timedelta

import pytest
import requests
import responses
from sqlalchemy import select

from app.config import get_settings
from app.models import Retailer
from app.services import site_suggest as svc

URL = "/api/v1/discover/suggest"
IMG_PREFIX = "/api/v1/images/"
KEY = "sk_supersecret"


def row(name, domain, logo="https://img.logo.dev/x.com?token=pk_1"):
    return {"object": "search_result", "name": name, "domain": domain, "logo_url": logo}


@pytest.fixture
def logodev(monkeypatch):
    monkeypatch.setenv("SITE_SUGGEST_PROVIDER", "logodev")
    monkeypatch.setenv("SITE_SUGGEST_API_KEY", KEY)
    get_settings.cache_clear()
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        yield rsps
    monkeypatch.undo()
    get_settings.cache_clear()


def provider_returns(rsps, *rows, **kwargs):
    rsps.get(svc.LOGODEV_SEARCH_URL, json={"data": list(rows)}, **kwargs)


def get(client, auth_headers, q):
    return client.get(URL, params={"q": q}, headers=auth_headers)


def domains(response):
    return [s["domain"] for s in response.json()["suggestions"]]


def test_requires_auth(client):
    assert client.get(URL, params={"q": "anker"}).status_code == 401


@pytest.mark.parametrize("q", ["a", "x" * 65, " a ", ""])
def test_422(client, auth_headers, q):
    assert get(client, auth_headers, q).status_code == 422


def test_none_provider_known_only(client, auth_headers, seed_retailers, monkeypatch):
    monkeypatch.setenv("SCRAPER_ALLOWED_HOSTS", "")  # compose sets the mock hosts
    get_settings.cache_clear()
    try:
        r = get(client, auth_headers, "shop")
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert r.status_code == 200
    assert r.json() == {
        "provider": "none",
        "suggestions": [
            {
                "name": "ShopAlpha",
                "domain": "shopalpha.mock",
                "url": "https://shopalpha.mock/",
                "logo_url": None,
                "region": None,
                "source": "known",
            }
        ],
    }


def test_mock_hosts_get_port(client, auth_headers, seed_retailers, monkeypatch):
    monkeypatch.setenv("SCRAPER_ALLOWED_HOSTS", "shopalpha.mock")
    get_settings.cache_clear()
    try:
        r = get(client, auth_headers, "SHOPALPHA")
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert r.json()["suggestions"][0]["url"] == "http://shopalpha.mock:8080/"


def test_known_excludes_unusable(client, auth_headers, db_session, seed_retailers):
    def retailer(domain):
        return db_session.scalar(select(Retailer).where(Retailer.domain == domain))

    retailer("walmart.com").blocked_until = datetime.now(UTC) + timedelta(days=1)
    retailer("target.com").active = False
    db_session.flush()
    for q in ("amazon", "bestbuy", "best", "walmart", "target"):
        assert domains(get(client, auth_headers, q)) == [], q
    assert domains(get(client, auth_headers, "betamart")) == ["betamart.mock"]
    assert domains(get(client, auth_headers, "betamart.m")) == ["betamart.mock"]
    # LIKE wildcards are escaped
    assert domains(get(client, auth_headers, "%%")) == []
    assert domains(get(client, auth_headers, "b_tamart")) == []


def test_url_like_returns_empty_without_limiter_or_provider(client, auth_headers, logodev):
    for q in ("anker.com", "https://anker.com/x", "Anker.Com/p"):
        r = get(client, auth_headers, q)
        assert r.status_code == 200
        assert r.json() == {"suggestions": [], "provider": "logodev"}
    assert len(logodev.calls) == 0
    assert svc.suggest_hits._hits == {}


def test_logodev_external_results(client, auth_headers, logodev):
    provider_returns(logodev, row("Anker", "www.Anker.com"), row("Anker Canada", "anker.ca"))
    r = get(client, auth_headers, "anker")
    body = r.json()
    assert body["provider"] == "logodev"
    first, second = body["suggestions"]
    assert first["name"] == "Anker"
    assert first["domain"] == "anker.com"
    assert first["url"] == "https://anker.com/"
    assert first["source"] == "external"
    assert first["region"] is None
    assert first["logo_url"].startswith(IMG_PREFIX)
    assert second["region"] == "CA"
    assert KEY not in r.text
    assert "logo.dev" not in first["logo_url"]


def test_eligibility_filter(client, auth_headers, logodev):
    provider_returns(
        logodev,
        row("Amazon", "amazon.ca"),
        row("Amazon", "amazon.co.uk"),
        row("Amazon", "www.amazon.com"),
        row("Amazon Basics", "amazon.com.au"),
        row("Amazon Shop", "amazonshop.com"),
        row("Amazon DE", "amazon.de"),
        row("Amazon", "shop.example.co.uk"),
        row("Amazon Au", "amazonau.com.au"),
        row("Amazon", "bad domain.com"),
        row("Amazon", "-bad.com"),
        row("Amazon", "nodot"),
        row("Amazon Art", "amazonart.us"),
        row("Amazon Dupe", "amazonshop.com"),
        row("Amazon Sub", "m.amazonshop.com"),
        row("Amazon FB", "facebook.com"),
        row("Amazon Gen", "amazongen.store"),
        row("Amazon Tech", "amazontech.io"),
    )
    r = get(client, auth_headers, "amazon")
    assert domains(r) == ["amazonshop.com", "amazonart.us", "amazongen.store", "amazontech.io"]
    assert r.json()["suggestions"][1]["region"] == "US"


def test_denylist_other_entries(client, auth_headers, logodev):
    provider_returns(
        logodev, row("Ebay", "ebay.de"), row("Ebay", "ebay.com"), row("Etsy", "etsy.com")
    )
    assert domains(get(client, auth_headers, "ebay")) == []
    assert domains(get(client, auth_headers, "etsy")) == []


def test_generic_cctld_kept(client, auth_headers, logodev):
    provider_returns(logodev, row("Zed", "zed.io"), row("Zed", "zed.co.uk"), row("Zed", "zed.ca"))
    assert domains(get(client, auth_headers, "zed")) == ["zed.io", "zed.ca"]


def test_brand_match(client, auth_headers, logodev):
    provider_returns(
        logodev,
        row("Best Buy", "bestbuy.com"),
        row("Anker Innovations", "anker.com"),
        row("Soundcore", "anker-store.com"),
        row("Other", "other.com"),
    )
    assert domains(get(client, auth_headers, "anker")) == ["anker.com", "anker-store.com"]
    assert domains(get(client, auth_headers, "Anker-")) == ["anker.com", "anker-store.com"]
    assert domains(get(client, auth_headers, "--")) == []  # nothing alphanumeric to match


def test_walmart_merges_known_and_takes_logo(client, auth_headers, logodev, seed_retailers):
    provider_returns(logodev, row("Walmart", "walmart.com"), row("Walmart Canada", "walmart.ca"))
    body = get(client, auth_headers, "walmart").json()
    known, external = body["suggestions"]
    assert known["source"] == "known"
    assert known["domain"] == "walmart.com"
    assert known["logo_url"].startswith(IMG_PREFIX)
    assert external["domain"] == "walmart.ca"
    assert external["source"] == "external"


def test_known_first_and_cap(client, auth_headers, logodev, db_session):
    for i in range(3):
        db_session.add(Retailer(name=f"Zeta{i}", domain=f"zeta{i}.com", scraper_key="generic"))
    db_session.flush()
    provider_returns(logodev, *[row(f"Zeta ext {i}", f"zeta-ext{i}.com") for i in range(10)])
    got = domains(get(client, auth_headers, "zeta"))
    assert got[:3] == ["zeta0.com", "zeta1.com", "zeta2.com"]
    assert len(got) == 8


def test_external_hit_for_unusable_retailer_dropped(client, auth_headers, logodev, db_session):
    db_session.add(Retailer(name="Anker", domain="anker.com", scraper_key="generic", active=False))
    db_session.flush()
    provider_returns(logodev, row("Anker", "anker.com"), row("Anker", "shop.anker.com"))
    assert domains(get(client, auth_headers, "anker")) == []


def test_insecure_logo_dropped(client, auth_headers, logodev):
    provider_returns(logodev, row("Zed", "zed.com", logo="http://insecure/x.png"))
    assert get(client, auth_headers, "zed").json()["suggestions"][0]["logo_url"] is None


@pytest.mark.parametrize(
    "kwargs",
    [
        {"status": 401},
        {"status": 402},
        {"status": 429},
        {"status": 500},
        {"body": "nope"},
        {"body": requests.Timeout("slow q=betamart")},
        {"body": requests.ConnectionError("down")},
    ],
)
def test_provider_failure_known_only(client, auth_headers, logodev, seed_retailers, caplog, kwargs):
    logodev.get(svc.LOGODEV_SEARCH_URL, **kwargs)
    with caplog.at_level(logging.DEBUG, logger="app"):
        r = get(client, auth_headers, "betamart")
    assert r.status_code == 200
    assert domains(r) == ["betamart.mock"]
    assert r.json()["provider"] == "logodev"
    assert "betamart" not in caplog.text.lower()
    assert KEY not in caplog.text
    assert svc.suggest_cache.get("betamart") is None  # failures are not cached


def test_key_and_query_never_logged(client, auth_headers, logodev, caplog):
    provider_returns(logodev, row("Zorblax", "zorblax.com"))
    with caplog.at_level(logging.DEBUG, logger="app"):
        r = get(client, auth_headers, "zorblax")
    assert KEY not in caplog.text
    assert "zorblax" not in caplog.text.lower()
    assert KEY not in r.text


def test_logodev_without_key_behaves_as_none(client, auth_headers, monkeypatch, seed_retailers):
    monkeypatch.setenv("SITE_SUGGEST_PROVIDER", "logodev")
    monkeypatch.setenv("SITE_SUGGEST_API_KEY", "")
    get_settings.cache_clear()
    try:
        body = get(client, auth_headers, "betamart").json()
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert body["provider"] == "none"
    assert [s["domain"] for s in body["suggestions"]] == ["betamart.mock"]


def test_cache_hit_and_usability_recheck(client, auth_headers, logodev, db_session):
    provider_returns(logodev, row("Zed", "zed.com"))
    assert domains(get(client, auth_headers, "zed")) == ["zed.com"]
    assert domains(get(client, auth_headers, "  ZED ")) == ["zed.com"]
    assert len(logodev.calls) == 1  # second served from cache
    db_session.add(Retailer(name="Zed", domain="zed.com", scraper_key="generic", active=False))
    db_session.flush()
    assert domains(get(client, auth_headers, "zed")) == []
    assert len(logodev.calls) == 1


def test_cache_expiry(client, auth_headers, logodev, monkeypatch):
    now = [0.0]
    monkeypatch.setattr(svc, "suggest_cache", svc.SuggestCache(clock=lambda: now[0]))
    provider_returns(logodev, row("Zed", "zed.com"))
    get(client, auth_headers, "zed")
    now[0] = 24 * 3600 + 1
    get(client, auth_headers, "zed")
    assert len(logodev.calls) == 2


def test_rate_limit(client, auth_headers, monkeypatch, seed_retailers):
    monkeypatch.setenv("SITE_SUGGEST_RATE_LIMIT_PER_MINUTE", "2")
    get_settings.cache_clear()
    try:
        assert get(client, auth_headers, "shop").status_code == 200
        assert get(client, auth_headers, "shop").status_code == 200
        assert get(client, auth_headers, "shop.com").status_code == 200  # URL-like is free
        r = get(client, auth_headers, "shop")
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert r.status_code == 429
    assert r.json()["detail"] == {
        "code": "rate_limited",
        "message": "Too many store searches. Try again in 1 minute.",
    }
    assert 1 <= int(r.headers["Retry-After"]) <= 60


def test_access_log_query_is_redacted():
    def render(path):
        record = logging.LogRecord(
            "uvicorn.access",
            logging.INFO,
            "",
            0,
            '%s - "%s %s HTTP/%s" %d',
            ("1.2.3.4:5", "GET", path, "1.1", 200),
            None,
        )
        assert svc.RedactSuggestQuery().filter(record)
        return record.getMessage()

    assert "anker" not in render("/api/v1/discover/suggest?q=anker")
    assert render("/api/v1/discover/suggest?q=anker").endswith("200")
    assert "q=x" in render("/api/v1/products?q=x")
    assert "/discover/suggest HTTP" in render("/api/v1/discover/suggest")


def test_rate_limited_message_plural():
    assert svc.SuggestRateLimited(61).message.endswith("2 minutes.")
