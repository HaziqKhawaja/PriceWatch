import json
from decimal import Decimal

import pytest
import responses

from app.scrapers.base import ParseError
from app.scrapers.shopify import (
    ShopifyScraper,
    looks_like_shopify,
    page_currency,
    parse_listing_json,
    product_handle,
)
from app.services.fetcher import FetchError, FetchResponse
from tests.unit.fetch_support import polite_fixture  # noqa: F401
from tests.unit.scraper_support import json_fixture, real_html

HOST = "store.example"
PAGE = f"http://{HOST}/products/wool-beanie"
JS = f"http://{HOST}/products/wool-beanie.js"


def resp(headers=None, text="") -> FetchResponse:
    return FetchResponse(url=PAGE, status=200, headers=headers or {}, text=text)


def test_detection_signals():
    assert looks_like_shopify(resp({"Powered-By": "Shopify"}))
    assert looks_like_shopify(resp({"powered-by": "shopify"}))
    assert looks_like_shopify(resp({"X-ShopId": "123"}))
    assert looks_like_shopify(resp(text='<script src="https://cdn.shopify.com/x.js">'))
    assert not looks_like_shopify(resp({"Powered-By": "Express"}, "<html></html>"))
    assert not looks_like_shopify(resp())


@pytest.mark.parametrize(
    ("url", "handle"),
    [
        ("http://s.example/products/wool-beanie", "wool-beanie"),
        ("http://s.example/products/wool-beanie?variant=1", "wool-beanie"),
        ("http://s.example/collections/hats/products/wool-beanie", "wool-beanie"),
        ("http://s.example/products/wool-beanie.js", "wool-beanie"),
        ("http://s.example/products/", None),
        ("http://s.example/products", None),
        ("http://s.example/collections/hats", None),
        ("http://s.example/", None),
    ],
)
def test_product_handle(url, handle):
    assert product_handle(url) == handle


def test_page_currency():
    assert page_currency(real_html("shopify_product_page.html")) == "USD"
    assert page_currency(real_html("shopify_product_page_cad.html")) == "CAD"
    assert page_currency("<html></html>") is None
    assert page_currency('<meta property="og:price:currency" content=" ">') is None
    jsonld = (
        '<script type="application/ld+json">{"@type": "Product", "offers": '
        '[{"price": 1}, {"priceCurrency": "gbp"}]}</script>'
    )
    assert page_currency(jsonld) == "GBP"


def scrape(url: str = PAGE):
    return ShopifyScraper().scrape(url, domain=HOST, rate_limit_seconds=1)


def mock_js(fixture: str, status: int = 200):
    responses.get(f"http://{HOST}/robots.txt", status=404)
    # Real Shopify stores serve this JSON endpoint as text/javascript.
    responses.get(
        JS, body=json_fixture(fixture), content_type="text/javascript; charset=utf-8", status=status
    )


@responses.activate
def test_single_variant():
    mock_js("shopify_single_variant.json")
    result = scrape()
    assert (result.price, result.in_stock, result.title) == (Decimal("25.00"), True, "Wool Beanie")
    assert result.external_id == "BEAN-1"
    assert [c.request.url for c in responses.calls] == [f"http://{HOST}/robots.txt", JS]
    assert responses.calls[1].request.headers["Accept"].startswith("text/html")


@responses.activate
def test_collection_url_uses_product_js():
    mock_js("shopify_single_variant.json")
    assert scrape(f"http://{HOST}/collections/hats/products/wool-beanie").price == Decimal("25.00")


@responses.activate
def test_same_price_variants_in_stock_if_any_available():
    mock_js("shopify_same_price_variants.json")
    result = scrape()
    assert (result.price, result.in_stock, result.external_id) == (Decimal("12.00"), True, "SOCK-S")


@responses.activate
def test_different_prices_require_variant():
    mock_js("shopify_different_price_variants.json")
    with pytest.raises(ParseError) as info:
        scrape()
    assert info.value.code == "variant_required"


@responses.activate
def test_variant_query_selects_variant():
    mock_js("shopify_different_price_variants.json")
    result = scrape(f"{PAGE}?variant=43002")
    assert (result.price, result.in_stock, result.external_id) == (
        Decimal("49.99"),
        False,
        "HOOD-XXL",
    )


@responses.activate
def test_variant_without_sku_uses_variant_id():
    mock_js("shopify_different_price_variants.json")
    assert scrape(f"{PAGE}?utm=x&variant=43001").external_id == "43001"


@responses.activate
def test_unknown_variant_is_variant_required():
    mock_js("shopify_different_price_variants.json")
    with pytest.raises(ParseError) as info:
        scrape(f"{PAGE}?variant=999")
    assert info.value.code == "variant_required"


