import pytest
import requests
import responses

from app.config import get_settings
from app.services.robots import RobotsCache, robots_cache
from tests.unit.fetch_support import polite_fixture  # noqa: F401

SITE = "http://shop.example"
ROBOTS = f"{SITE}/robots.txt"


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def robots_calls() -> int:
    return sum(1 for c in responses.calls if c.request.url.endswith("/robots.txt"))


@responses.activate
def test_parses_rules_and_crawl_delay():
    responses.get(
        ROBOTS,
        body="User-agent: *\nDisallow: /private/\nCrawl-delay: 7\n",
        content_type="text/plain",
    )
    ok = robots_cache.check(f"{SITE}/items/1")
    assert ok.allowed and ok.crawl_delay == 7.0
    assert not robots_cache.check(f"{SITE}/private/x").allowed


@responses.activate
def test_priceWatch_token_beats_star_and_star_is_fallback():
    responses.get(
        ROBOTS,
        body=(
            "User-agent: *\nDisallow: /\n\n"
            "User-agent: PriceWatch\nAllow: /items/\nDisallow: /\nCrawl-delay: 3\n"
        ),
        content_type="text/plain",
    )
    decision = robots_cache.check(f"{SITE}/items/1")
    assert decision.allowed and decision.crawl_delay == 3.0
    assert not robots_cache.check(f"{SITE}/other").allowed


@responses.activate
def test_star_group_applies_when_no_priceWatch_group():
    responses.get(
        ROBOTS,
        body="User-agent: OtherBot\nAllow: /\n\nUser-agent: *\nDisallow: /x\nCrawl-delay: 2\n",
        content_type="text/plain",
    )
    assert not robots_cache.check(f"{SITE}/x/1").allowed
    assert robots_cache.check(f"{SITE}/y").crawl_delay == 2.0


@responses.activate
def test_wildcards_and_allow_precedence():
    responses.get(
        ROBOTS,
        body="User-agent: *\nDisallow: /*?session=\nDisallow: /a\nAllow: /a/ok\n",
        content_type="text/plain",
    )
    assert not robots_cache.check(f"{SITE}/p?session=1").allowed
    assert robots_cache.check(f"{SITE}/a/ok").allowed
    assert not robots_cache.check(f"{SITE}/a/no").allowed


@responses.activate
@pytest.mark.parametrize("status", [404, 410, 401, 403])
def test_4xx_allows_all(status):
    responses.get(ROBOTS, status=status)
    assert robots_cache.check(f"{SITE}/anything").allowed


@responses.activate
@pytest.mark.parametrize("status", [429, 500, 503])
def test_429_and_5xx_disallow_all(status):
    responses.get(ROBOTS, status=status)
    assert not robots_cache.check(f"{SITE}/anything").allowed


@responses.activate
def test_network_error_disallows_all():
    responses.get(ROBOTS, body=requests.ConnectionError("down"))
    assert not robots_cache.check(f"{SITE}/anything").allowed


@responses.activate
def test_unsafe_robots_host_disallows_all(fake_dns):
    fake_dns["internal.example"] = ["10.0.0.5"]
    assert not robots_cache.check("http://internal.example/x").allowed
    assert robots_calls() == 0


@responses.activate
def test_cached_per_origin_for_configured_hours():
    clock = Clock()
    cache = RobotsCache(clock=clock)
    responses.get(ROBOTS, body="User-agent: *\nDisallow: /a\n", content_type="text/plain")
    cache.check(f"{SITE}/1")
    cache.check(f"{SITE}/2")
    assert robots_calls() == 1
    clock.now = get_settings().ROBOTS_CACHE_HOURS * 3600 - 1
    cache.check(f"{SITE}/3")
    assert robots_calls() == 1
    clock.now = get_settings().ROBOTS_CACHE_HOURS * 3600 + 1
    cache.check(f"{SITE}/4")
    assert robots_calls() == 2


@responses.activate
def test_cache_key_is_scheme_and_netloc():
    responses.get(ROBOTS, status=404)
    responses.get("https://shop.example/robots.txt", status=404)
    responses.get("http://shop.example:8080/robots.txt", status=404)
    robots_cache.check(f"{SITE}/1")
    robots_cache.check("https://shop.example/1")
    robots_cache.check("http://shop.example:8080/1")
    assert robots_calls() == 3


@responses.activate
def test_failure_cached_one_hour_then_refetched():
    clock = Clock()
    cache = RobotsCache(clock=clock)
    responses.get(ROBOTS, status=503)
    responses.get(ROBOTS, body="User-agent: *\nAllow: /\n", content_type="text/plain")
    assert not cache.check(f"{SITE}/1").allowed
    clock.now = 3599
    assert not cache.check(f"{SITE}/1").allowed
    assert robots_calls() == 1
    clock.now = 3601
    assert cache.check(f"{SITE}/1").allowed
    assert robots_calls() == 2


@responses.activate
def test_clear_forces_refetch():
    responses.get(ROBOTS, status=404)
    robots_cache.check(f"{SITE}/1")
    robots_cache.clear()
    robots_cache.check(f"{SITE}/1")
    assert robots_calls() == 2


@responses.activate
def test_follows_redirects_for_robots():
    responses.get(ROBOTS, status=301, headers={"Location": "http://other.example/robots.txt"})
    responses.get(
        "http://other.example/robots.txt",
        body="User-agent: *\nDisallow: /\n",
        content_type="text/plain",
    )
    assert not robots_cache.check(f"{SITE}/1").allowed


@responses.activate
def test_redirect_loop_disallows_all():
    responses.get(ROBOTS, status=302, headers={"Location": ROBOTS})
    assert not robots_cache.check(f"{SITE}/1").allowed


@responses.activate
def test_oversized_robots_truncated():
    rules = "User-agent: *\nDisallow: /early\n" + "# pad\n" * 120_000 + "Disallow: /late\n"
    responses.get(ROBOTS, body=rules, content_type="text/plain")
    assert not robots_cache.check(f"{SITE}/early").allowed
    assert robots_cache.check(f"{SITE}/late").allowed


@responses.activate
def test_robots_request_uses_identity_and_limiter(polite):
    responses.get(ROBOTS, status=404)
    robots_cache.check("http://www.shop.example/x", domain="shop.example", rate_limit_seconds=5)
    request = responses.calls[0].request
    assert request.headers["User-Agent"] == get_settings().SCRAPER_USER_AGENT
    assert polite.limiter.waits == [("shop.example", 5)]


@responses.activate
def test_limiter_domain_defaults_to_host_without_www(polite):
    responses.get("http://www.shop.example/robots.txt", status=404)
    robots_cache.check("http://www.shop.example/x")
    assert polite.limiter.waits == [("shop.example", 0.0)]
