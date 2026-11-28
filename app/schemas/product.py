from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

Money = Annotated[Decimal, PlainSerializer(lambda v: f"{v:.2f}", return_type=str)]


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
    last_scraped_at: datetime | None
    created_at: datetime
    scrape_status: ScrapeStatus
    scrape_error_code: str | None
    scrape_error: str | None
    next_scrape_at: datetime | None


class ProductWithWatch(ProductRead):
    watch: WatchSummary
