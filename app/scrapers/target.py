from app.scrapers.base import BaseScraper, ScrapeResult
from app.scrapers.structured_data import extract_product


class TargetScraper(BaseScraper):
    """Best-effort: JSON-LD or microdata only. Expect frequent `blocked` status."""

    key = "target"
    domain = "target.com"

    def parse(self, html: str) -> ScrapeResult:
        return extract_product(html)
