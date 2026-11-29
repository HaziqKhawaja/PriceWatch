"""Variant picker for Shopify products (SPEC 20)."""

import math
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Product, User, Watch
from app.schemas.variants import ProductVariant, ProductVariantsRead, VariantOption
from app.scrapers.base import ParseError, ScrapeResult
from app.scrapers.shopify import (
    ShopifyVariants,
    parse_variants_json,
    product_handle,
    variant_title_suffix,
)
from app.services.auth_limits import SlidingWindowLimiter
from app.services.fetcher import FetchError, fetch
from app.services.products import (
    AddProductError,
    _check_retailer_usable,
    create_product,
    map_scrape_error,
    mark_blocked,
    normalize_url,
    strip_tracking_params,
)

CACHE_TTL_SECONDS = 600
CACHE_MAX_ENTRIES = 500
WINDOW_SECONDS = 3600


class VariantsCache:
    """In-memory LRU with a TTL, keyed by origin + /products/<handle> (SPEC 20.3)."""

    def __init__(
        self,
        max_entries: int = CACHE_MAX_ENTRIES,
        ttl_seconds: float = CACHE_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max = max_entries
        self._ttl = ttl_seconds
        self._clock = clock
        self._entries: OrderedDict[str, tuple[float, ShopifyVariants]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> ShopifyVariants | None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if entry[0] <= self._clock():
                del self._entries[key]
                return None
            self._entries.move_to_end(key)
            return entry[1]

    def put(self, key: str, value: ShopifyVariants) -> None:
        with self._lock:
            self._entries[key] = (self._clock() + self._ttl, value)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


variants_cache = VariantsCache()
# Keyed by str(user.id); counts live fetches only. The limit is refreshed from settings per use.
variants_hits = SlidingWindowLimiter(30, WINDOW_SECONDS)


def _base(product: Product) -> tuple[str, str]:
    """(origin, handle) of an eligible product."""
    handle = product_handle(product.url)
    parts = urlsplit(product.url)
    assert handle is not None
    return f"{parts.scheme}://{parts.netloc}", handle


def _load(db: Session, user: User, product: Product) -> ShopifyVariants:
    """The variant list for an eligible product: the cache, else one rate-limited fetch."""
    if not product.supports_variants:
        raise AddProductError(
            "variants_unsupported", "Variant picking is only available for Shopify stores.", 409
        )
    retailer = product.retailer
    _check_retailer_usable(retailer)
    origin, handle = _base(product)
    key = f"{origin}/products/{handle}"
    cached = variants_cache.get(key)
    if cached is not None:
        return cached

    variants_hits.limit = get_settings().VARIANTS_RATE_LIMIT_PER_HOUR
    wait = variants_hits.retry_after(str(user.id))
    if wait is not None:
        minutes = max(1, math.ceil(wait / 60))
        unit = "minute" if minutes == 1 else "minutes"
        raise AddProductError(
            "rate_limited",
            f"Too many variant lookups. Try again in {minutes} {unit}.",
            429,
            retry_after=wait,
        )
    variants_hits.hit(str(user.id))
    api_url = f"{key}.js"
    try:
        response = fetch(
            api_url,
            domain=retailer.domain,
            rate_limit_seconds=retailer.rate_limit_seconds,
            expect="json",
        )
        data = parse_variants_json(response.text, api_url)
    except FetchError as exc:
        if exc.code == "not_found":
            raise AddProductError(
                "variants_unavailable", "This store doesn't publish its variants.", 409
            ) from exc
        if exc.code == "blocked":
            mark_blocked(db, retailer, exc)
        raise map_scrape_error(exc) from exc
    except ParseError as exc:
        if exc.code == "no_price":
            raise AddProductError(
                "variants_unavailable", "This store doesn't publish its variants.", 409
            ) from exc
        raise map_scrape_error(exc) from exc
    variants_cache.put(key, data)
    return data


def _current_variant_id(product: Product, data: ShopifyVariants) -> str | None:
    wanted = parse_qs(urlsplit(product.url).query).get("variant", [None])[0]
    if wanted is not None:
        return wanted
    return data.variants[0].id if len(data.variants) == 1 else None


def get_variants(db: Session, user: User, product: Product) -> ProductVariantsRead:
    data = _load(db, user, product)
    return ProductVariantsRead(
        product_id=product.id,
        title=data.title,
        currency=product.currency,
        current_variant_id=_current_variant_id(product, data),
        options=[VariantOption(name=n, values=list(v)) for n, v in data.options],
        variants=[
            ProductVariant(
                id=v.id,
                title=v.title,
                options=list(v.options),
                price=v.price,
                in_stock=v.available,
                image_url=v.image_url,
            )
            for v in data.variants
        ],
    )


def change_variant(
    db: Session, user: User, watch_id: int, variant_id: str
) -> tuple[Product, Watch]:
    """Move the user's watch to another variant of its product (SPEC 20.3).
    Raises LookupError for an unknown watch and AddProductError otherwise."""
    watch = db.scalar(select(Watch).where(Watch.id == watch_id, Watch.user_id == user.id))
    if watch is None:
        raise LookupError("Watch not found")
    current = watch.product
    data = _load(db, user, current)
    variant = next((v for v in data.variants if v.id == variant_id), None)
    if variant is None:
        raise AddProductError("invalid_variant", "That variant doesn't exist.", 422)

    origin, handle = _base(current)
    target = strip_tracking_params(
        normalize_url(f"{origin}/products/{handle}?variant={variant.id}")
    )
    if target == current.url:
        return current, watch

    product = db.scalar(select(Product).where(Product.url == target))
    if product is not None and db.scalar(
        select(Watch.id).where(Watch.user_id == user.id, Watch.product_id == product.id)
    ):
        raise AddProductError("already_watching", "You're already watching this variant.", 409)
    if product is None:
        result = ScrapeResult(
            price=variant.price,
            in_stock=variant.available,
            title=variant_title_suffix(data.title, variant.title, len(data.variants)),
            external_id=variant.sku or variant.id,
            currency=current.currency,
            image_url=variant.image_url,
        )
        product, _ = create_product(
            db,
            normalized=target,
            domain=current.retailer.domain,
            retailer=current.retailer,
            result=result,
            scraped_at=datetime.now(UTC),
        )
    watch.product_id = product.id
    watch.price_alert_active = False
    try:
        db.commit()
    except IntegrityError:  # a concurrent request added a watch on the target first
        db.rollback()
        raise AddProductError(
            "already_watching", "You're already watching this variant.", 409
        ) from None
    db.refresh(product)
    db.refresh(watch)
    return product, watch
