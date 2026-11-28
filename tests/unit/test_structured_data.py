from decimal import Decimal

import pytest
from bs4 import BeautifulSoup

from app.scrapers.base import ParseError
from app.scrapers.structured_data import extract_product
from tests.unit.scraper_support import ld, product_ld, real_html


def code_of(html: str) -> str:
    with pytest.raises(ParseError) as info:
        extract_product(html)
    return info.value.code


def test_jsonld_graph_with_type_list():
    result = extract_product(real_html("generic_jsonld_in_stock.html"))
    assert (result.price, result.in_stock, result.title) == (
        Decimal("89.50"),
        True,
        "Trail Backpack 30L",
    )
    assert result.external_id == "TB-30"  # sku wins over gtin13
    assert result.currency == "USD"


def test_accepts_a_soup():
    soup = BeautifulSoup(real_html("generic_jsonld_in_stock.html"), "html.parser")
    assert extract_product(soup).price == Decimal("89.50")


def test_missing_availability_is_unknown_stock():
    result = extract_product(real_html("generic_jsonld_no_availability.html"))
    assert result.in_stock is None
    assert result.price == Decimal("24.00")
    assert result.external_id == "99887766"  # gtin


def test_microdata():
    result = extract_product(real_html("generic_microdata_in_stock.html"))
    assert (result.price, result.in_stock, result.title) == (Decimal("14.99"), True, "Ceramic Mug")
    assert result.external_id == "MUG-1"


def test_microdata_out_of_stock_and_product_id():
    result = extract_product(real_html("target_microdata_synthetic.html"))
    assert result.in_stock is False
    assert result.external_id == "A-9001"
    assert result.price == Decimal("32.99")


def test_explicit_cad_is_accepted():
    result = extract_product(product_ld('{"price": "10", "priceCurrency": "cad"}'))
    assert result.currency == "CAD"


def test_dollar_price_without_currency_is_unspecified():
    result = extract_product(product_ld('{"price": "$10.00"}'))
    assert result.currency is None


def test_microdata_text_price_with_dollar_and_no_currency():
    html = (
        '<div itemscope itemtype="https://schema.org/Product"><b itemprop="name">N</b>'
        '<div itemprop="offers" itemscope itemtype="https://schema.org/Offer">'
        '<span itemprop="price">$1,019.00</span></div></div>'
    )
    assert extract_product(html).price == Decimal("1019.00")


def test_microdata_ignores_non_product_scopes_and_nested_props():
    html = (
        '<div itemscope itemtype="https://schema.org/Organization">'
        '<span itemprop="name">Org</span></div>'
        '<div itemscope itemtype="https://schema.org/Product"><b itemprop="name">N</b>'
        '<div><span itemprop="offers" itemscope itemtype="https://schema.org/Offer">'
        '<meta itemprop="priceCurrency" content="USD"><meta itemprop="price" content="5">'
        "</span></div></div>"
    )
    result = extract_product(html)
    assert result.title == "N"
    assert result.price == Decimal("5.00")


def test_no_product_data():
    assert code_of(real_html("generic_no_structured_data.html")) == "no_product_data"
    assert code_of("") == "no_product_data"
    assert code_of(ld("{not json")) == "no_product_data"
    assert code_of(ld('{"@type": "BreadcrumbList"}')) == "no_product_data"
    assert code_of(ld('{"@graph": "nope"}')) == "no_product_data"
    assert code_of(ld("42")) == "no_product_data"


def test_price_regex_heuristics_are_not_used():
    assert code_of("<html><body>Price: $19.99</body></html>") == "no_product_data"


@pytest.mark.parametrize(
    "offers",
    [
        '{"priceCurrency": "USD", "availability": "InStock"}',
        '{"price": "abc", "priceCurrency": "USD", "availability": "InStock"}',
        '{"price": null, "priceCurrency": "USD", "availability": "InStock"}',
        '{"price": "0", "priceCurrency": "USD"}',
        '{"price": "-3", "priceCurrency": "USD"}',
        "[]",
        "null",
        '"free"',
        "[1, 2]",
    ],
)
def test_no_price_even_with_availability(offers):
    assert code_of(product_ld(offers)) == "no_price"


def test_product_without_offers_key():
    assert code_of(ld('{"@type": "Product", "name": "X"}')) == "no_price"


def test_price_from_price_specification():
    offers = (
        '{"priceSpecification": {"@type": "PriceSpecification", "price": "12.34",'
        ' "priceCurrency": "USD"}, "availability": "InStock"}'
    )
    assert extract_product(product_ld(offers)).price == Decimal("12.34")
    as_list = '{"priceSpecification": [{"minPrice": 1}, {"price": 7, "priceCurrency": "USD"}]}'
    assert extract_product(product_ld(as_list)).price == Decimal("7.00")


def test_offers_with_same_price_count_as_one():
    offers = (
        '[{"price": "19.00", "priceCurrency": "USD", "availability": "OutOfStock"},'
        ' {"price": 19, "priceCurrency": "usd", "availability": "InStock"}]'
    )
    result = extract_product(product_ld(offers))
    assert result.price == Decimal("19.00")
    assert result.in_stock is True  # any offer in stock