@responses.activate
def test_robots_applies_to_the_js_endpoint():
    responses.get(f"http://{HOST}/robots.txt", body="User-agent: *\nDisallow: /products/*.js\n")
    with pytest.raises(FetchError) as info:
        scrape()
    assert info.value.code == "disallowed_by_robots"


def ld_page(price="19.99"):
    data = {
        "@type": "Product",
        "name": "Headless Hoodie",
        "offers": {"@type": "Offer", "price": price, "priceCurrency": "USD"},
    }
    return f'<html><script type="application/ld+json">{json.dumps(data)}</script></html>'


@responses.activate
def test_missing_js_endpoint_falls_back_to_page_structured_data():
    mock_js("shopify_single_variant.json", status=404)
    responses.get(PAGE, body=ld_page(), content_type="text/html")
    result = scrape()
    assert (result.price, result.title, result.currency) == (
        Decimal("19.99"),
        "Headless Hoodie",
        "USD",
    )


@responses.activate
def test_missing_js_endpoint_and_no_page_data():
    mock_js("shopify_single_variant.json", status=404)
    responses.get(PAGE, body="<html></html>", content_type="text/html")
    with pytest.raises(ParseError) as info:
        scrape()
    assert info.value.code == "no_product_data"


@pytest.mark.parametrize("status", [500, 429, 403])
@responses.activate
def test_other_fetch_errors_propagate(status):
    mock_js("shopify_single_variant.json", status=status)
    with pytest.raises(FetchError) as info:
        scrape()
    assert info.value.code in {"fetch_failed", "rate_limited", "blocked"}
    assert not [c for c in responses.calls if c.request.url == PAGE]


def test_url_without_handle():
    with pytest.raises(ParseError) as info:
        scrape(f"http://{HOST}/pages/about")
    assert info.value.code == "no_product_data"


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ("not json", "parse_failed"),
        ("[]", "no_price"),
        ('{"title": "T", "variants": []}', "no_price"),
        ('{"title": "T", "variants": [1]}', "no_price"),
        ('{"title": "T", "variants": [{"id": 1}]}', "no_price"),
        ('{"title": "T", "variants": [{"id": 1, "price": "12.50"}]}', "no_price"),
        ('{"title": "T", "variants": [{"id": 1, "price": true}]}', "no_price"),
        ('{"variants": [{"id": 1, "price": 100}]}', "parse_failed"),
    ],
)
def test_bad_product_json(body, code):
    with pytest.raises(ParseError) as info:
        ShopifyScraper().parse_product_json(body)
    assert info.value.code == code


def test_unknown_availability_and_string_cents():
    body = '{"title": "T", "variants": [{"id": 5, "price": "1999"}]}'
    result = ShopifyScraper().parse_product_json(body)
    assert (result.price, result.in_stock, result.external_id) == (Decimal("19.99"), None, "5")


# --- discovery listing parse (/products/<handle>.js) -------------------------------------


def _listing_body(variants, **extra):
    return json.dumps({"title": " Mug ", "handle": "mug", "variants": variants, **extra})


def test_parse_listing_json_single_price_has_no_variants():
    body = _listing_body(
        [{"id": 1, "title": "A", "price": 1250, "available": True}],
        featured_image="//cdn.shopify.com/mug.png",
    )
    c = parse_listing_json(body, "https://shop.example")
    assert (c.title, c.price, c.price_max, c.variants) == ("Mug", Decimal("12.50"), None, None)
    assert c.in_stock is True and c.image_url == "https://cdn.shopify.com/mug.png"


def test_parse_listing_json_exposes_differing_variant_prices():
    body = _listing_body(
        [
            {"id": 1, "title": "S", "price": 8000, "available": True},
            {"id": 2, "title": "XL", "price": 9500, "available": False},
            {"id": None, "price": 1},
        ]
    )
    c = parse_listing_json(body, "https://shop.example")
    assert (c.price, c.price_max) == (Decimal("80.00"), Decimal("95.00"))
    assert [(v.id, v.price, v.in_stock) for v in c.variants] == [
        ("1", Decimal("80.00"), True),
        ("2", Decimal("95.00"), False),
    ]
    assert c.in_stock is True and c.image_url is None


def test_parse_listing_json_unknown_stock():
    c = parse_listing_json(_listing_body([{"id": 1, "price": 100}]), "https://shop.example")
    assert c.in_stock is None


@pytest.mark.parametrize(
    "body",
    [
        "{nope",
        "[]",
        json.dumps({"title": "x", "variants": []}),
        json.dumps({"title": "x", "variants": ["bad"]}),
        json.dumps({"title": "x", "variants": [{"id": None, "price": 100}]}),
        json.dumps({"title": " ", "variants": [{"id": 1, "price": 100}]}),
        json.dumps({"title": "x", "variants": [{"id": 1, "price": "abc"}]}),
    ],
)
def test_parse_listing_json_rejects_unusable_bodies(body):
    with pytest.raises(ParseError):
        parse_listing_json(body, "https://shop.example")
