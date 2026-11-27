from decimal import Decimal

import pytest
import responses

from app.scrapers.base import ParseError
from app.scrapers.generic import GenericScraper
from tests.unit.fetch_support import polite_fixture  # noqa: F401
from tests.unit.scraper_support import real_html

URL = "http://shop.example/p/1"


def test_generic_properties():
    scraper = GenericScraper()
    assert (scraper.key, scraper.domain) == ("generic", None)
    assert scraper.matches(URL) is False


def test_parse_is_structured_data():
    result = GenericScraper().parse(real_html("generic_jsonld_in_stock.html"))
    assert result.price == Decimal("89.50")
    with pytest.raises(ParseError) as info:
        GenericScraper().parse(real_html("generic_no_structured_data.html"))
    assert info.value.code == "no_product_data"


@responses.activate
def test_scrape_fetches_html_and_parses():
    responses.get("http://shop.example/robots.txt", status=404)
    responses.get(URL, body=real_html("generic_jsonld_in_stock.html"), content_type="text/html")
    result = GenericScraper().scrape(URL, domain="shop.example", rate_limit_seconds=1)
    assert result.title == "Trail Backpack 30L"
    assert len(responses.calls) == 2
