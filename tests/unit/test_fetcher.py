from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import pytest
import requests
import responses

from app.config import get_settings
from app.services import fetcher
from app.services.fetcher import FetchError, FetchResponse, fetch, parse_retry_after
from tests.unit.fetch_support import polite_fixture, scraper_env_fixture  # noqa: F401

DOMAIN = "shop.example"
URL = f"http://{DOMAIN}/items/1"
ROBOTS = f"http://{DOMAIN}/robots.txt"


def page(url: str = URL, body: str = "<html>ok</html>", **kwargs):
    kwargs.setdefault("content_type", "text/html; charset=utf-8")
    return responses.get(url, body=body, **kwargs)


def do_fetch(url: str = URL, **kwargs) -> FetchResponse:
    kwargs.setdefault("check_robots", False)
    return fetch(url, domain=DOMAIN, rate_limit_seconds=1, **kwargs)


def code_of(url: str = URL, **kwargs) -> FetchError:
    with pytest.raises(FetchError) as info:
        do_fetch(url, **kwargs)
    return info.value


def item_calls() -> list:
    return [c for c in responses.calls if not c.request.url.endswith("/robots.txt")]


# --- success and identity ---------------------------------------------------


@responses.activate
def test_success_returns_response():
    page(headers={"X-Test": "1"})
    result = do_fetch()
    assert result.url == URL
    assert result.status == 200
    assert result.text == "<html>ok</html>"
    assert result.headers["x-test"] == "1"


@responses.activate
def test_request_identity_headers():
    page()
    do_fetch()
    headers = responses.calls[0].request.headers
    assert headers["User-Agent"] == get_settings().SCRAPER_USER_AGENT
    assert headers["User-Agent"].startswith("PriceWatch/1.0")
    assert headers["Accept"] == "text/html,application/xhtml+xml,application/json;q=0.9"
    assert headers["Accept-Language"] == "en-US"
    call = responses.calls[0].request
    assert call.req_kwargs["stream"] is True
    assert call.req_kwargs["timeout"] == get_settings().SCRAPER_TIMEOUT_SECONDS


@responses.activate
def test_user_agent_is_configurable(scraper_env):
    scraper_env(SCRAPER_USER_AGENT="Custom/2.0")
    page()
    do_fetch()
    assert responses.calls[0].request.headers["User-Agent"] == "Custom/2.0"


@responses.activate
def test_cookies_not_kept_between_requests():
    page(headers={"Set-Cookie": "sid=abc; Path=/"})
    do_fetch()
    do_fetch()
    assert "Cookie" not in responses.calls[1].request.headers


def test_session_ignores_environment():
    assert fetcher._session.trust_env is False


# --- URL validation / SSRF --------------------------------------------------


@responses.activate
@pytest.mark.parametrize(
    "url", ["ftp://shop.example/x", "shop.example/x", "http:///x", "http://u:p@shop.example/x"]
)
def test_invalid_url(url):
    error = code_of(url)
    assert error.code == "invalid_url"
    assert len(responses.calls) == 0


@responses.activate
def test_private_ip_literal_is_unsafe():
    with pytest.raises(FetchError) as info:
        fetch("http://127.0.0.1/x", domain="127.0.0.1", rate_limit_seconds=0, check_robots=False)
    assert info.value.code == "unsafe_url"
    assert str(info.value).startswith("URL must not point")
    assert len(responses.calls) == 0


@responses.activate
def test_name_resolving_to_private_ip_is_unsafe(fake_dns):
    fake_dns[DOMAIN] = ["10.0.0.5"]
    assert code_of().code == "unsafe_url"
    assert len(responses.calls) == 0


@responses.activate
def test_allowed_hosts_are_exempt(scraper_env, fake_dns):
    fake_dns[DOMAIN] = ["10.0.0.5"]
    scraper_env(SCRAPER_ALLOWED_HOSTS=DOMAIN)
    page()
    assert do_fetch().status == 200


@responses.activate
def test_connection_time_guard_maps_to_unsafe_url():
    responses.get(URL, body=requests.ConnectionError("Blocked: URL must not point to a private"))
    assert code_of().code == "unsafe_url"
    assert len(responses.calls) == 1


# --- redirects --------------------------------------------------------------


@responses.activate
def test_follows_redirects_and_reports_final_url():
    responses.get(URL, status=301, headers={"Location": "/items/2"})
    page(f"http://{DOMAIN}/items/2", body="two")
    result = do_fetch()
    assert result.url == f"http://{DOMAIN}/items/2"
    assert result.text == "two"


