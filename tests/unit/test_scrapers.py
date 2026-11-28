from decimal import Decimal
from pathlib import Path

import pytest

from app.scrapers.base import ParseError, ScrapeResult, UnsupportedURLError
from app.scrapers.betamart import BetaMartScraper
from app.scrapers.gammagoods import GammaGoodsScraper
from app.scrapers.shopalpha import ShopAlphaScraper

HTML = Path(__file__).resolve().parent.parent / "fixtures" / "html"


def load(name: str) -> str:
    return (HTML / name).read_text()


@pytest.mark.parametrize(
    ("scraper", "fixture", "expected"),
    [
        (
            ShopAlphaScraper(),
            "shopalpha_in_stock.html",
            ScrapeResult(Decimal("129.99"), True, "Acme Noise-Cancelling Headphones", "SA-1001"),
        ),
        (
            ShopAlphaScraper(),
            "shopalpha_out_of_stock.html",
            ScrapeResult(Decimal("129.99"), False, "Acme Noise-Cancelling Headphones", "SA-1001"),
        ),
        (
            BetaMartScraper(),
            "betamart_product.html",
            ScrapeResult(Decimal("249.50"), True, "Zenith Mechanical Keyboard", "BM-1001"),
        ),
        (
            BetaMartScraper(),
            "betamart_out_of_stock.html",
            ScrapeResult(Decimal("249.50"), False, "Zenith Mechanical Keyboard", "BM-1001"),
        ),
        (
            GammaGoodsScraper(),
            "gammagoods_product.html",
            ScrapeResult(Decimal("1129.99"), True, "Orion 4K Monitor", "GG-1001"),
        ),
        (
            GammaGoodsScraper(),
            "gammagoods_out_of_stock.html",
            ScrapeResult(Decimal("1129.99"), False, "Orion 4K Monitor", "GG-1001"),
        ),
    ],
)
def test_parse_fixtures(scraper, fixture, expected):
    result = scraper.parse(load(fixture))
    assert result == expected
    assert result.price.as_tuple().exponent == -2


@pytest.mark.parametrize("scraper", [ShopAlphaScraper(), BetaMartScraper(), GammaGoodsScraper()])
def test_malformed_raises(scraper):
    with pytest.raises(ParseError):
        scraper.parse(load("malformed.html"))


@pytest.mark.parametrize("scraper", [ShopAlphaScraper(), BetaMartScraper(), GammaGoodsScraper()])
def test_empty_raises(scraper):
    with pytest.raises(ParseError):
        scraper.parse("")


def test_shopalpha_missing_price():
    html = load("shopalpha_in_stock.html").replace('"price": "129.99",', "")
    with pytest.raises(ParseError):
        ShopAlphaScraper().parse(html)


def test_shopalpha_invalid_price_and_json():
    html = load("shopalpha_in_stock.html").replace("129.99", "abc")
    with pytest.raises(ParseError):
        ShopAlphaScraper().parse(html)
    bad = '<script type="application/ld+json">{not json</script>'
    with pytest.raises(ParseError):
        ShopAlphaScraper().parse(bad)


def test_shopalpha_list_and_graph_forms():
    product = (
        '{"@type": "Product", "name": "X", "sku": "S1", "offers": '
        '{"price": "10", "priceCurrency": "USD", "availability": "https://schema.org/InStock"}}'
    )
    as_list = f'<script type="application/ld+json">[{{"@type":"Thing"}}, {product}]</script>'
    result = ShopAlphaScraper().parse(as_list)
    assert result.price == Decimal("10.00")
    graph = f'<script type="application/ld+json">{{"@graph": [{product}]}}</script>'
    assert ShopAlphaScraper().parse(graph).title == "X"


def test_betamart_missing_price():
    html = load("betamart_product.html").replace('data-price="249.50"', "")
    with pytest.raises(ParseError):
        BetaMartScraper().parse(html)


def test_betamart_bad_stock_and_title():
    html = load("betamart_product.html").replace("in_stock", "maybe")
    with pytest.raises(ParseError):
        BetaMartScraper().parse(html)
    html = load("betamart_product.html").replace("Zenith Mechanical Keyboard", "")
    with pytest.raises(ParseError):
        BetaMartScraper().parse(html)


def test_gammagoods_missing_price():
    html = load("gammagoods_product.html").replace('<span class="price">$1,129.99</span>', "")
    with pytest.raises(ParseError):
        GammaGoodsScraper().parse(html)


