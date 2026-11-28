import json
from typing import Any

from bs4 import BeautifulSoup

from app.scrapers.base import (
    SUPPORTED_CURRENCIES,
    BaseScraper,
    ParseError,
    ScrapeResult,
    parse_price,
)
from app.scrapers.structured_data import extract_product


def _dig(data: Any, *path: str) -> Any:
    for part in path:
        if not isinstance(data, dict):
            return None
        data = data.get(part)
    return data


class WalmartScraper(BaseScraper):
    """Best-effort: JSON-LD first, then the embedded __NEXT_DATA__ JSON."""

    key = "walmart"
    domain = "walmart.com"

    def parse(self, html: str) -> ScrapeResult:
        soup = BeautifulSoup(html, "html.parser")
        try:
            return extract_product(soup)
        except ParseError as exc:
            if exc.code != "no_product_data":
                raise
        return self._from_next_data(soup)

    def _from_next_data(self, soup: BeautifulSoup) -> ScrapeResult:
        script = soup.find("script", id="__NEXT_DATA__")
        if script is None:
            raise ParseError("No Product data found", code="no_product_data")
        try:
            data = json.loads(script.string or script.get_text())
        except ValueError:
            raise ParseError("Unreadable __NEXT_DATA__") from None
        product = _dig(data, "props", "pageProps", "initialData", "data", "product")
        if not isinstance(product, dict):
            raise ParseError("No Product data found", code="no_product_data")

        amount = _dig(product, "priceInfo", "currentPrice", "price")
        if amount is None or isinstance(amount, bool):
            raise ParseError("Missing price", code="no_price")
        price = parse_price(amount)
        if price <= 0:
            raise ParseError("Invalid price", code="no_price")
        currency = _dig(product, "priceInfo", "currentPrice", "currencyUnit")
        if isinstance(currency, str) and currency.strip():
            currency = currency.strip().upper()
            if currency not in SUPPORTED_CURRENCIES:
                raise ParseError(f"Unsupported currency {currency}", code="unsupported_currency")
        else:
            currency = None
        title = product.get("name")
        if not isinstance(title, str) or not title.strip():
            raise ParseError("Missing title")
        status = product.get("availabilityStatus")
        in_stock = status == "IN_STOCK" if isinstance(status, str) and status else None
        item_id = product.get("usItemId")
        return ScrapeResult(
            price=price,
            in_stock=in_stock,
            title=title.strip(),
            external_id=str(item_id) if item_id else None,
            currency=currency,
        )