@responses.activate
@pytest.mark.parametrize("target", ["http://www.shop.example/b", "http://m.shop.example/b"])
def test_redirect_to_www_or_subdomain_is_allowed(target):
    responses.get(URL, status=302, headers={"Location": target})
    page(target)
    assert do_fetch().url == target


@responses.activate
def test_www_prefix_on_domain_argument_is_ignored():
    page()
    assert fetch(URL, domain="www.shop.example", rate_limit_seconds=0, check_robots=False)


@responses.activate
@pytest.mark.parametrize(
    "target",
    ["http://other.example/b", "http://notshop.example/b", "http://shop.example.evil.com/b"],
)
def test_offsite_redirect(target):
    responses.get(URL, status=302, headers={"Location": target})
    page(target)
    assert code_of().code == "offsite_redirect"
    assert len(responses.calls) == 1


@responses.activate
def test_redirect_to_private_address_is_unsafe():
    responses.get(URL, status=302, headers={"Location": "http://127.0.0.1/admin"})
    assert code_of().code == "unsafe_url"
    assert len(responses.calls) == 1


@responses.activate
def test_same_domain_redirect_to_private_ip_is_unsafe(fake_dns):
    fake_dns["internal.shop.example"] = ["10.0.0.5"]
    responses.get(URL, status=302, headers={"Location": "http://internal.shop.example/x"})
    assert code_of().code == "unsafe_url"
    assert len(responses.calls) == 1


@responses.activate
def test_redirect_to_bad_scheme_is_invalid():
    responses.get(URL, status=302, headers={"Location": "ftp://shop.example/x"})
    assert code_of().code == "invalid_url"


@responses.activate
def test_max_five_redirects():
    for i in range(6):
        src = URL if i == 0 else f"{URL}/{i}"
        responses.get(src, status=302, headers={"Location": f"{URL}/{i + 1}"})
    page(f"{URL}/6")
    error = code_of()
    assert error.code == "fetch_failed"
    assert "redirects" in str(error)
    assert len(responses.calls) == 6


@responses.activate
def test_exactly_five_redirects_allowed():
    for i in range(5):
        src = URL if i == 0 else f"{URL}/{i}"
        responses.get(src, status=302, headers={"Location": f"{URL}/{i + 1}"})
    page(f"{URL}/5", body="end")
    assert do_fetch().text == "end"


@responses.activate
def test_redirect_without_location_is_failure():
    responses.get(URL, status=302)
    assert code_of().code == "fetch_failed"


@responses.activate
def test_every_hop_checks_robots():
    responses.get(ROBOTS, body="User-agent: *\nDisallow: /b\n", content_type="text/plain")
    responses.get(URL, status=302, headers={"Location": f"http://{DOMAIN}/b"})
    error = code_of(check_robots=True)
    assert error.code == "disallowed_by_robots"
    assert [c.request.url for c in item_calls()] == [URL]


# --- robots -----------------------------------------------------------------


@responses.activate
def test_disallowed_by_robots_makes_no_page_request():
    responses.get(ROBOTS, body="User-agent: PriceWatch\nDisallow: /\n", content_type="text/plain")
    assert code_of(check_robots=True).code == "disallowed_by_robots"
    assert item_calls() == []


@responses.activate
def test_robots_unavailable_blocks_fetch():
    responses.get(ROBOTS, status=500)
    assert code_of(check_robots=True).code == "disallowed_by_robots"


@responses.activate
def test_check_robots_false_skips_robots_txt():
    page()
    do_fetch(check_robots=False)
    assert [c.request.url for c in responses.calls] == [URL]


@responses.activate
def test_robots_allows_and_crawl_delay_raises_spacing(polite):
    responses.get(ROBOTS, body="User-agent: *\nCrawl-delay: 9\n", content_type="text/plain")
    page()
    assert do_fetch(check_robots=True).status == 200
    assert polite.limiter.waits == [(DOMAIN, 1), (DOMAIN, 9.0)]


# --- limits and content type ------------------------------------------------


@responses.activate
def test_body_over_max_bytes_aborts(scraper_env):
    scraper_env(SCRAPER_MAX_BYTES="1000")
    page(body="x" * 1001)
    error = code_of()
    assert error.code == "fetch_failed"
    assert "too large" in str(error)


@responses.activate
def test_body_over_max_bytes_is_cut_when_truncation_allowed(scraper_env):
    scraper_env(SCRAPER_MAX_BYTES="1000")
    page(body="x" * 1001)
    response = do_fetch(allow_truncated=True)
    assert response.truncated is True
    assert len(response.text) == 1000


