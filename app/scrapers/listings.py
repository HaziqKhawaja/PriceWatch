"""Pure parsers for product listings (SPEC 19.4): Shopify products.json, structured data on a
listing page, and sitemap XML. No I/O; the discovery service fetches and feeds them."""

import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from defusedxml import DefusedXmlException
from defusedxml.ElementTree import ParseError as XMLParseError
from defusedxml.ElementTree import fromstring as parse_xml_string

from app.scrapers.base import ParseError, normalize_image_url, parse_price
from app.scrapers.structured_data import (
    image_candidate,
    json_ld_item_lists,
    json_ld_products,
    microdata_products,
    result_from_product,
    type_names,
)

MAX_SITEMAP_BYTES = 5 * 1024 * 1024
PRODUCT_PATH_MARKERS = ("/products/", "/product/", "/p/", "/dp/", "/ip/", "/items/")
UNKNOWN_CURRENCY = "UNKNOWN"  # a listing price we can't attribute to USD or CAD


class ListingParseError(ValueError):
    """A sitemap could not be read (malformed, unsafe XML, or over the size cap)."""


@dataclass(frozen=True)
class ListingVariant:
    id: str
    title: str
    price: Decimal
    in_stock: bool | None


@dataclass(frozen=True)
class Candidate:
    """A product found on a listing. `title is None` marks a URL-only candidate that still
    needs enrichment (a product-page scrape)."""

    url: str
    title: str | None = None
    image_url: str | None = None
    price: Decimal | None = None
    price_max: Decimal | None = None
    currency: str | None = None  # None = unspecified dollars
    in_stock: bool | None = None
    variants: tuple[ListingVariant, ...] | None = None

    @property
    def url_only(self) -> bool:
        return self.title is None


# --- Shopify products.json ---------------------------------------------------------------


def _stock(flags: list[bool | None]) -> bool | None:
    if all(f is None for f in flags):
        return None
    return any(f is True for f in flags)


def _shopify_candidate(product: Any, origin: str) -> Candidate | None:
    if not isinstance(product, dict):
        return None
    title, handle = product.get("title"), product.get("handle")
    raw_variants = product.get("variants")
    if not isinstance(title, str) or not title.strip() or not isinstance(handle, str):
        return None
    if not handle.strip() or not isinstance(raw_variants, list):
        return None
    variants: list[ListingVariant] = []
    for raw in raw_variants:
        if not isinstance(raw, dict) or raw.get("id") is None:
            continue
        try:
            price = parse_price(raw.get("price"))
        except ParseError:
            continue
        if price <= 0:
            continue
        available = raw.get("available")
        variants.append(
            ListingVariant(
                id=str(raw["id"]),
                title=str(raw.get("title") or raw["id"]).strip(),
                price=price,
                in_stock=available if isinstance(available, bool) else None,
            )
        )
    if not variants:
        return None
    prices = [v.price for v in variants]
    low, high = min(prices), max(prices)
    image = product.get("image")
    images = product.get("images")
    if not isinstance(image, dict) and isinstance(images, list) and images:
        image = images[0]
    raw_image = image.get("src") if isinstance(image, dict) else None
    return Candidate(
        url=f"{origin}/products/{handle.strip()}",
        title=title.strip(),
        image_url=normalize_image_url(raw_image, origin),
        price=low,
        price_max=high if high != low else None,
        in_stock=_stock([v.in_stock for v in variants]),
        variants=tuple(variants) if high != low else None,
    )


def parse_shopify_products(body: str, origin: str) -> list[Candidate]:
    """Candidates from a Shopify `products.json` body. `variants` is set only when the prices
    differ. Products.json prices are decimal strings ("19.99"), unlike the `.js` cents."""
    try:
        data = json.loads(body)
    except ValueError:
        return []
    products = data.get("products") if isinstance(data, dict) else None
    if not isinstance(products, list):
        return []
    found = (_shopify_candidate(p, origin) for p in products)
    return [c for c in found if c is not None]


# --- structured data ---------------------------------------------------------------------


def _absolute_url(raw: Any, page_url: str) -> str | None:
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
    return resolved


def _node_url(node: dict, page_url: str) -> str | None:
    return _absolute_url(node.get("url"), page_url) or _absolute_url(
        node.get("@id") if str(node.get("@id", "")).startswith(("http://", "https://")) else None,
        page_url,
    )


def _declared_currency(node: dict) -> str:
    offers = node.get("offers")
    for offer in offers if isinstance(offers, list) else [offers]:
        value = offer.get("priceCurrency") if isinstance(offer, dict) else None
        if isinstance(value, str) and value.strip():
            return value.strip().upper()
    return UNKNOWN_CURRENCY