def test_gammagoods_bad_price_stock_title():
    scraper = GammaGoodsScraper()
    with pytest.raises(ParseError):
        scraper.parse(load("gammagoods_product.html").replace("$1,129.99", "free"))
    with pytest.raises(ParseError):
        scraper.parse(load("gammagoods_product.html").replace("In stock", "Backordered"))
    with pytest.raises(ParseError):
        scraper.parse(load("gammagoods_product.html").replace("Orion 4K Monitor", ""))
    no_stock = load("gammagoods_product.html").replace('class="stock-status"', 'class="x"')
    with pytest.raises(ParseError):
        scraper.parse(no_stock)


def _ld(payload: str) -> str:
    return f'<script type="application/ld+json">{payload}</script>'


SA_PRODUCT = (
    '{"@type": "Product", "name": " X ", "sku": "S1", "offers": '
    '{"price": "10", "priceCurrency": "USD", "availability": "https://schema.org/InStock"}}'
)


def test_shopalpha_malformed_block_skipped_for_later_valid_block():
    page = _ld("{not json") + _ld(SA_PRODUCT)
    assert ShopAlphaScraper().parse(page).title == "X"


def test_shopalpha_type_list_and_list_offers():
    product = (
        '{"@type": ["Thing", "Product"], "name": "X", "offers": '
        '[{"price": "$1,010.5", "availability": "OutOfStock", "priceCurrency": "USD"}]}'
    )
    result = ShopAlphaScraper().parse(_ld(product))
    assert result.price == Decimal("1010.50")
    assert result.in_stock is False
    assert result.currency == "USD"
    assert result.external_id is None


def test_shopalpha_rejects_non_usd_and_missing_availability():
    eur = '{"@type": "Product", "name": "X", "offers": {"price": "1", "priceCurrency": "EUR"}}'
    with pytest.raises(ParseError) as info:
        ShopAlphaScraper().parse(_ld(eur))
    assert info.value.code == "unsupported_currency"
    no_stock = '{"@type": "Product", "name": "X", "offers": {"price": "1", "priceCurrency": "USD"}}'
    with pytest.raises(ParseError, match="availability"):
        ShopAlphaScraper().parse(_ld(no_stock))


@pytest.mark.parametrize(
    "payload",
    [
        "42",
        '"just a string"',
        '[1, {"@type": "Thing"}]',
        '{"@type": "Thing"}',
        '{"@graph": "nope"}',
        '{"@type": "Product", "name": "X"}',
        '{"@type": "Product", "name": "X", "offers": []}',
        '{"@type": "Product", "name": "X", "offers": "free"}',
        '{"@type": "Product", "offers": {"price": "1", "availability": "InStock"}}',
        '{"@type": "Product", "name": "  ", "offers": {"price": "1", "availability": "InStock"}}',
        '{"@type": "Product", "name": "X", "offers": {"price": "1"}}',
        '{"@type": "Product", "name": "X", "offers": {"price": "1", "availability": 3}}',
    ],
)
def test_shopalpha_bad_json_ld_raises(payload):
    with pytest.raises(ParseError):
        ShopAlphaScraper().parse(_ld(payload))


@pytest.mark.parametrize("raw", ["-1", "NaN", "Infinity", "", None])
def test_parse_price_rejects(raw):
    from app.scrapers.base import parse_price

    with pytest.raises(ParseError):
        parse_price(raw)


def test_parse_error_default_code_and_unsupported_url_error():
    assert ParseError("x").code == "parse_failed"
    assert ParseError("x", code="no_price").code == "no_price"
    assert UnsupportedURLError("x").code == "api_key_required"


def test_matches_handles_invalid_url():
    scraper = ShopAlphaScraper()
    assert scraper.matches("http://shopalpha.mock/x") is True
    assert scraper.matches("http://[::1/x") is False
    assert scraper.matches("/relative") is False


def test_matches_www_and_subdomains():
    scraper = ShopAlphaScraper()
    assert scraper.matches("http://www.shopalpha.mock/x")
    assert scraper.matches("http://m.shopalpha.mock/x")
    assert not scraper.matches("http://notshopalpha.mock/x")


def test_domainless_scraper_never_matches():
    from app.scrapers.generic import GenericScraper

    assert GenericScraper().matches("http://example.com/x") is False


def test_base_parse_not_implemented():
    from app.scrapers.amazon import AmazonScraper

    with pytest.raises(NotImplementedError):
        AmazonScraper().parse("<html></html>")


@pytest.mark.parametrize(
    ("currency", "url", "expected"),
    [
        ("CAD", "https://shop.example.com/p", "CAD"),
        ("USD", "https://shop.example.ca/p", "USD"),
        (None, "https://shop.example.ca/p", "CAD"),
        (None, "https://www.shop.CA./p", "CAD"),
        (None, "https://shop.example.com/p", "USD"),
        (None, "https://canada.com/p", "USD"),
    ],
)
def test_resolve_currency(currency, url, expected):
    from app.scrapers.base import resolve_currency

    assert resolve_currency(currency, url) == expected
