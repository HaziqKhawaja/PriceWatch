from dataclasses import dataclass, replace

from app.scrapers.amazon import AmazonScraper
from app.scrapers.base import (
    SUPPORTED_CURRENCIES,
    BaseScraper,
    ParseError,
    ScrapeResult,
    normalize_image_url,
)
from app.scrapers.bestbuy import BestBuyScraper
from app.scrapers.betamart import BetaMartScraper
from app.scrapers.gammagoods import GammaGoodsScraper
from app.scrapers.generic import GenericScraper
from app.scrapers.shopalpha import ShopAlphaScraper
from app.scrapers.shopify import (
    ShopifyScraper,
    looks_like_shopify,
    page_currency,
    product_handle,
)
from app.scrapers.target import TargetScraper
from app.scrapers.walmart import WalmartScraper
from app.services.fetcher import FetchError, fetch

REGISTRY: dict[str, BaseScraper] = {
    scraper.key: scraper
    for scraper in (
        ShopAlphaScraper(),
        BetaMartScraper(),
        GammaGoodsScraper(),
        BestBuyScraper(),
        AmazonScraper(),
        WalmartScraper(),
        TargetScraper(),
        ShopifyScraper(),
        GenericScraper(),
    )
}


def get_scraper_by_key(key: str) -> BaseScraper | None:
    return REGISTRY.get(key)


def get_scraper_for_url(url: str) -> BaseScraper | None:
    """The domain-bound scraper for this URL (domain-agnostic strategies never match)."""
    for scraper in REGISTRY.values():
        if scraper.matches(url):
            return scraper
    return None


@dataclass(frozen=True)
class Detection:
    scraper: BaseScraper  # the strategy that worked
    result: ScrapeResult


def detect(url: str, *, domain: str, rate_limit_seconds: float) -> Detection:
    """Pick and run a strategy for a URL on an unknown domain. Fetches the page once;
    Shopify stores then also fetch <origin>/products/<handle>.js. Raises FetchError,
    ParseError or UnsupportedURLError."""
    bound = get_scraper_for_url(url)
    if bound is not None:
        return Detection(
            bound, bound.scrape(url, domain=domain, rate_limit_seconds=rate_limit_seconds)
        )

    response = fetch(url, domain=domain, rate_limit_seconds=rate_limit_seconds, expect="html")
    if looks_like_shopify(response) and product_handle(url):
        currency = page_currency(response.text)
        if currency is not None and currency not in SUPPORTED_CURRENCIES:
            raise ParseError(f"Unsupported currency {currency}", code="unsupported_currency")
        shopify = REGISTRY["shopify"]
        try:
            result = shopify.scrape(url, domain=domain, rate_limit_seconds=rate_limit_seconds)
        except FetchError as exc:
            if exc.code != "not_found":  # a false positive: fall back to the page's own data
                raise
        else:
            return Detection(shopify, replace(result, currency=currency))
    generic = REGISTRY["generic"]
    result = generic.parse(response.text)
    return Detection(
        generic, replace(result, image_url=normalize_image_url(result.image_url, response.url))
    )
