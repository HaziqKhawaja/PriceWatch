import logging
import re
from decimal import Decimal

import pytest
import requests
import responses

from app.scrapers.amazon import AmazonScraper
from app.scrapers.base import ParseError, UnsupportedURLError
from app.scrapers.bestbuy import BestBuyScraper, extract_sku
from app.services.fetcher import FetchError, redact
from tests.unit.fetch_support import polite_fixture, scraper_env_fixture  # noqa: F401
from tests.unit.scraper_support import json_fixture

KEY = "sekrit-key-123"
PAGE = "https://www.bestbuy.com/site/example-wireless-mouse/6501234.p?skuId=6501234"
API = re.compile(r"https://api\.bestbuy\.com/v1/products/6501234\.json.*")


@pytest.fixture(autouse=True)
def api_key(scraper_env):
    scraper_env(BESTBUY_API_KEY=KEY)


def scrape(url: str = PAGE):
    return BestBuyScraper().scrape(url, domain="bestbuy.com", rate_limit_seconds=5)


@pytest.mark.parametrize(
    ("url", "sku"),
    [
        ("https://www.bestbuy.com/site/mouse/6501234.p?skuId=6501234", "6501234"),
        ("https://www.bestbuy.com/site/mouse/6501234.p", "6501234"),
        ("https://www.bestbuy.com/site/mouse/65012.p", "65012"),
        ("https://www.bestbuy.com/product/x?skuId=998877", "998877"),
        ("https://www.bestbuy.com/site/mouse/6501234.p?skuId=111111", "111111"),
        ("https://www.bestbuy.com/site/mouse/6501234.p?skuId=+", "6501234"),
        ("https://www.bestbuy.com/site/mouse/1234.p", None),
        ("https://www.bestbuy.com/site/mouse/1234567890.p", None),
        ("https://www.bestbuy.com/site/searchpage.jsp?st=mouse", None),
    ],
)
def test_extract_sku(url, sku):
    assert extract_sku(url) == sku


@responses.activate
def test_maps_api_fields():
    responses.get(API, body=json_fixture("bestbuy_product.json"), content_type="application/json")
    result = scrape()
    assert result.price == Decimal("29.99")
    assert result.in_stock is True
    assert (result.title, result.external_id) == ("Example Wireless Mouse", "6501234")
    # Only the API is called: no robots.txt, no product page.
    assert len(responses.calls) == 1
    url = responses.calls[0].request.url
    assert url.startswith("https://api.bestbuy.com/v1/products/6501234.json?")
    assert f"apiKey={KEY}" in url
    assert "show=sku,name,salePrice,onlineAvailability" in url


@responses.activate
def test_out_of_stock_and_large_price():
    responses.get(
        API, body=json_fixture("bestbuy_out_of_stock.json"), content_type="application/json"
    )
    result = scrape()
    assert (result.price, result.in_stock) == (Decimal("1299.00"), False)


@responses.activate
def test_missing_price_is_no_price():
    responses.get(API, body=json_fixture("bestbuy_no_price.json"), content_type="application/json")
    with pytest.raises(ParseError) as info:
        scrape()
    assert info.value.code == "no_price"


@responses.activate
def test_missing_availability_is_unknown():
    body = '{"name": "Mouse", "salePrice": 5}'
    responses.get(API, body=body, content_type="application/json")
    result = scrape()
    assert result.in_stock is None
    assert result.external_id == "6501234"  # falls back to the URL's SKU


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ("nope", "parse_failed"),
        ("[]", "parse_failed"),
        ('{"name": "M", "salePrice": 0}', "no_price"),
        ('{"salePrice": 5}', "parse_failed"),
    ],
)
@responses.activate
def test_bad_api_body(body, code):
    responses.get(API, body=body, content_type="application/json")
    with pytest.raises(ParseError) as info:
        scrape()
    assert info.value.code == code


def test_no_sku_in_url():
    with pytest.raises(ParseError, match="SKU") as info:
        scrape("https://www.bestbuy.com/site/searchpage.jsp?st=mouse")
    assert info.value.code == "no_product_data"


@responses.activate
def test_missing_key_never_fetches(scraper_env):
    scraper_env(BESTBUY_API_KEY="")
    with pytest.raises(UnsupportedURLError, match="API key") as info:
        scrape()
    assert info.value.code == "api_key_required"
    assert len(responses.calls) == 0


@responses.activate
@pytest.mark.parametrize("status", [401, 403])
def test_rejected_key_is_a_key_problem_not_a_block(status):
    responses.get(API, status=status)
    with pytest.raises(UnsupportedURLError, match="rejected the API key") as info:
        scrape()
    assert info.value.code == "api_key_required"
    assert KEY not in str(info.value)


@responses.activate
def test_key_is_redacted_from_fetch_errors():
    responses.get(API, status=500)
    with pytest.raises(FetchError) as info:
        scrape()
    assert info.value.code == "fetch_failed"
    assert KEY not in str(info.value)
    assert KEY not in repr(info.value)


@responses.activate
def test_key_is_redacted_from_network_errors_and_logs(caplog):
    responses.get(API, body=requests.ConnectionError(f"failed for apiKey={KEY}&show=x"))
    with caplog.at_level(logging.DEBUG), pytest.raises(FetchError) as info:
        scrape()
    assert info.value.code == "fetch_failed"
    assert KEY not in str(info.value)
    assert KEY not in caplog.text
    assert "apiKey=***" in caplog.text


@responses.activate
def test_key_is_redacted_from_server_errors(caplog):
    responses.get(API, status=500)
    with caplog.at_level(logging.DEBUG), pytest.raises(FetchError) as info:
        scrape()
    assert KEY not in str(info.value) + caplog.text


@responses.activate
def test_exact_key_without_prefix_is_scrubbed(monkeypatch):
    from app.scrapers import bestbuy

    def boom(*a, **k):
        raise FetchError("fetch_failed", f"oops {KEY} oops")

    monkeypatch.setattr(bestbuy, "fetch", boom)
    with pytest.raises(FetchError) as info:
        scrape()
    assert KEY not in str(info.value)


def test_redact_helper():
    assert redact("GET /x?apiKey=abc&y=1") == "GET /x?apiKey=***&y=1"
    assert redact("api_key=abc") == "api_key=***"
    assert redact("nothing here") == "nothing here"


def test_key_with_special_characters_is_encoded(scraper_env):
    scraper_env(BESTBUY_API_KEY="a b&c")
    with responses.RequestsMock() as mock:
        mock.get(API, body='{"name": "M", "salePrice": 5}', content_type="application/json")
        scrape()
        assert "apiKey=a%20b%26c" in mock.calls[0].request.url


@responses.activate
def test_amazon_never_fetches():
    scraper = AmazonScraper()
    assert scraper.matches("https://www.amazon.com/dp/B000000000")
    with pytest.raises(UnsupportedURLError, match="official API") as info:
        scraper.scrape(
            "https://www.amazon.com/dp/B000000000", domain="amazon.com", rate_limit_seconds=5
        )
    assert info.value.code == "api_key_required"
    assert len(responses.calls) == 0
