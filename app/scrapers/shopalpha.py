from app.scrapers.base import BaseScraper, ParseError, ScrapeResult
from app.scrapers.structured_data import extract_product


class ShopAlphaScraper(BaseScraper):
    key = "shopalpha"
    domain = "shopalpha.mock"

    def parse(self, html: str) -> ScrapeResult:
        result = extract_product(html)
        if result.in_stock is None:  # the mock store always publishes availability
            raise ParseError("Missing availability")
        return result
