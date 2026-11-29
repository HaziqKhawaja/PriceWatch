"""Pure parsers for product listings (SPEC 19.4): Shopify products.json, structured data on a
listing page, and sitemap XML. No I/O; the discovery service fetches and feeds them."""

import json
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal
from urllib.parse import unquote, urljoin, urlsplit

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

MAX_SITEMAP_BYTES = 10 * 1024 * 1024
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


@dataclass(frozen=True)
class SitemapEntry:
    """A sitemap `<loc>`, with the image title and first image URL when the entry has them."""

    loc: str
    title: str | None = None
    image: str | None = None


def _text(element: Any) -> str | None:
    return element.text.strip() if element.text and element.text.strip() else None


def _sitemap_entry(child: Any) -> SitemapEntry | None:
    loc = title = image = None
    for node in child:
        name = _local(node.tag)
        if name == "loc" and loc is None:
            loc = _text(node)
        elif name == "title" and title is None:
            title = _text(node)
        elif name == "image":
            for part in node:
                part_name = _local(part.tag)
                if part_name == "title" and title is None:
                    title = _text(part)
                elif part_name == "loc" and image is None:
                    image = _text(part)
    return SitemapEntry(loc, title, image) if loc else None


def _close_truncated(text: str) -> str:
    """A sitemap cut off mid-document, trimmed after its last complete entry and closed, so
    the usual (defused) parser reads the entries it has."""
    for entry, root in (("</url>", "</urlset>"), ("</sitemap>", "</sitemapindex>")):
        cut = text.rfind(entry)
        if cut != -1:
            return text[: cut + len(entry)] + root
    raise ListingParseError("Truncated sitemap has no complete entry")


def parse_sitemap(
    text: str, *, truncated: bool = False
) -> tuple[Literal["urlset", "index"], list[SitemapEntry]]:
    """The entries of a sitemap `urlset` or `sitemapindex`. Raises ListingParseError for
    malformed or hostile XML (defusedxml) and for documents over 10 MB. A `truncated`
    document (cut at the fetch size cap) yields the entries before the cut."""
    if truncated:
        text = _close_truncated(text)
    if len(text.encode("utf-8", errors="ignore")) > MAX_SITEMAP_BYTES:
        raise ListingParseError("Sitemap is larger than 10 MB")
    try:
        root = parse_xml_string(text)
    except (XMLParseError, DefusedXmlException, ValueError) as exc:
        raise ListingParseError(f"Unreadable sitemap: {exc}") from None
    kind = _local(root.tag)
    if kind not in ("urlset", "sitemapindex"):
        raise ListingParseError("Not a sitemap")
    wanted = "url" if kind == "urlset" else "sitemap"
    found = (_sitemap_entry(child) for child in root if _local(child.tag) == wanted)
    return ("urlset" if kind == "urlset" else "index"), [e for e in found if e is not None]


# Sitemap choice: which root and which index child to read (SPEC 19.4).
_PRODUCT_HINTS = (("product", 3), ("prod-", 2), ("prod_", 2), ("/prod", 2))
_WEAK_HINTS_RE = re.compile(r"(?<![a-z])(?:pdp|items?|sku)(?![a-z])")
_LOCALE_RE = re.compile(r"(?<![a-z])[a-z]{2}[-_][a-z]{2}(?![a-z])", re.IGNORECASE)
_PATH_LOCALE_RE = re.compile(
    r"^/(?:(?P<region>[a-z]{2})/(?P<lang1>[a-z]{2})|(?P<lang2>[a-z]{2})[-_](?P<reg2>[a-z]{2})"
    r"|(?P<lang3>en))(?:/|$)",
    re.IGNORECASE,
)
_US_EN_TOKENS = ("en-us", "en_us", "us-en", "us/en")


