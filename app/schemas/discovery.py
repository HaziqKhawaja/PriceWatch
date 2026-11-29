"""Website product discovery (SPEC 19.3)."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.schemas.product import Currency, ImageURL, Money, ProductWithWatch

DiscoveryStrategy = Literal["shopify", "structured_data", "sitemap"]


class DiscoverRequest(BaseModel):
    # Validated by the discovery service, which reports invalid_url / unsafe_url (spec 16.7).
    url: Annotated[str, Field(max_length=2048)]


class DiscoveredVariant(BaseModel):
    id: str
    title: str
    price: Money
    in_stock: bool | None


class DiscoveredItem(BaseModel):
    key: str
    url: str
    title: str
    image_url: ImageURL
    price: Money | None
    price_max: Money | None
    currency: Currency
    in_stock: bool | None
    variants: list[DiscoveredVariant] | None
    watching: bool
    product_id: int | None


class DiscoveryRead(BaseModel):
    discovery_id: str
    source_url: str
    domain: str
    strategy: DiscoveryStrategy | None  # None when nothing was found
    total_found: int
    truncated: bool
    expires_at: datetime
    items: list[DiscoveredItem]


class DiscoveryAddItem(BaseModel):
    key: Annotated[str, Field(max_length=16)]
    variant_id: Annotated[str, Field(max_length=64)] | None = None


class DiscoveryAddRequest(BaseModel):
    items: Annotated[list[DiscoveryAddItem], Field(min_length=1, max_length=60)]


class DiscoveryAddFailure(BaseModel):
    key: str
    code: str
    message: str


class DiscoveryAddResult(BaseModel):
    added: list[ProductWithWatch]
    already_watching: list[ProductWithWatch]
    failed: list[DiscoveryAddFailure]
    # Item key -> product id for every item in `added` or `already_watching`.
    product_ids: dict[str, int]
