from decimal import Decimal

import pytest
import responses

from app.scrapers.base import ParseError, UnsupportedURLError
from app.scrapers.registry import detect
from app.services.fetcher import FetchError
from tests.unit.fetch_support import polite_fixture  # noqa: F401
from tests.unit.scraper_support import json_fixture, real_html

HOST = "store.example"
KW = {"domain": HOST, "rate_limit_seconds": 5}
ROBOTS = f"http://{HOST}/robots.txt"


@pytest.fixture(autouse=True)
def mock():
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        rsps.get(ROBOTS, status=404)
        yield rsps


def page(mock, path: str, body: str, **kwargs):
    kwargs.setdefault("content_type", "text/html")
    mock.get(f"http://{HOST}{path}", body=body, **kwargs)


def fetched_paths(mock) -> list[str]:
    return [c.request.url.removeprefix(f"http://{HOST}") for c in mock.calls]


def test_generic_page_is_fetched_once(mock):
    page(mock, "/p/1", real_html("generic_jsonld_in_stock.html"))
    detection = detect(f"http://{HOST}/p/1", **KW)
    assert detection.scraper.key == "generic"
    assert detection.result.price == Decimal("89.50")
    assert fetched_paths(mock) == ["/robots.txt", "/p/1"]


def test_microdata_page_uses_generic(mock):
    page(mock, "/p/2", real_html("generic_microdata_in_stock.html"))
    assert detect(f"http://{HOST}/p/2", **KW).scraper.key == "generic"


def test_shopify_by_header_fetches_page_then_js(mock):
    page(mock, "/products/wool-beanie", "<html></html>", headers={"Powered-By": "Shopify"})
    page(
        mock,
        "/products/wool-beanie.js",
        json_fixture("shopify_single_variant.json"),
        content_type="text/javascript; charset=utf-8",
    )
    detection = detect(f"http://{HOST}/products/wool-beanie", **KW)
    assert detection.scraper.key == "shopify"
    assert detection.result.price == Decimal("25.00")
    assert fetched_paths(mock) == [
        "/robots.txt",
        "/products/wool-beanie",
        "/products/wool-beanie.js",
    ]


def test_shopify_by_cdn_asset_with_variant(mock):
    page(mock, "/products/hoodie?variant=43001", real_html("shopify_product_page.html"))
    page(
        mock,
        "/products/hoodie.js",
        json_fixture("shopify_different_price_variants.json"),
        content_type="text/javascript; charset=utf-8",
    )
    detection = detect(f"http://{HOST}/products/hoodie?variant=43001", **KW)
    assert detection.result.price == Decimal("45.00")


def test_shopify_variant_required_propagates(mock):
    page(mock, "/products/hoodie", "x", headers={"X-ShopId": "1"})
    page(
        mock,
        "/products/hoodie.js",
        json_fixture("shopify_different_price_variants.json"),
        content_type="text/javascript; charset=utf-8",
    )
    with pytest.raises(ParseError) as info:
        detect(f"http://{HOST}/products/hoodie", **KW)
    assert info.value.code == "variant_required"


def test_shopify_unsupported_currency_rejected_before_fetching_js(mock):
    html = real_html("shopify_product_page_cad.html").replace("CAD", "EUR")
    page(mock, "/products/wool-beanie", html)
    with pytest.raises(ParseError) as info:
        detect(f"http://{HOST}/products/wool-beanie", **KW)
    assert info.value.code == "unsupported_currency"
    assert fetched_paths(mock) == ["/robots.txt", "/products/wool-beanie"]


def test_shopify_cad_page_currency_passes_through(mock):
    page(mock, "/products/wool-beanie", real_html("shopify_product_page_cad.html"))
    page(
        mock,
        "/products/wool-beanie.js",
        json_fixture("shopify_single_variant.json"),
        content_type="text/javascript; charset=utf-8",
    )
    detection = detect(f"http://{HOST}/products/wool-beanie", **KW)
    assert detection.scraper.key == "shopify"
    assert detection.result.currency == "CAD"


def test_shopify_signal_without_handle_falls_back_to_generic(mock):
    page(mock, "/p/3", real_html("generic_jsonld_in_stock.html"), headers={"X-ShopId": "1"})
    assert detect(f"http://{HOST}/p/3", **KW).scraper.key == "generic"


def test_handle_without_shopify_signals_is_generic(mock):
    page(mock, "/products/thing", real_html("generic_jsonld_in_stock.html"))
    detection = detect(f"http://{HOST}/products/thing", **KW)
    assert detection.scraper.key == "generic"
    assert "/products/thing.js" not in fetched_paths(mock)


def test_false_shopify_positive_falls_back_when_js_is_404(mock):
    page(
        mock,
        "/products/thing",
        real_html("generic_jsonld_in_stock.html"),
        headers={"X-ShopId": "1"},
    )
    page(mock, "/products/thing.js", "nope", status=404)
    # ShopifyScraper itself falls back to the page's structured data, so it is the scraper that ran
    detection = detect(f"http://{HOST}/products/thing", **KW)
    assert detection.scraper.key == "shopify" and detection.result.title


def test_shopify_js_other_fetch_errors_propagate(mock):
    page(mock, "/products/thing", "x", headers={"X-ShopId": "1"})
    page(mock, "/products/thing.js", "blocked", status=403)
    with pytest.raises(FetchError) as info:
        detect(f"http://{HOST}/products/thing", **KW)
    assert info.value.code == "blocked"


def test_no_structured_data(mock):
    page(mock, "/p/4", real_html("generic_no_structured_data.html"))
    with pytest.raises(ParseError) as info:
        detect(f"http://{HOST}/p/4", **KW)
    assert info.value.code == "no_product_data"


def test_captcha_page_is_blocked(mock):
    page(mock, "/p/5", real_html("generic_captcha.html"))
    with pytest.raises(FetchError) as info:
        detect(f"http://{HOST}/p/5", **KW)
    assert info.value.code == "blocked"


def test_robots_disallow(mock):
    mock.replace(responses.GET, ROBOTS, body="User-agent: *\nDisallow: /p/\n")
    with pytest.raises(FetchError) as info:
        detect(f"http://{HOST}/p/1", **KW)
    assert info.value.code == "disallowed_by_robots"
    assert fetched_paths(mock) == ["/robots.txt"]


def test_domain_bound_scraper_used_directly(mock):
    with pytest.raises(UnsupportedURLError):
        detect("https://www.amazon.com/dp/B000000000", domain="amazon.com", rate_limit_seconds=5)
    assert len(mock.calls) == 0


def test_mock_retailer_uses_its_own_scraper(mock):
    url = "http://shopalpha.mock:8080/items/1"
    mock.get("http://shopalpha.mock:8080/robots.txt", status=404)
    mock.get(url, body=open_fixture("shopalpha_in_stock.html"), content_type="text/html")
    detection = detect(url, domain="shopalpha.mock", rate_limit_seconds=1)
    assert detection.scraper.key == "shopalpha"
    assert detection.result.external_id == "SA-1001"


def open_fixture(name: str) -> str:
    from tests.unit.scraper_support import FIXTURES

    return (FIXTURES / "html" / name).read_text()