def sitemap_product_score(url: str) -> int:
    """How product-like a sitemap URL looks: 3 `product`, 2 `prod-`/`prod_`/`/prod`, 1 for
    the words pdp, item(s) and sku."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return 0
    text = f"{parts.path}?{parts.query}".lower()
    best = max((score for hint, score in _PRODUCT_HINTS if hint in text), default=0)
    if best == 0 and _WEAK_HINTS_RE.search(text):
        return 1
    return best


def _page_locale_tokens(page_url: str) -> tuple[str, ...] | None:
    """Substrings that mark a sitemap URL as the page's locale; None when the path has none."""
    try:
        path = urlsplit(page_url).path
    except ValueError:
        return None
    match = _PATH_LOCALE_RE.match(path)
    if match is None:
        return None
    if match["region"]:
        lang, region = match["lang1"], match["region"]
    elif match["lang2"]:
        lang, region = match["lang2"], match["reg2"]
    else:  # a bare /en/ means US English
        lang, region = "en", "us"
    lang, region = lang.lower(), region.lower()
    tokens = (f"{lang}-{region}", f"{lang}_{region}", f"{region}-{lang}", f"{region}/{lang}")
    return tokens + _US_EN_TOKENS if (lang, region) == ("en", "us") else tokens


def _locale_rank(url: str, tokens: tuple[str, ...] | None) -> int:
    lowered = url.lower()
    has_locale = _LOCALE_RE.search(urlsplit(url).path) is not None
    if tokens is None:  # no locale on the page: unlocalized first, then US English
        if not has_locale:
            return 0
        return 1 if any(t in lowered for t in _US_EN_TOKENS) else 2
    if any(t in lowered for t in tokens):
        return 0
    return 2 if has_locale else 1


def pick_sitemap_root(roots: list[str]) -> str | None:
    """The most product-like declared sitemap, else the first one."""
    if not roots:
        return None
    return max(roots, key=sitemap_product_score)  # max keeps the first of equal scores


def pick_sitemap_child(children: list[str], page_url: str) -> str | None:
    """One child of a sitemap index: product-like first, then the page's locale."""
    if not children:
        return None
    tokens = _page_locale_tokens(page_url)
    ranked = sorted(
        enumerate(children),
        key=lambda pair: (
            -sitemap_product_score(pair[1]),
            _locale_rank(pair[1], tokens),
            pair[0],
        ),
    )
    return ranked[0][1]


_JOINERS = frozenset({"and", "or", "of", "with", "for", "the", "in", "x"})
_PAGE_EXTENSIONS = (".html", ".htm", ".aspx")


def _id_like(token: str) -> bool:
    if token.isdigit():
        return len(token) >= 5
    return len(token) >= 8 and any(c.isdigit() for c in token) and any(c.isalpha() for c in token)


def title_from_url(url: str) -> str | None:
    """A readable title from a product URL's last path segment, or None when nothing is left
    (an id-only slug such as Amazon's `/dp/B0ABCDEF12`)."""
    try:
        segments = [s for s in unquote(urlsplit(url).path).split("/") if s]
    except ValueError:
        return None
    if not segments:
        return None
    slug = segments[-1]
    for extension in _PAGE_EXTENSIONS:
        if slug.lower().endswith(extension):
            slug = slug[: -len(extension)]
    tokens = [t for t in re.split(r"[-_\s]+", slug) if t and not _id_like(t)]
    words = [
        t.lower() if (t.lower() in _JOINERS and i > 0) else t[:1].upper() + t[1:].lower()
        for i, t in enumerate(tokens)
    ]
    return " ".join(words) or None


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower().rstrip(".").removeprefix("www.")
    except ValueError:
        return ""


def filter_product_entries(
    entries: list[SitemapEntry], page_url: str, limit: int
) -> list[SitemapEntry]:
    """Same-host http(s) entries whose path looks like a product page, in order, at most `limit`."""
    host = _host(page_url)
    kept: list[SitemapEntry] = []
    for entry in entries:
        try:
            parts = urlsplit(entry.loc)
        except ValueError:
            continue
        if parts.scheme.lower() not in ("http", "https") or _host(entry.loc) != host:
            continue
        if any(marker in parts.path for marker in PRODUCT_PATH_MARKERS):
            kept.append(entry)
            if len(kept) >= limit:
                break
    return kept
