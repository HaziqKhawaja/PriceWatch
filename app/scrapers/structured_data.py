"""schema.org Product extraction from JSON-LD and microdata (SPEC 16.4.1)."""

import json
from dataclasses import replace
from decimal import Decimal
from typing import Any

from bs4 import BeautifulSoup, Tag

from app.scrapers.base import SUPPORTED_CURRENCIES, ParseError, ScrapeResult, parse_price

IN_STOCK = frozenset({"InStock", "LimitedAvailability", "OnlineOnly"})
ID_FIELDS = ("sku", "gtin13", "gtin12", "gtin8", "gtin", "productID")


def type_names(node: Any) -> list[str]:
    raw = node.get("@type") if isinstance(node, dict) else None
    values = raw if isinstance(raw, list) else [raw]
    return [v.rstrip("/").rsplit("/", 1)[-1] for v in values if isinstance(v, str)]


def _collect_json_ld(data: Any, out: list[dict]) -> None:
    if isinstance(data, list):
        for item in data:
            _collect_json_ld(item, out)
    elif isinstance(data, dict):
        if "Product" in type_names(data):
            out.append(data)
        elif isinstance(data.get("@graph"), list):
            _collect_json_ld(data["@graph"], out)


def _json_ld_blocks(soup: BeautifulSoup) -> list[Any]:
    blocks: list[Any] = []
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            blocks.append(json.loads(script.string or script.get_text()))
        except ValueError:
            continue
    return blocks


def json_ld_products(soup: BeautifulSoup) -> list[dict]:
    found: list[dict] = []
    for data in _json_ld_blocks(soup):
        _collect_json_ld(data, found)
    return found


def _collect_nested(data: Any, type_name: str, out: list[dict]) -> None:
    if isinstance(data, list):
        for item in data:
            _collect_nested(item, type_name, out)
    elif isinstance(data, dict):
        if type_name in type_names(data):
            out.append(data)
        else:
            for value in data.values():
                _collect_nested(value, type_name, out)


def json_ld_item_lists(soup: BeautifulSoup) -> list[dict]:
    """Every JSON-LD ItemList, wherever it is nested (@graph, CollectionPage.mainEntity, ...)."""
    found: list[dict] = []
    for data in _json_ld_blocks(soup):
        _collect_nested(data, "ItemList", found)
    return found


# --- microdata --------------------------------------------------------------


def _itemtype_name(tag: Tag) -> str:
    raw = tag.get("itemtype")
    text = " ".join(raw) if isinstance(raw, list) else str(raw or "")
    return text.strip().rstrip("/").rsplit("/", 1)[-1] if "schema.org" in text else ""


def item_value(tag: Tag) -> str:
    content = tag.get("content")
    if content is not None:
        return str(content).strip()
    for attr in ("href", "src"):
        if tag.name in ("a", "link", "img") and tag.get(attr):
            return str(tag[attr]).strip()
    return tag.get_text(" ", strip=True)


def _scope_props(scope: Tag) -> list[Tag]:
    """itemprop elements belonging to `scope` (nested scopes count as one prop)."""
    props: list[Tag] = []

    def walk(parent: Tag) -> None:
        for child in parent.find_all(True, recursive=False):
            if child.has_attr("itemprop"):
                props.append(child)
            if not child.has_attr("itemscope"):
                walk(child)

    walk(scope)
    return props


def _scope_to_dict(scope: Tag) -> dict:
    node: dict[str, Any] = {"@type": _itemtype_name(scope)}
    for prop in _scope_props(scope):
        value: Any = _scope_to_dict(prop) if prop.has_attr("itemscope") else item_value(prop)
        for name in str(prop.get("itemprop") or "").split():
            if name == "offers":
                node.setdefault("offers", []).append(value)
            elif name not in node:
                node[name] = value
    return node


def microdata_products(soup: BeautifulSoup) -> list[dict]:
    return [
        _scope_to_dict(tag)
        for tag in soup.find_all(attrs={"itemscope": True, "itemtype": True})
        if _itemtype_name(tag) == "Product"
    ]


# --- one product node -> ScrapeResult ---------------------------------------


def _first_dict(value: Any) -> dict | None:
    if isinstance(value, list):
        return next((v for v in value if isinstance(v, dict) and v.get("price") is not None), None)
    return value if isinstance(value, dict) else None


