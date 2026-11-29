from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, PlainSerializer

from app.services.tokens import create_image_token

Money = Annotated[Decimal, PlainSerializer(lambda v: f"{v:.2f}", return_type=str)]


IMAGE_PROXY_PREFIX = "/api/v1/images/"


def image_proxy_path(value: str | None) -> str | None:
    """The retailer image URL as a same-origin proxy path. Idempotent: a value that is
    already a proxy path passes through (responses are re-validated into subclasses)."""
    if value is None or value.startswith(IMAGE_PROXY_PREFIX):
        return value
    return IMAGE_PROXY_PREFIX + create_image_token(value)


ImageURL = Annotated[str | None, BeforeValidator(image_proxy_path)]


def _check_url(value: str) -> str:
    value = value.strip()
    try:
        parts = urlsplit(value)
        host = parts.hostname
    except ValueError:
        raise ValueError("Invalid URL") from None
    if parts.scheme.lower() not in ("http", "https") or not host:
        raise ValueError("URL must be an absolute http(s) URL")
    return value


Currency = Literal["USD", "CAD"]
ScrapeStatus = Literal["ok", "blocked", "disallowed", "fetch_failed", "parse_failed"]


class ProductCreate(BaseModel):
    # Validated by the add-product service, which reports invalid_url / unsafe_url (spec 16.7).
    url: Annotated[str, Field(max_length=2048)]


class RetailerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    domain: str


class WatchSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    target_price: Money | None
    notify_on_restock: bool
    active: bool


class ProductRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    retailer: RetailerRead
    url: str
    title: str
    external_id: str | None
    currency: Currency
    current_price: Money | None
    in_stock: bool | None
    image_url: ImageURL
    last_scraped_at: datetime | None
    created_at: datetime
    scrape_status: ScrapeStatus
    scrape_error_code: str | None
    scrape_error: str | None
    next_scrape_at: datetime | None
    supports_variants: bool


class ProductWithWatch(ProductRead):
    watch: WatchSummary
