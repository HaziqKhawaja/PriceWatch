import json
from decimal import Decimal

import pytest
import responses

from app.scrapers.base import ParseError
from app.scrapers.target import TargetScraper
from app.scrapers.walmart import WalmartScraper
from tests.unit.fetch_support import polite_fixture  # noqa: F401
from tests.unit.scraper_support import real_html


def next_data(product: str) -> str:
    return (
        '<script id="__NEXT_DATA__" type="application/json">'
        '{"props": {"pageProps": {"initialData": {"data": {"product": ' + product + "}}}}}"
        "</script>"
    )


def walmart_code(html: str) -> str:
    with pytest.raises(ParseError) as info:
        WalmartScraper().parse(html)
    return info.value.code


def test_properties():
    assert WalmartScraper().matches("https://www.walmart.com/ip/x/1")
    assert TargetScraper().matches("https://www.target.com/p/x/-/A-1")
    assert not TargetScraper().matches("https://www.walmart.com/ip/x/1")


def test_walmart_prefers_jsonld():
    result = WalmartScraper().parse(real_html("walmart_jsonld_synthetic.html"))
    assert (result.price, result.in_stock, result.external_id) == (Decimal("39.97"), True, "12345")


def test_walmart_next_data_fallback():
    result = WalmartScraper().parse(real_html("walmart_next_data_synthetic.html"))
    assert result.price == Decimal("79.00")
    assert result.in_stock is True
    assert (result.title, result.external_id) == ("Synthetic Air Fryer", "555111222")


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ('"IN_STOCK"', True),
        ('"OUT_OF_STOCK"', False),
        ('"BACKORDER"', False),
        ("null", None),
        ('""', None),
    ],
)
def test_walmart_availability(status, expected):
    product = (
        '{"name": "N", "availabilityStatus": '
        + status
        + ', "priceInfo": {"currentPrice": {"price": 5}}}'
    )
    result = WalmartScraper().parse(next_data(product))
    assert result.in_stock is expected
    assert result.external_id is None


def test_walmart_jsonld_errors_are_not_masked_by_fallback():
    html = real_html("generic_non_usd.html") + real_html("walmart_next_data_synthetic.html")
    assert walmart_code(html) == "unsupported_currency"


@pytest.mark.parametrize(
    ("html", "code"),
    [
        ("<html></html>", "no_product_data"),
        ('<script id="__NEXT_DATA__">{not json</script>', "parse_failed"),
        ('<script id="__NEXT_DATA__">{"props": {}}</script>', "no_product_data"),
        ('<script id="__NEXT_DATA__">{"props": {"pageProps": 1}}</script>', "no_product_data"),
        (next_data('{"name": "N", "priceInfo": {}}'), "no_price"),
        (next_data('{"name": "N", "priceInfo": {"currentPrice": {"price": true}}}'), "no_price"),
        (next_data('{"name": "N", "priceInfo": {"currentPrice": {"price": "abc"}}}'), "no_price"),
        (next_data('{"name": "N", "priceInfo": {"currentPrice": {"price": 0}}}'), "no_price"),
        (
            next_data(
                '{"name": "N", "priceInfo": {"currentPrice": {"price": 5, "currencyUnit": "EUR"}}}'
            ),
            "unsupported_currency",
        ),
        (next_data('{"priceInfo": {"currentPrice": {"price": 5}}}'), "parse_failed"),
    ],
)
def test_walmart_errors(html, code):
    assert walmart_code(html) == code


@pytest.mark.parametrize(
    ("unit", "expected"), [("USD", "USD"), ("CAD", "CAD"), (" cad ", "CAD"), (None, None)]
)
def test_walmart_currency_unit_accepted(unit, expected):
    current = {"price": 5} if unit is None else {"price": 5, "currencyUnit": unit}
    product = json.dumps({"name": "N", "priceInfo": {"currentPrice": current}})
    result = WalmartScraper().parse(next_data(product))
    assert result.price == Decimal("5.00")
    assert result.currency == expected


def test_target_structured_data_only():
    result = TargetScraper().parse(real_html("target_microdata_synthetic.html"))
    assert (result.price, result.in_stock) == (Decimal("32.99"), False)
    with pytest.raises(ParseError) as info:
        TargetScraper().parse(real_html("walmart_next_data_synthetic.html"))
    assert info.value.code == "no_product_data"


@responses.activate
def test_walmart_scrape_fetches_html():
    responses.get("https://www.walmart.com/robots.txt", status=404)
    responses.get(
        "https://www.walmart.com/ip/x/1",
        body=real_html("walmart_next_data_synthetic.html"),
        content_type="text/html",
    )
    result = WalmartScraper().scrape(
        "https://www.walmart.com/ip/x/1", domain="walmart.com", rate_limit_seconds=5
    )
    assert result.price == Decimal("79.00")
