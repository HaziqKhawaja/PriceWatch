import json
from dataclasses import replace
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup

from app.scrapers.base import (
    CENT,
    BaseScraper,
    ParseError,
    ScrapeResult,
    normalize_image_url,
)
from app.scrapers.generic import GenericScraper
from app.scrapers.listings import Candidate, ListingVariant
from app.scrapers.structured_data import json_ld_products
from app.services.fetcher import FetchError, FetchResponse, fetch


def looks_like_shopify(response: FetchResponse) -> bool:
    """Header or asset signals that the page is served by Shopify (SPEC 16.4.2)."""
    headers = {k.lower(): v for k, v in response.headers.items()}
    return (
        "shopify" in headers.get("powered-by", "").lower()
        or "x-shopid" in headers
        or "cdn.shopify.com" in response.text
    )


def product_handle(url: str) -> str | None:
    """The handle in /products/<handle> or /collections/x/products/<handle>."""
    segments = [s for s in urlsplit(url).path.split("/") if s]
    for i, segment in enumerate(segments[:-1]):
        if segment == "products":
            handle = segments[i + 1].removesuffix(".js").removesuffix(".json")
            return handle or None
    return None


def page_currency(html: str) -> str | None:
    """Currency published on a product page: JSON-LD priceCurrency, else og:price:currency."""
    soup = BeautifulSoup(html, "html.parser")
    for product in json_ld_products(soup):
        offers = product.get("offers")
        for offer in offers if isinstance(offers, list) else [offers]:
            currency = offer.get("priceCurrency") if isinstance(offer, dict) else None
            if isinstance(currency, str) and currency.strip():
                return currency.strip().upper()
    meta = soup.find("meta", attrs={"property": "og:price:currency"})
    content = meta.get("content") if meta is not None else None
    return str(content).strip().upper() if content and str(content).strip() else None


def _cents(value: Any) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, int | str) or not str(value).isdigit():
        raise ParseError("Missing or invalid variant price", code="no_price")
    return (Decimal(int(value)) / 100).quantize(CENT)


class ShopifyScraper(BaseScraper):
    key = "shopify"
    domain = None

    def scrape(self, url: str, *, domain: str, rate_limit_seconds: float) -> ScrapeResult:
        handle = product_handle(url)
        if handle is None:
            raise ParseError("Not a Shopify product URL", code="no_product_data")
        parts = urlsplit(url)
        api_url = f"{parts.scheme}://{parts.netloc}/products/{handle}.js"
        try:
            response = fetch(
                api_url, domain=domain, rate_limit_seconds=rate_limit_seconds, expect="json"
            )
        except FetchError as exc:
            if exc.code != "not_found":
                raise
            # Headless storefronts have no .js endpoint: read the page's own structured data.
            return GenericScraper().scrape(
                url, domain=domain, rate_limit_seconds=rate_limit_seconds
            )
        wanted = parse_qs(parts.query).get("variant", [None])[0]
        result = self.parse_product_json(response.text, variant=wanted)
        return replace(result, image_url=normalize_image_url(result.image_url, api_url))

    def parse_product_json(self, body: str, *, variant: str | None = None) -> ScrapeResult:
        try:
            data = json.loads(body)
        except ValueError:
            raise ParseError("Unreadable Shopify product JSON") from None
        variants = data.get("variants") if isinstance(data, dict) else None
        if not isinstance(variants, list) or not all(isinstance(v, dict) for v in variants):
            raise ParseError("Shopify product has no variants", code="no_price")
        if not variants:
            raise ParseError("Shopify product has no variants", code="no_price")
        title = data.get("title")
        if not isinstance(title, str) or not title.strip():
            raise ParseError("Missing title")

        if variant is not None:
            chosen = [v for v in variants if str(v.get("id")) == variant]
            if not chosen:
                raise ParseError(
                    "The selected variant was not found; paste a URL with a valid variant",
                    code="variant_required",
                )
            picked = chosen[0]
            price = _cents(picked.get("price"))
            in_stock: bool | None = _available(picked)
        else:
            prices = {_cents(v.get("price")) for v in variants}
            if len(prices) > 1:
                raise ParseError("Several variants with different prices", code="variant_required")
            price = prices.pop()
            picked = variants[0]
            flags = [_available(v) for v in variants]
            in_stock = any(f is True for f in flags) if any(f is not None for f in flags) else None
        external_id = picked.get("sku") or picked.get("id")
        return ScrapeResult(
            price=price,
            in_stock=in_stock,
            title=title.strip(),
            external_id=str(external_id).strip() if external_id else None,
            currency=None,  # the .js endpoint publishes no currency
            image_url=_image(picked, data),
        )


def parse_listing_json(body: str, origin: str) -> Candidate:
    """A discovery candidate from a `/products/<handle>.js` body (prices in cents). Unlike
    `ShopifyScraper.parse_product_json`, differing variant prices are kept as `variants`.
    Raises ParseError."""
    try:
        data = json.loads(body)
    except ValueError:
        raise ParseError("Unreadable Shopify product JSON") from None
    raw = data.get("variants") if isinstance(data, dict) else None
    if not isinstance(raw, list) or not raw or not all(isinstance(v, dict) for v in raw):
        raise ParseError("Shopify product has no variants", code="no_price")
    title = data.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ParseError("Missing title")
    variants = [
        ListingVariant(
            id=str(v["id"]),
            title=str(v.get("title") or v["id"]).strip(),
            price=_cents(v.get("price")),
            in_stock=_available(v),
        )
        for v in raw
        if v.get("id") is not None
    ]
    if not variants:
        raise ParseError("Shopify product has no variants", code="no_price")
    prices = [v.price for v in variants]
    low, high = min(prices), max(prices)
    flags = [v.in_stock for v in variants]
    in_stock = any(f is True for f in flags) if any(f is not None for f in flags) else None
    return Candidate(
        url=f"{origin}/products/{data.get('handle') or ''}",
        title=title.strip(),
        image_url=normalize_image_url(_image(raw[0], data), origin),
        price=low,
        price_max=high if high != low else None,
        in_stock=in_stock,
        variants=tuple(variants) if high != low else None,
    )


def _image_value(value: Any) -> str | None:
    """A string URL, or the `src` of an image object (the .json shape)."""
    if isinstance(value, dict):
        value = value.get("src")
    return value.strip() if isinstance(value, str) and value.strip() else None


def _image(variant: dict, product: dict) -> str | None:
    """The variant's featured image, else the product's featured image or first image."""
    candidates = [variant.get("featured_image"), product.get("featured_image")]
    images = product.get("images")
    if isinstance(images, list) and images:
        candidates.append(images[0])
    return next((u for u in map(_image_value, candidates) if u), None)


def _available(variant: dict) -> bool | None:
    value = variant.get("available")
    return value if isinstance(value, bool) else None
