from app.scrapers.base import BaseScraper, ScrapeResult
from app.scrapers.structured_data import extract_product


class GenericScraper(BaseScraper):
    """Any page with a single schema.org Product offer in JSON-LD or microdata."""

    key = "generic"
    domain = None

    def parse(self, html: str) -> ScrapeResult:
        return extract_product(html)
