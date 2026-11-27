import json
import re
from urllib.parse import parse_qs, quote, urlsplit

from app.config import get_settings
from app.scrapers.base import (
    BaseScraper,
    ParseError,
    ScrapeResult,
    UnsupportedURLError,
    parse_price,
)
from app.services.fetcher import FetchError, fetch, redact

API_ROOT = "https://api.bestbuy.com/v1/products"
SKU_SEGMENT = re.compile(r"^(\d{5,9})\.p$")


def extract_sku(url: str) -> str | None:
    parts = urlsplit(url)
    for value in parse_qs(parts.query).get("skuId", []):
        if value.strip():
            return value.strip()
    for segment in parts.path.split("/"):
        match = SKU_SEGMENT.match(segment)
        if match:
            return match.group(1)
    return None


class BestBuyScraper(BaseScraper):
    key = "bestbuy"
    domain = "bestbuy.com"

    def scrape(self, url: str, *, domain: str, rate_limit_seconds: float) -> ScrapeResult:
        sku = extract_sku(url)
        if sku is None:
            raise ParseError("Couldn't find a Best Buy SKU in this URL", code="no_product_data")
        api_key = get_settings().BESTBUY_API_KEY
        if not api_key:
            raise UnsupportedURLError("Best Buy needs an API key; see README")
        api_url = (
            f"{API_ROOT}/{quote(sku, safe='')}.json?apiKey={quote(api_key, safe='')}"
            "&show=sku,name,salePrice,onlineAvailability"
        )
        try:
            response = fetch(
                api_url,
                domain="bestbuy.com",
                rate_limit_seconds=rate_limit_seconds,
                expect="json",
                check_robots=False,
            )
        except FetchError as exc:
            if exc.code == "blocked":
                # The API answers 401/403 for a bad or revoked key; that is a configuration
                # problem, not a bot wall, so it must not put Best Buy in cooldown.
                raise UnsupportedURLError(
                    "Best Buy rejected the API key; check BESTBUY_API_KEY"
                ) from None
            message = redact(str(exc)).replace(api_key, "***")
            raise FetchError(
                exc.code, message, retry_after=exc.retry_after, block_reason=exc.block_reason
            ) from None
        return self.parse_product_json(response.text, sku=sku)

    def parse_product_json(self, body: str, *, sku: str) -> ScrapeResult:
        try:
            data = json.loads(body)
        except ValueError:
            raise ParseError("Unreadable Best Buy API response") from None
        if not isinstance(data, dict):
            raise ParseError("Unexpected Best Buy API response")
        price = parse_price(data.get("salePrice"))
        if price <= 0:
            raise ParseError("Invalid price", code="no_price")
        name = data.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ParseError("Missing title")
        available = data.get("onlineAvailability")
        return ScrapeResult(
            price=price,
            in_stock=available if isinstance(available, bool) else None,
            title=name.strip(),
            external_id=str(data.get("sku") or sku),
        )
