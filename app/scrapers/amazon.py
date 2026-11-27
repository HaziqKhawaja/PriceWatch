from app.scrapers.base import BaseScraper, ScrapeResult, UnsupportedURLError


class AmazonScraper(BaseScraper):
    """Recognized so it can be rejected clearly; Amazon pages are never fetched."""

    key = "amazon"
    domain = "amazon.com"

    def scrape(self, url: str, *, domain: str, rate_limit_seconds: float) -> ScrapeResult:
        raise UnsupportedURLError(
            "Amazon blocks automated price checks; PriceWatch supports it only via Amazon's "
            "official API, which isn't configured"
        )
