import json
from dataclasses import dataclass, replace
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


def variant_url(origin: str, handle: str, variant_id: str) -> str:
    """The product URL of one variant (what POST /products takes, SPEC 20.9)."""
    return f"{origin}/products/{handle}?variant={variant_id}"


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


DEFAULT_VARIANT_TITLE = "Default Title"


def variant_title_suffix(product_title: str, variant_title: str | None, count: int) -> str:
    """ "<product> — <variant>" for a chosen variant of a multi-variant product (SPEC 20.4)."""
    variant_title = (variant_title or "").strip()
    if count > 1 and variant_title and variant_title != DEFAULT_VARIANT_TITLE:
        return f"{product_title} \u2014 {variant_title}"
    return product_title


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
        try:
            result = self.parse_product_json(response.text, variant=wanted)
        except ParseError as exc:
            if exc.code == "variant_required":
                # Let add-product offer the picker (SPEC 20.9); unparseable leaves it None.
                try:
                    exc.variants = parse_variants_json(response.text, api_url)
                except ParseError:
                    exc.variants = None
            raise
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
            title = variant_title_suffix(title.strip(), picked.get("title"), len(variants))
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


@dataclass(frozen=True)
class ShopifyVariant:
    id: str
    title: str
    options: tuple[str, ...]  # option1..option3, in the order of ShopifyVariants.options
    price: Decimal
    available: bool | None
    image_url: str | None
    sku: str | None


@dataclass(frozen=True)
class ShopifyVariants:
    title: str
    options: tuple[tuple[str, tuple[str, ...]], ...]  # (group name, values) in store order
    variants: tuple[ShopifyVariant, ...]


def _option_groups(data: dict, raw: list[dict]) -> list[tuple[str, list[str]]]:
    """Option groups from `options` (strings or {name, values}); values default to those
    seen in the variants' option1..3."""
    options = data.get("options")
    options = options if isinstance(options, list) else []
    groups: list[tuple[str, list[str]]] = []
    for n, option in enumerate(options):
        name = option.get("name") if isinstance(option, dict) else option
        name = str(name).strip() if isinstance(name, str) and name.strip() else f"Option {n + 1}"
        values = option.get("values") if isinstance(option, dict) else None
        if isinstance(values, list) and values:
            listed = [str(v).strip() for v in values if isinstance(v, str | int) and str(v).strip()]
        else:
            listed = []
        seen = {v for v in listed}
        for v in raw:
            value = v.get(f"option{n + 1}")
            if isinstance(value, str) and value.strip() and value.strip() not in seen:
                seen.add(value.strip())
                listed.append(value.strip())
        groups.append((name, listed))
    return groups


def parse_variants_json(body: str, base_url: str | None = None) -> ShopifyVariants:
    """Option groups and variants from a `/products/<handle>.js` body (SPEC 20.4).
    Variants with unreadable prices are skipped. Raises ParseError."""
    try:
        data = json.loads(body)
    except ValueError:
        raise ParseError("Unreadable Shopify product JSON") from None
    raw = data.get("variants") if isinstance(data, dict) else None
    if not isinstance(raw, list) or not all(isinstance(v, dict) for v in raw):
        raise ParseError("Shopify product has no variants", code="no_price")
    title = data.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ParseError("Missing title")
    groups = _option_groups(data, raw)
    if (
        len(groups) == 1
        and groups[0][0] == "Title"
        and set(groups[0][1]) <= {DEFAULT_VARIANT_TITLE}
    ):
        groups = []
    variants: list[ShopifyVariant] = []
    for v in raw:
        if v.get("id") is None:
            continue
        try:
            price = _cents(v.get("price"))
        except ParseError:
            continue
        image = _image(v, data)
        sku = v.get("sku")
        variants.append(
            ShopifyVariant(
                id=str(v["id"]),
                title=str(v.get("title") or v["id"]).strip(),
                options=tuple(
                    str(v.get(f"option{n + 1}") or "").strip() for n in range(len(groups))
                ),
                price=price,
                available=_available(v),
                image_url=normalize_image_url(image, base_url) if base_url else image,
                sku=sku.strip() if isinstance(sku, str) and sku.strip() else None,
            )
        )
    if not variants:
        raise ParseError("Shopify product has no usable variants", code="no_price")
    return ShopifyVariants(
        title=title.strip(),
        options=tuple((name, tuple(values)) for name, values in groups),
        variants=tuple(variants),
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
