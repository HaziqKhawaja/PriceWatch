import re
from abc import ABC
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from typing import Literal
from urllib.parse import urljoin, urlsplit

from app.services.fetcher import fetch

CENT = Decimal("0.01")
SUPPORTED_CURRENCIES = ("USD", "CAD")

ParseCode = Literal[
    "parse_failed",
    "no_product_data",
    "no_price",
    "ambiguous_price",
    "variant_required",
    "unsupported_currency",
    "currency_changed",
]


class ParseError(Exception):
    """Raised when a page cannot be parsed into a ScrapeResult. `code` says why."""

    def __init__(self, message: str, *, code: ParseCode = "parse_failed"):
        super().__init__(message)
        self.code = code
        # For variant_required on Shopify stores: the parsed `ShopifyVariants`, so add-product
        # can offer the picker (SPEC 20.9). Typed loosely to avoid a scrapers import cycle.
        self.variants: object | None = None


class UnsupportedURLError(Exception):
    """The URL belongs to a retailer PriceWatch deliberately doesn't scrape (yet)."""

    def __init__(self, message: str, *, code: Literal["api_key_required"] = "api_key_required"):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ScrapeResult:
    price: Decimal
    in_stock: bool | None  # None = the store publishes no stock data
    title: str
    external_id: str | None
    currency: str | None = "USD"  # None = unspecified dollars (a "$" price, no currency code)
    image_url: str | None = None  # absolute http(s) URL of the product image, if published


def parse_price(raw: object) -> Decimal:
    """Parse a price like '129.99' or '$1,129.99' into a Decimal quantized to 0.01."""
    if raw is None:
        raise ParseError("Missing price", code="no_price")
    text = re.sub(r"[\s$,]", "", str(raw))
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise ParseError(f"Invalid price: {raw!r}", code="no_price") from None
    if not value.is_finite() or value < 0:
        raise ParseError(f"Invalid price: {raw!r}", code="no_price")
    return value.quantize(CENT)


MAX_IMAGE_URL_LENGTH = 2048


def normalize_image_url(raw: object, page_url: str) -> str | None:
    """Resolve a (possibly relative or protocol-relative) image URL against the page URL.
    Returns None unless the result is an http(s) URL of at most 2,048 characters."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        resolved = urljoin(page_url, raw.strip())
        parts = urlsplit(resolved)
        host = parts.hostname
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not host:
        return None
    return resolved if len(resolved) <= MAX_IMAGE_URL_LENGTH else None


def host_matches(url: str, domain: str) -> bool:
    """True if url's host (lowercased, no leading www.) is `domain` or a subdomain of it."""
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return False
    if host is None:
        return False
    host = host.lower().rstrip(".").removeprefix("www.")
    domain = domain.lower()
    return host == domain or host.endswith("." + domain)


def resolve_currency(currency: str | None, url: str) -> str:
    """An explicit currency wins; unspecified dollars are CAD on a .ca host, else USD."""
    if currency is not None:
        return currency
    try:
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        host = ""
    return "CAD" if host.endswith(".ca") else "USD"


class BaseScraper(ABC):
    key: str  # matches retailers.scraper_key
    domain: str | None = None  # hostname served by this scraper; None = domain-agnostic

    def matches(self, url: str) -> bool:
        return self.domain is not None and host_matches(url, self.domain)

    def scrape(self, url: str, *, domain: str, rate_limit_seconds: float) -> ScrapeResult:
        """Fetch the page politely and parse it; API/JSON strategies override this.
        Raises FetchError, ParseError or UnsupportedURLError."""
        response = fetch(url, domain=domain, rate_limit_seconds=rate_limit_seconds, expect="html")
        result = self.parse(response.text)
        return replace(result, image_url=normalize_image_url(result.image_url, response.url))

    def parse(self, html: str) -> ScrapeResult:
        """Parse product HTML; raise ParseError on missing or invalid data."""
        raise NotImplementedError