def test_offers_with_different_prices_need_a_variant():
    assert code_of(real_html("generic_multiple_variants.html")) == "variant_required"


def test_same_price_different_currency_is_a_variant():
    offers = '[{"price": 5, "priceCurrency": "USD"}, {"price": 5, "priceCurrency": "EUR"}]'
    assert code_of(product_ld(offers)) == "variant_required"


@pytest.mark.parametrize(
    "offers",
    [
        '{"@type": "AggregateOffer", "lowPrice": "5", "highPrice": "9", "priceCurrency": "USD"}',
        '{"@type": "AggregateOffer", "price": "5", "priceCurrency": "USD"}',
        '[{"@type": "AggregateOffer", "lowPrice": "5"}]',
    ],
)
def test_aggregate_offer_is_ambiguous(offers):
    assert code_of(product_ld(offers)) == "ambiguous_price"


def test_non_usd_currency():
    assert code_of(real_html("generic_non_usd.html")) == "unsupported_currency"


def test_missing_currency_needs_a_dollar_sign():
    assert code_of(product_ld('{"price": "10"}')) == "unsupported_currency"
    assert code_of(product_ld('{"price": 10.5}')) == "unsupported_currency"
    assert code_of(product_ld('{"price": "10", "priceCurrency": ""}')) == "unsupported_currency"
    assert extract_product(product_ld('{"price": "$10"}')).price == Decimal("10.00")


@pytest.mark.parametrize(
    ("availability", "expected"),
    [
        ("https://schema.org/InStock", True),
        ("http://schema.org/LimitedAvailability", True),
        ("OnlineOnly", True),
        ("schema:InStock", True),
        ("https://schema.org/OutOfStock", False),
        ("SoldOut", False),
        ("PreOrder", False),
        ("Discontinued", False),
        ("nonsense", False),
        ("", None),
        (3, None),
        (None, None),
    ],
)
def test_availability_mapping(availability, expected):
    import json

    offers = json.dumps({"price": "5", "priceCurrency": "USD", "availability": availability})
    assert extract_product(product_ld(offers)).in_stock is expected


def test_title_required():
    assert (
        code_of(ld('{"@type": "Product", "offers": {"price": "1", "priceCurrency": "USD"}}'))
        == "parse_failed"
    )
    blank = product_ld('{"price": "1", "priceCurrency": "USD"}', extra='"name": "  "')
    assert code_of(blank) == "parse_failed"
    numeric = product_ld('{"price": "1", "priceCurrency": "USD"}', extra='"name": 5')
    assert code_of(numeric) == "parse_failed"


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        ('"sku": "S1", "gtin13": "G13", "productID": "P"', "S1"),
        ('"gtin13": "G13", "gtin12": "G12", "productID": "P"', "G13"),
        ('"gtin12": "G12", "gtin8": "G8"', "G12"),
        ('"gtin8": "G8", "gtin": "G"', "G8"),
        ('"gtin": 12345, "productID": "P"', "12345"),
        ('"productID": "P"', "P"),
        ('"sku": ""', None),
        ('"mpn": "M"', None),
    ],
)
def test_external_id_precedence(extra, expected):
    html = product_ld('{"price": "1", "priceCurrency": "USD"}', extra=f'"name": "N", {extra}')
    assert extract_product(html).external_id == expected


def test_malformed_block_skipped_for_later_valid_block():
    page = ld("{not json") + product_ld('{"price": "10", "priceCurrency": "USD"}')
    assert extract_product(page).price == Decimal("10.00")


# --- several product nodes --------------------------------------------------


def _node(name: str, price: str) -> str:
    return (
        f'{{"@type": "Product", "name": "{name}", '
        f'"offers": {{"price": "{price}", "priceCurrency": "USD"}}}}'
    )


def test_several_products_with_different_prices_are_ambiguous():
    assert code_of(ld(f"[{_node('A', '5')}, {_node('B', '6')}]")) == "ambiguous_price"


def test_several_products_with_same_price_count_as_one():
    assert extract_product(ld(f"[{_node('A', '5')}, {_node('A', '5.00')}]")).title == "A"


def test_same_product_in_jsonld_and_microdata():
    html = real_html("generic_microdata_in_stock.html") + ld(_node("Ceramic Mug", "14.99"))
    assert extract_product(html).price == Decimal("14.99")


def test_extra_product_without_price_is_ambiguous():
    bad = '{"@type": "Product", "name": "Other"}'
    assert code_of(ld(f"[{_node('A', '5')}, {bad}]")) == "ambiguous_price"


def test_incomplete_duplicate_of_same_product_is_ignored():
    bad = '{"@type": "Product", "name": "A"}'
    assert extract_product(ld(f"[{_node('A', '5')}, {bad}]")).price == Decimal("5.00")


def test_all_nodes_failing_reports_the_first_error():
    bad = '{"@type": "Product", "name": "A"}'
    assert code_of(ld(f"[{bad}, {bad}]")) == "no_price"