@responses.activate
def test_small_body_is_not_marked_truncated(scraper_env):
    scraper_env(SCRAPER_MAX_BYTES="1000")
    page(body="x" * 10)
    assert do_fetch(allow_truncated=True).truncated is False


@responses.activate
def test_body_at_max_bytes_is_ok(scraper_env):
    scraper_env(SCRAPER_MAX_BYTES="1000")
    page(body="x" * 1000)
    assert len(do_fetch().text) == 1000


@responses.activate
def test_html_expects_html_content_type():
    responses.get(URL, body="{}", content_type="application/json")
    error = code_of()
    assert error.code == "fetch_failed"
    assert "content type" in str(error)


@responses.activate
def test_xhtml_is_html():
    responses.get(URL, body="<x/>", content_type="application/xhtml+xml")
    assert do_fetch().text == "<x/>"


@responses.activate
def test_missing_content_type_allowed():
    responses.add(responses.GET, URL, body="plain", content_type=None)
    assert do_fetch().text == "plain"
    assert do_fetch(expect="json").text == "plain"


@responses.activate
def test_json_expectation():
    responses.get(URL, body="{}", content_type="application/json; charset=utf-8")
    assert do_fetch(expect="json").text == "{}"
    robots_html = code_of(expect="html")
    assert robots_html.code == "fetch_failed"


@responses.activate
def test_json_expect_rejects_html():
    page()
    assert code_of(expect="json").code == "fetch_failed"


@responses.activate
def test_decoding():
    responses.get(
        URL, body="caf\xe9".encode("latin-1"), content_type="text/html; charset=iso-8859-1"
    )
    assert do_fetch().text == "caf\xe9"
    responses.replace(responses.GET, URL, body="caf\xe9".encode(), content_type="text/html")
    assert do_fetch().text == "caf\xe9"  # no charset: UTF-8, not requests' latin-1 default
    responses.replace(responses.GET, URL, body=b"bad\xff", content_type="text/html")
    assert do_fetch().text == "bad\ufffd"
    responses.replace(responses.GET, URL, body=b"ok", content_type="text/html; charset=nonsense")
    assert do_fetch().text == "ok"


# --- rate limiting ----------------------------------------------------------


@responses.activate
def test_each_request_goes_through_limiter(polite):
    responses.get(URL, status=302, headers={"Location": f"http://{DOMAIN}/b"})
    page(f"http://{DOMAIN}/b")
    do_fetch()
    assert polite.limiter.waits == [(DOMAIN, 1), (DOMAIN, 1)]
    assert polite.limiter.slept == [1]  # second request waited out the spacing


@responses.activate
def test_retries_also_go_through_limiter(polite):
    responses.get(URL, status=500)
    page()
    do_fetch()
    assert len(polite.limiter.waits) == 2


@responses.activate
def test_penalty_multiplier_applies_to_spacing(polite):
    polite.limiter.penalize(DOMAIN)
    polite.limiter.penalize(DOMAIN)
    page()
    do_fetch()
    do_fetch()
    assert polite.limiter.slept == [4]


@responses.activate
def test_429_penalizes_domain(polite):
    responses.get(URL, status=429)
    assert code_of().code == "rate_limited"
    assert polite.limiter.multiplier(DOMAIN) == 2
    assert code_of().code == "rate_limited"
    assert polite.limiter.multiplier(DOMAIN) == 4


# --- response handling ------------------------------------------------------


@responses.activate
def test_429_default_retry_after_and_no_retry(polite):
    responses.get(URL, status=429)
    error = code_of()
    assert error.code == "rate_limited"
    assert error.retry_after == 600
    assert len(responses.calls) == 1
    assert polite.sleeps == []


@responses.activate
def test_429_retry_after_seconds_and_cap():
    responses.get(URL, status=429, headers={"Retry-After": "120"})
    assert code_of().retry_after == 120
    responses.replace(responses.GET, URL, status=429, headers={"Retry-After": "99999"})
    assert code_of().retry_after == 3600


@responses.activate
def test_503_with_retry_after_is_rate_limited(polite):
    responses.get(URL, status=503, headers={"Retry-After": "30"})
    error = code_of()
    assert error.code == "rate_limited"
    assert error.retry_after == 30
    assert len(responses.calls) == 1
    assert polite.limiter.multiplier(DOMAIN) == 2


@responses.activate
def test_503_without_retry_after_is_retried(polite):
    responses.get(URL, status=503)
    responses.get(URL, status=503)
    page()
    assert do_fetch().status == 200
    assert polite.sleeps == [1, 2]
    assert polite.limiter.multiplier(DOMAIN) == 1


