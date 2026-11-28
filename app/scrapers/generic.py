from dataclasses import replace

from bs4 import BeautifulSoup

from app.scrapers.base import BaseScraper, ScrapeResult
from app.scrapers.structured_data import extract_product, og_image


class GenericScraper(BaseScraper):
    """Any page with a single schema.org Product offer in JSON-LD or microdata."""

    key = "generic"
    domain = None

    def parse(self, html: str) -> ScrapeResult:
        soup = BeautifulSoup(html, "html.parser")
        result = extract_product(soup)
        if result.image_url is None:
            result = replace(result, image_url=og_image(soup))
        return result
