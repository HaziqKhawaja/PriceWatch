from app.scrapers.base import BaseScraper, ScrapeResult
from app.services.fetcher import FetchError, fetch

__all__ = ["FetchError", "fetch_html", "scrape"]


def fetch_html(url: str, *, domain: str, rate_limit_seconds: float) -> str:
    """Fetch a product page politely (see app.services.fetcher) and return its HTML."""
    return fetch(url, domain=domain, rate_limit_seconds=rate_limit_seconds).text


def scrape(
    url: str, scraper: BaseScraper, *, domain: str, rate_limit_seconds: float
) -> ScrapeResult:
    """Fetch and parse via the strategy; raises FetchError, ParseError or UnsupportedURLError."""
    return scraper.scrape(url, domain=domain, rate_limit_seconds=rate_limit_seconds)