@responses.activate
def test_503_challenge_is_blocked_not_retried(polite):
    responses.get(URL, status=503, body="<div id='cf-chl-widget'></div>")
    error = code_of()
    assert error.code == "blocked"
    assert error.block_reason == "Cloudflare challenge"
    assert len(responses.calls) == 1
    assert polite.sleeps == []


@responses.activate
@pytest.mark.parametrize("status", [401, 403])
def test_auth_statuses_are_blocked(status, polite):
    responses.get(URL, status=status)
    error = code_of()
    assert error.code == "blocked"
    assert error.block_reason == f"HTTP {status}"
    assert error.retry_after is None
    assert len(responses.calls) == 1
    assert polite.sleeps == []


@responses.activate
def test_200_with_captcha_body_is_blocked():
    page(body="<title>Robot Check</title>")
    error = code_of()
    assert error.code == "blocked"
    assert error.block_reason == "Amazon robot check"


@responses.activate
def test_cf_mitigated_header_is_blocked():
    page(headers={"cf-mitigated": "challenge"})
    assert code_of().code == "blocked"


@responses.activate
def test_200_product_page_with_recaptcha_passes():
    page(body='{"@type": "Product"} <div class="g-recaptcha"></div>')
    assert do_fetch().status == 200


@responses.activate
@pytest.mark.parametrize("status", [404, 410])
def test_not_found(status):
    responses.get(URL, status=status)
    error = code_of()
    assert error.code == "not_found"
    assert len(responses.calls) == 1


@responses.activate
@pytest.mark.parametrize("status", [400, 418, 451, 304])
def test_other_statuses_fail_without_retry(status, polite):
    responses.get(URL, status=status)
    assert code_of().code == "fetch_failed"
    assert len(responses.calls) == 1
    assert polite.sleeps == []


@responses.activate
@pytest.mark.parametrize("status", [500, 502, 504])
def test_5xx_retried_with_backoff_then_fetch_failed(status, polite):
    responses.get(URL, status=status)
    error = code_of()
    assert error.code == "fetch_failed"
    assert f"HTTP {status}" in str(error)
    assert len(responses.calls) == 4
    assert polite.sleeps == [1, 2, 4]


@responses.activate
def test_retries_connection_errors_then_succeeds(polite):
    responses.get(URL, body=requests.ConnectionError("boom"))
    responses.get(URL, body=requests.Timeout("slow"))
    page()
    assert do_fetch().status == 200
    assert polite.sleeps == [1, 2]


@responses.activate
def test_network_errors_exhaust_retries(polite):
    responses.get(URL, body=requests.Timeout("slow"))
    error = code_of()
    assert error.code == "fetch_failed"
    assert "Network error" in str(error)
    assert polite.sleeps == [1, 2, 4]


@responses.activate
def test_other_request_exception_not_retried(polite):
    responses.add(responses.GET, URL, body=requests.exceptions.InvalidURL("bad"))
    error = code_of()
    assert error.code == "fetch_failed"
    assert "Network error" in str(error)
    assert polite.sleeps == []
    assert len(responses.calls) == 1


@responses.activate
def test_respects_configured_retries(scraper_env, polite):
    scraper_env(SCRAPER_MAX_RETRIES="1")
    responses.get(URL, status=500)
    code_of()
    assert len(responses.calls) == 2
    assert polite.sleeps == [1]


# --- parse_retry_after ------------------------------------------------------


def test_parse_retry_after():
    now = datetime(2026, 1, 1, tzinfo=UTC)
    assert parse_retry_after(None) == 600
    assert parse_retry_after("") == 600
    assert parse_retry_after("45") == 45
    assert parse_retry_after("-5") == 0
    assert parse_retry_after("nonsense") == 600
    assert parse_retry_after(format_datetime(now + timedelta(seconds=90), usegmt=True), now) == 90
    assert parse_retry_after(format_datetime(now - timedelta(seconds=90), usegmt=True), now) == 0
    assert parse_retry_after(format_datetime(now + timedelta(days=2), usegmt=True), now) == 3600
    assert parse_retry_after("Wed, 21 Oct 2099 07:28:00", now) == 3600  # naive date: UTC


@responses.activate
def test_retry_after_http_date_header():
    when = datetime.now(UTC) + timedelta(seconds=300)
    responses.get(URL, status=429, headers={"Retry-After": format_datetime(when, usegmt=True)})
    assert 290 <= code_of().retry_after <= 300


def test_fetch_error_attributes():
    error = FetchError("blocked", "nope", block_reason="HTTP 403")
    assert (error.code, error.retry_after, error.block_reason, str(error)) == (
        "blocked",
        None,
        "HTTP 403",
        "nope",
    )
