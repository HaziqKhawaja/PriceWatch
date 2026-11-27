from decimal import Decimal

import pytest
import requests
import responses

from app.scrapers.base import BaseScraper, ParseError, ScrapeResult
from app.services import fetcher, scraping
from app.services.scraping import FetchError, fetch_html, scrape
from tests.unit.fetch_support import polite_fixture  # noqa: F401

URL = "http://shopalpha.mock:8080/items/1"
ROBOTS = "http://shopalpha.mock:8080/robots.txt"
KW = {"domain": "shopalpha.mock", "rate_limit_seconds": 1}


@pytest.fixture(autouse=True)
def open_robots():
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        mock.get(ROBOTS, status=404)
        yield mock


def html(mock, **kwargs):
    kwargs.setdefault("body", "ok")
    mock.get(URL, content_type="text/html", **kwargs)


def item_calls(mock) -> int:
    return sum(1 for c in mock.calls if c.request.url == URL)


def test_error_is_reexported():
    assert scraping.FetchError is fetcher.FetchError


def test_success_first_try(open_robots, polite):
    html(open_robots)
    assert fetch_html(URL, **KW) == "ok"
    assert item_calls(open_robots) == 1
    assert polite.sleeps == []


def test_retries_5xx_then_succeeds(open_robots, polite):
    open_robots.get(URL, status=503)
    open_robots.get(URL, status=503)
    html(open_robots)
    assert fetch_html(URL, **KW) == "ok"
    assert item_calls(open_robots) == 3
    assert polite.sleeps == [1, 2]


def test_retries_connection_error(open_robots, polite):
    open_robots.get(URL, body=requests.ConnectionError("boom"))
    open_robots.get(URL, body=requests.Timeout("slow"))
    html(open_robots)
    assert fetch_html(URL, **KW) == "ok"
    assert polite.sleeps == [1, 2]


def test_gives_up_after_max_retries(open_robots, polite):
    open_robots.get(URL, status=500)
    with pytest.raises(FetchError, match="HTTP 500") as info:
        fetch_html(URL, **KW)
    assert info.value.code == "fetch_failed"
    assert item_calls(open_robots) == 4
    assert polite.sleeps == [1, 2, 4]


def test_4xx_not_retried(open_robots, polite):
    open_robots.get(URL, status=404)
    with pytest.raises(FetchError, match="HTTP 404") as info:
        fetch_html(URL, **KW)
    assert info.value.code == "not_found"
    assert item_calls(open_robots) == 1
    assert polite.sleeps == []


def test_non_connection_request_exception_not_retried(open_robots, polite):
    open_robots.add(responses.GET, URL, body=requests.exceptions.InvalidURL("bad url"))
    with pytest.raises(FetchError, match="Network error"):
        fetch_html(URL, **KW)
    assert polite.sleeps == []
    assert item_calls(open_robots) == 1


def test_fetch_html_checks_robots(open_robots):
    open_robots.replace(
        responses.GET, ROBOTS, body="User-agent: *\nDisallow: /items/\n", content_type="text/plain"
    )
    with pytest.raises(FetchError) as info:
        fetch_html(URL, **KW)
    assert info.value.code == "disallowed_by_robots"


class StubScraper(BaseScraper):
    key = "stub"
    domain = "shopalpha.mock"

    def __init__(self, error: Exception | None = None):
        self.error = error
        self.seen: list[str] = []

    def parse(self, html: str) -> ScrapeResult:
        self.seen.append(html)
        if self.error:
            raise self.error
        return ScrapeResult(price=Decimal("1.00"), in_stock=True, title="t", external_id=None)


def test_scrape_parses_fetched_html(open_robots):
    html(open_robots, body="<p>page</p>")
    scraper = StubScraper()
    assert scrape(URL, scraper, **KW).price == Decimal("1.00")
    assert scraper.seen == ["<p>page</p>"]


def test_scrape_propagates_parse_error(open_robots):
    html(open_robots)
    with pytest.raises(ParseError):
        scrape(URL, StubScraper(ParseError("bad")), **KW)


def test_scrape_propagates_fetch_error(open_robots):
    open_robots.get(URL, status=403)
    scraper = StubScraper()
    with pytest.raises(FetchError) as info:
        scrape(URL, scraper, **KW)
    assert info.value.code == "blocked"
    assert scraper.seen == []


def test_scrape_signature_is_keyword_only(open_robots):
    html(open_robots)
    with pytest.raises(TypeError):
        scrape(URL, StubScraper(), "shopalpha.mock", 1)


def test_scrape_delegates_to_scraper_scrape():
    class Overriding(StubScraper):
        def scrape(self, url, *, domain, rate_limit_seconds):
            return ScrapeResult(Decimal("2.00"), None, "api", None)

    result = scrape(URL, Overriding(), **KW)
    assert (result.price, result.in_stock) == (Decimal("2.00"), None)