def _offer_price(offer: dict) -> tuple[Decimal, str | None, str]:
    """(price, currency or None, raw price text) for one Offer."""
    spec = _first_dict(offer.get("priceSpecification"))
    raw = offer.get("price")
    currency = offer.get("priceCurrency")
    if raw is None and spec is not None:
        raw = spec.get("price")
        currency = currency or spec.get("priceCurrency")
    price = parse_price(raw)  # ParseError(no_price) when missing or unparseable
    if price <= 0:
        raise ParseError(f"Invalid price: {raw!r}", code="no_price")
    cur = currency.strip().upper() if isinstance(currency, str) and currency.strip() else None
    return price, cur, str(raw)


def _availability(offers: list[dict]) -> bool | None:
    known: list[bool] = []
    for offer in offers:
        value = offer.get("availability")
        if isinstance(value, str) and value.strip():
            name = value.strip().rsplit("/", 1)[-1].rsplit(":", 1)[-1]
            known.append(name in IN_STOCK)
    if not known:
        return None
    return any(known)


def image_candidate(value: Any) -> str | None:
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, list):
        return next((c for c in map(image_candidate, value) if c), None)
    if isinstance(value, dict):
        return image_candidate(value.get("url")) or image_candidate(value.get("contentUrl"))
    return None


def og_image(soup: BeautifulSoup) -> str | None:
    meta = soup.find("meta", attrs={"property": "og:image"})
    content = meta.get("content") if meta is not None else None
    return str(content).strip() or None if content else None


def result_from_product(product: dict) -> ScrapeResult:
    raw_offers = product.get("offers")
    offers = raw_offers if isinstance(raw_offers, list) else [raw_offers]
    offers = [o for o in offers if o is not None]
    if not offers or not all(isinstance(o, dict) for o in offers):
        raise ParseError("Product has no usable offers", code="no_price")
    if any("AggregateOffer" in type_names(o) for o in offers):
        raise ParseError("Product has a price range", code="ambiguous_price")

    parsed = [_offer_price(o) for o in offers]
    if len({(price, cur) for price, cur, _ in parsed}) > 1:
        raise ParseError(
            "Product has several offers with different prices", code="variant_required"
        )
    price, currency, raw = parsed[0]
    if currency is None:
        if "$" not in raw:
            raise ParseError("Price has no currency", code="unsupported_currency")
    elif currency not in SUPPORTED_CURRENCIES:
        raise ParseError(f"Unsupported currency {currency}", code="unsupported_currency")

    title = product.get("name")
    if not isinstance(title, str) or not title.strip():
        raise ParseError("Missing title")
    external_id = next((str(product[f]).strip() for f in ID_FIELDS if product.get(f)), None)
    return ScrapeResult(
        price=price,
        in_stock=_availability(offers),
        title=title.strip(),
        external_id=external_id or None,
        currency=currency,
        image_url=image_candidate(product.get("image")),
    )


def extract_product(html_or_soup: str | BeautifulSoup) -> ScrapeResult:
    """Extract the single Product from a page; raises ParseError with a specific code."""
    soup = (
        html_or_soup
        if isinstance(html_or_soup, BeautifulSoup)
        else BeautifulSoup(html_or_soup, "html.parser")
    )
    nodes = json_ld_products(soup) + microdata_products(soup)
    if not nodes:
        raise ParseError("No Product structured data found", code="no_product_data")

    results: list[ScrapeResult] = []
    errors: list[tuple[ParseError, str | None]] = []
    for node in nodes:
        try:
            results.append(result_from_product(node))
        except ParseError as exc:
            name = node.get("name")
            errors.append((exc, name.strip() if isinstance(name, str) else None))
    if not results:
        raise errors[0][0]
    if len(nodes) == 1:
        return results[0]

    # Several nodes: the same product is often published as both JSON-LD and microdata.
    first = results[0]
    titles = {r.title for r in results}
    if any(r.price != first.price for r in results) or any(n not in titles for _, n in errors):
        raise ParseError("Page has several products with different prices", code="ambiguous_price")
    if first.image_url is None:
        first = replace(first, image_url=next((r.image_url for r in results if r.image_url), None))
    return first