def _product_candidate(
    node: dict, page_url: str, fallback_url: str | None = None
) -> Candidate | None:
    url = _node_url(node, page_url) or fallback_url
    if url is None:
        return None
    name = node.get("name")
    if not isinstance(name, str) or not name.strip():
        return Candidate(url=url)
    image = normalize_image_url(image_candidate(node.get("image")), page_url)
    try:
        result = result_from_product(node)
    except ParseError as exc:
        # An unusable price keeps the product (price unknown); a foreign currency is kept as
        # such so the pipeline can drop it and report it.
        currency = _declared_currency(node) if exc.code == "unsupported_currency" else None
        return Candidate(url=url, title=name.strip(), image_url=image, currency=currency)
    return Candidate(
        url=url,
        title=result.title,
        image_url=image,
        price=result.price,
        in_stock=result.in_stock,
        currency=result.currency,
    )


def _url_only(raw: Any, page_url: str) -> Candidate | None:
    url = _absolute_url(raw, page_url)
    return Candidate(url=url) if url else None


def _list_candidates(item_list: dict, page_url: str) -> list[Candidate]:
    elements = item_list.get("itemListElement")
    if isinstance(elements, dict):
        elements = [elements]
    if not isinstance(elements, list):
        return []
    found: list[Candidate | None] = []
    for element in elements:
        if isinstance(element, str):
            found.append(_url_only(element, page_url))
        elif not isinstance(element, dict):
            continue
        elif "Product" in type_names(element):
            found.append(_product_candidate(element, page_url))
        else:
            item = element.get("item")
            fallback = _absolute_url(element.get("url"), page_url)
            if isinstance(item, dict) and ("Product" in type_names(item) or "name" in item):
                found.append(_product_candidate(item, page_url, fallback))
            elif isinstance(item, dict):
                found.append(_url_only(item.get("url") or item.get("@id") or fallback, page_url))
            elif isinstance(item, str):
                found.append(_url_only(item, page_url))
            else:
                found.append(_url_only(element.get("url"), page_url))
    return [c for c in found if c is not None]


def parse_structured_candidates(html: str | BeautifulSoup, page_url: str) -> list[Candidate]:
    """Every JSON-LD/microdata Product with a URL, plus ItemList entries (full products or
    URL-only). A single URL-less Product on a page without lists is that page's own product."""
    soup = html if isinstance(html, BeautifulSoup) else BeautifulSoup(html, "html.parser")
    nodes = json_ld_products(soup) + microdata_products(soup)
    lists = json_ld_item_lists(soup)
    found = [_product_candidate(node, page_url) for node in nodes]
    for item_list in lists:
        found.extend(_list_candidates(item_list, page_url))
    candidates = [c for c in found if c is not None]
    if not candidates and not lists and len(nodes) == 1:
        own = _product_candidate(nodes[0], page_url, fallback_url=page_url)
        return [own] if own else []
    return candidates


# --- sitemaps ----------------------------------------------------------------------------


def _local(tag: Any) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def parse_sitemap(text: str) -> tuple[Literal["urlset", "index"], list[str]]:
    """The `<loc>` URLs of a sitemap `urlset` or `sitemapindex`. Raises ListingParseError for
    malformed or hostile XML (defusedxml) and for documents over 5 MB."""
    if len(text.encode("utf-8", errors="ignore")) > MAX_SITEMAP_BYTES:
        raise ListingParseError("Sitemap is larger than 5 MB")
    try:
        root = parse_xml_string(text)
    except (XMLParseError, DefusedXmlException, ValueError) as exc:
        raise ListingParseError(f"Unreadable sitemap: {exc}") from None
    kind = _local(root.tag)
    if kind not in ("urlset", "sitemapindex"):
        raise ListingParseError("Not a sitemap")
    entry = "url" if kind == "urlset" else "sitemap"
    urls: list[str] = []
    for child in root:
        if _local(child.tag) != entry:
            continue
        for loc in child:
            if _local(loc.tag) == "loc" and loc.text and loc.text.strip():
                urls.append(loc.text.strip())
                break
    return ("urlset" if kind == "urlset" else "index"), urls


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower().rstrip(".").removeprefix("www.")
    except ValueError:
        return ""


def filter_product_urls(urls: list[str], page_url: str, limit: int) -> list[str]:
    """Same-host http(s) URLs whose path looks like a product page, in order, at most `limit`."""
    host = _host(page_url)
    kept: list[str] = []
    for url in urls:
        try:
            parts = urlsplit(url)
        except ValueError:
            continue
        if parts.scheme.lower() not in ("http", "https") or _host(url) != host:
            continue
        if any(marker in parts.path for marker in PRODUCT_PATH_MARKERS):
            kept.append(url)
            if len(kept) >= limit:
                break
    return kept
