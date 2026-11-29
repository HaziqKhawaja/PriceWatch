"""Website product discovery (SPEC 19.4) and seeded bulk add (SPEC 19.5)."""

import logging
import math
import re
import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Product, Retailer, User, Watch
from app.schemas.discovery import DiscoveredItem, DiscoveredVariant, DiscoveryRead
from app.scrapers.base import (
    SUPPORTED_CURRENCIES,
    ParseError,
    ScrapeResult,
    UnsupportedURLError,
    host_matches,
    normalize_image_url,
    resolve_currency,
)
from app.scrapers.listings import (
    Candidate,
    ListingParseError,
    ListingVariant,
    filter_product_urls,
    parse_shopify_products,
    parse_sitemap,
    parse_structured_candidates,
)
from app.scrapers.registry import detect, get_scraper_by_key, get_scraper_for_url
from app.scrapers.shopify import looks_like_shopify, page_currency, product_handle
from app.services.auth_limits import SlidingWindowLimiter
from app.services.fetcher import FetchError, FetchResponse, fetch
from app.services.products import (
    NEW_RETAILER_RATE_LIMIT_SECONDS,
    AddProductError,
    _check_retailer_usable,
    _check_url,
    add_product_for_user,
    create_product,
    domain_of,
    find_retailer,
    map_scrape_error,
    mark_blocked,
    normalize_url,
    strip_tracking_params,
)
from app.services.robots import robots_cache
from app.services.scraping import scrape

logger = logging.getLogger(__name__)

MAX_LIVE_ADDS = 5  # items without a listing price that bulk add may scrape live
MAX_SITEMAP_CANDIDATES = 500
MAX_SITEMAP_CHILDREN = 3
CACHE_MAX_ENTRIES = 500
EXPIRED_MESSAGE = "These results have expired. Browse the page again."

Strategy = str  # "shopify" | "structured_data" | "sitemap"


class DiscoveryError(AddProductError):
    """A coded discovery failure; `retry_after` (seconds) is set for rate limiting."""

    def __init__(self, code: str, message: str, status: int, retry_after: float | None = None):
        super().__init__(code, message, status)
        self.retry_after = retry_after


# --- deadline ----------------------------------------------------------------------------


class Deadline:
    """A time budget on an injectable clock."""

    def __init__(self, seconds: float, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._end = clock() + seconds

    def remaining(self) -> float:
        return self._end - self._clock()

    def allows(self, spacing: float) -> bool:
        """Is there time for one more fetch to this domain? A fetch waits up to `spacing`
        for its rate-limit slot and then needs about a second, so don't start one otherwise."""
        return self.remaining() >= spacing + 1


# --- stored results ----------------------------------------------------------------------


@dataclass(frozen=True)
class StoredItem:
    """One discovered product, with the internal fields the API never exposes."""

    key: str
    url: str
    title: str
    image_url: str | None  # the retailer's own URL (signed on the way out)
    price: Decimal | None
    price_max: Decimal | None
    currency: str
    in_stock: bool | None
    variants: tuple[ListingVariant, ...] | None
    scraper_key: str


@dataclass(frozen=True)
class DiscoveryRecord:
    id: str
    user_id: int
    source_url: str
    domain: str
    strategy: Strategy | None
    total_found: int
    created_at: datetime
    expires_at: datetime
    items: tuple[StoredItem, ...]

    @property
    def truncated(self) -> bool:
        return self.total_found > len(self.items)


def _now() -> datetime:
    return datetime.now(UTC)


class DiscoveryCache:
    """Thread-safe in-memory TTL + LRU cache keyed by discovery id, with a second index on
    (user id, normalized source URL). Per process, like the other limiters (SPEC 19.3)."""

    def __init__(
        self, max_entries: int = CACHE_MAX_ENTRIES, clock: Callable[[], datetime] = _now
    ) -> None:
        self._max = max_entries
        self._clock = clock
        self._lock = threading.Lock()
        self._entries: OrderedDict[str, DiscoveryRecord] = OrderedDict()
        self._by_url: dict[tuple[int, str], str] = {}

    def _drop(self, discovery_id: str) -> None:
        record = self._entries.pop(discovery_id, None)
        if record is not None and self._by_url.get((record.user_id, record.source_url)) == (
            discovery_id
        ):
            del self._by_url[(record.user_id, record.source_url)]

    def _live(self, discovery_id: str) -> DiscoveryRecord | None:
        record = self._entries.get(discovery_id)
        if record is None:
            return None
        if record.expires_at <= self._clock():
            self._drop(discovery_id)
            return None
        self._entries.move_to_end(discovery_id)
        return record

    def put(self, record: DiscoveryRecord) -> None:
        with self._lock:
            now = self._clock()
            for stale in [i for i, r in self._entries.items() if r.expires_at <= now]:
                self._drop(stale)
            self._entries[record.id] = record
            self._by_url[(record.user_id, record.source_url)] = record.id
            while len(self._entries) > self._max:
                self._drop(next(iter(self._entries)))

    def get(self, discovery_id: str, user_id: int) -> DiscoveryRecord | None:
        """The live record, or None when unknown, expired or another user's."""
        with self._lock:
            record = self._live(discovery_id)
        return record if record is not None and record.user_id == user_id else None

    def find(self, user_id: int, source_url: str) -> DiscoveryRecord | None:
        with self._lock:
            discovery_id = self._by_url.get((user_id, source_url))
            return self._live(discovery_id) if discovery_id is not None else None

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._by_url.clear()


discovery_cache = DiscoveryCache()
# Keyed by str(user.id); the limit is refreshed from settings on every use.
discovery_hits = SlidingWindowLimiter(10, 60 * 60)


# --- pipeline ----------------------------------------------------------------------------


class _OutOfTime(Exception):
    """The budget is spent (or the store blocked us): stop fetching and return what we have."""


Entry = tuple[Candidate, str]  # a candidate with a resolved currency, and its scraper key


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def _normalize(url: str) -> str:
    return strip_tracking_params(normalize_url(url))


class _Run:
    def __init__(
        self,
        db: Session,
        *,
        source_url: str,
        domain: str,
        retailer: Retailer | None,
        deadline: Deadline,
    ) -> None:
        self.db = db
        self.source_url = source_url
        self.page_url = source_url
        self.retailer = retailer
        self.fetch_domain = retailer.domain if retailer else domain
        self.spacing = retailer.rate_limit_seconds if retailer else NEW_RETAILER_RATE_LIMIT_SECONDS
        self.deadline = deadline
        self.settings = get_settings()
        self.aborted = False  # out of time, or the store blocked us
        self.shopify_page = False
        self.currency_dropped = 0

    # -- fetching --

    def _tick(self) -> None:
        if self.aborted or not self.deadline.allows(self.spacing):
            self.aborted = True
            raise _OutOfTime

    def _note(self, exc: FetchError) -> None:
        """A blocked response sets the retailer's cooldown (as add-by-URL does) and ends the run."""
        if exc.code == "blocked":
            if self.retailer is not None:
                mark_blocked(self.db, self.retailer, exc)
            self.aborted = True

    def _get(self, url: str, expect: Literal["html", "json", "xml"] = "html") -> FetchResponse:
        self._tick()
        try:
            return fetch(
                url,
                domain=self.fetch_domain,
                rate_limit_seconds=self.spacing,
                expect=expect,
            )
        except FetchError as exc:
            self._note(exc)
            raise

    # -- layers --

    def _shopify(self, page: FetchResponse) -> list[Candidate]:
        origin = _origin(self.page_url)
        limit = self.settings.DISCOVERY_MAX_ITEMS
        match = re.match(r"^/collections/([^/]+)", urlsplit(self.page_url).path)
        base = f"{origin}/collections/{match.group(1)}" if match else origin
        try:
            response = self._get(f"{base}/products.json?limit={limit}", "json")
        except FetchError:
            return []
        currency = page_currency(page.text)
        return [
            replace(c, currency=currency) for c in parse_shopify_products(response.text, origin)
        ]

    def _structured(self, page: FetchResponse) -> list[Candidate]:
        return parse_structured_candidates(page.text, self.page_url)

    def _read_sitemap(self, url: str) -> tuple[str, list[str]]:
        try:
            return parse_sitemap(self._get(url, "xml").text)
        except (FetchError, ListingParseError):
            return "urlset", []

    def _sitemap(self) -> list[Candidate]:
        origin = _origin(self.page_url)
        declared = robots_cache.sitemaps(
            self.page_url, domain=self.fetch_domain, rate_limit_seconds=self.spacing
        )
        roots = [u for u in declared if not u.lower().endswith(".gz")][:MAX_SITEMAP_CHILDREN]
        urls: list[str] = []
        for root in roots or [f"{origin}/sitemap.xml"]:
            kind, found = self._read_sitemap(root)
            if kind == "index":
                children = [u for u in found if not u.lower().endswith(".gz")]
                preferred = [u for u in children if "product" in u.lower()]
                for child in (preferred or children)[:MAX_SITEMAP_CHILDREN]:
                    urls.extend(self._read_sitemap(child)[1])
            else:
                urls.extend(found)
        found = filter_product_urls(urls, self.page_url, MAX_SITEMAP_CANDIDATES)
        return [Candidate(url=u) for u in found]

    # -- candidates -> entries --

    def _key_for(self, strategy: str, url: str) -> str:
        if self.retailer is not None:
            return self.retailer.scraper_key
        if strategy == "shopify" or (self.shopify_page and product_handle(url)):
            return "shopify"
        return "generic"

    def _scrape(self, url: str) -> tuple[ScrapeResult, str] | None:
        """Enrich a URL-only candidate with the add-by-URL scraper chain; None to skip it."""
        self._tick()
        try:
            if self.retailer is not None:
                scraper = get_scraper_by_key(self.retailer.scraper_key)
                if scraper is None:
                    return None
                result = scrape(
                    url, scraper, domain=self.fetch_domain, rate_limit_seconds=self.spacing
                )
                return result, scraper.key
            detection = detect(url, domain=self.fetch_domain, rate_limit_seconds=self.spacing)
            return detection.result, detection.scraper.key
        except FetchError as exc:
            self._note(exc)
        except ParseError as exc:
            if exc.code == "unsupported_currency":
                self.currency_dropped += 1
        except UnsupportedURLError:
            pass
        return None

    def _collect(self, strategy: str, candidates: list[Candidate]) -> tuple[list[Entry], int]:
        """Dedupe, drop foreign currencies, then enrich URL-only candidates in order until the
        deadline or the cap. Returns (entries, candidates seen)."""
        seen: dict[str, Candidate] = {}
        for c in candidates:
            if not host_matches(c.url, self.fetch_domain):
                continue
            url = _normalize(c.url)
            previous = seen.get(url)
            if previous is None or (previous.url_only and not c.url_only):
                seen[url] = replace(c, url=url)
        pending: list[Candidate] = []
        for c in seen.values():
            if c.url_only:
                pending.append(c)
                continue
            currency = resolve_currency(c.currency, c.url)
            if currency not in SUPPORTED_CURRENCIES:
                self.currency_dropped += 1
                continue
            pending.append(replace(c, currency=currency))

        cap = self.settings.DISCOVERY_MAX_ITEMS
        entries: list[Entry] = []
        for c in pending:
            if len(entries) >= cap:
                break
            if not c.url_only:
                entries.append((c, self._key_for(strategy, c.url)))
                continue
            try:
                scraped = self._scrape(c.url)
            except _OutOfTime:
                break
            if scraped is None:
                continue
            result, key = scraped
            currency = resolve_currency(result.currency, c.url)
            if currency not in SUPPORTED_CURRENCIES:
                self.currency_dropped += 1
                continue
            entries.append(
                (
                    Candidate(
                        url=c.url,
                        title=result.title,
                        image_url=result.image_url,
                        price=result.price,
                        currency=currency,
                        in_stock=result.in_stock,
                    ),
                    key,
                )
            )
        return entries, len(pending)

    def run(self) -> tuple[Strategy | None, list[Entry], int]:
        # The input page is the one fetch whose failure the user sees (no budget check).
        try:
            page = fetch(
                self.source_url,
                domain=self.fetch_domain,
                rate_limit_seconds=self.spacing,
            )
        except FetchError as exc:
            self._note(exc)
            raise map_scrape_error(exc) from exc
        self.page_url = page.url
        self.shopify_page = looks_like_shopify(page)

        layers: list[tuple[str, Callable[[], list[Candidate]]]] = []
        if self.shopify_page:
            layers.append(("shopify", lambda: self._shopify(page)))
        layers.append(("structured_data", lambda: self._structured(page)))
        layers.append(("sitemap", self._sitemap))
        for name, layer in layers:
            try:
                entries, total = self._collect(name, layer())
            except _OutOfTime:
                break
            if entries:
                return name, entries, total
            if self.aborted:
                break
        if self.currency_dropped:
            raise AddProductError(
                "unsupported_currency", "Only prices in USD or CAD are supported.", 400
            )
        return None, [], 0


def _preflight(retailer: Retailer | None, url: str) -> None:
    """Fail fast on stores discovery can't use (SPEC 19.4 step 1)."""
    if retailer is not None:
        _check_retailer_usable(retailer)
        scraper = get_scraper_by_key(retailer.scraper_key)
        if scraper is None:
            raise AddProductError("unsupported_retailer", f"{retailer.name} is not supported.")
    else:
        scraper = get_scraper_for_url(url)
    if scraper is None:
        return
    if scraper.key == "amazon":
        try:  # Amazon's scraper only raises its explanation; it never fetches
            scraper.scrape(url, domain="amazon.com", rate_limit_seconds=0)
        except UnsupportedURLError as exc:
            raise map_scrape_error(exc) from None
    if scraper.key == "bestbuy":
        raise AddProductError(
            "unsupported_retailer",
            "Browsing isn't available for Best Buy; add product URLs directly.",
        )


def _rate_limited(retry_after: float) -> DiscoveryError:
    minutes = max(1, math.ceil(retry_after / 60))
    unit = "minute" if minutes == 1 else "minutes"
    return DiscoveryError(
        "rate_limited",
        f"You've browsed a lot of stores recently. Try again in {minutes} {unit}.",
        429,
        retry_after=retry_after,
    )


def discover(
    db: Session, user: User, raw_url: str, *, clock: Callable[[], float] = time.monotonic
) -> DiscoveryRecord:
    """Run (or fetch from cache) a discovery for `raw_url`. Raises AddProductError."""
    settings = get_settings()
    url = raw_url.strip()
    _check_url(url)
    normalized = _normalize(url)
    cached = discovery_cache.find(user.id, normalized)
    if cached is not None:
        return cached

    discovery_hits.limit = settings.DISCOVERY_RATE_LIMIT_PER_HOUR
    wait = discovery_hits.retry_after(str(user.id))
    if wait is not None:
        raise _rate_limited(wait)

    domain = domain_of(normalized)
    retailer = find_retailer(db, domain)
    _preflight(retailer, normalized)
    discovery_hits.hit(str(user.id))  # every attempted discovery counts, even a failed one

    run = _Run(
        db,
        source_url=normalized,
        domain=domain,
        retailer=retailer,
        deadline=Deadline(settings.DISCOVERY_BUDGET_SECONDS, clock),
    )
    strategy, entries, total_found = run.run()

    items: list[StoredItem] = []
    for index, (c, scraper_key) in enumerate(entries):
        assert c.title is not None and c.currency is not None
        items.append(
            StoredItem(
                key=f"i{index}",
                url=c.url,
                title=c.title,
                image_url=normalize_image_url(c.image_url, run.page_url),
                price=c.price,
                price_max=c.price_max,
                currency=c.currency,
                in_stock=c.in_stock,
                variants=c.variants,
                scraper_key=scraper_key,
            )
        )
    now = _now()
    record = DiscoveryRecord(
        id=secrets.token_urlsafe(16),
        user_id=user.id,
        source_url=normalized,
        domain=domain,
        strategy=strategy if items else None,
        total_found=total_found,
        created_at=now,
        expires_at=now + timedelta(minutes=settings.DISCOVERY_CACHE_MINUTES),
        items=tuple(items),
    )
    discovery_cache.put(record)
    return record


# --- response ----------------------------------------------------------------------------


def _variant_url(url: str, variant_id: str) -> str:
    return f"{url}{'&' if '?' in url else '?'}variant={variant_id}"


def watched_products(db: Session, user: User, record: DiscoveryRecord) -> dict[str, int]:
    """item key -> product id for the items this user already watches (recomputed per call)."""
    rows = db.execute(
        select(Product.id, Product.url)
        .join(Watch, Watch.product_id == Product.id)
        .where(Watch.user_id == user.id, Product.url.contains(record.domain, autoescape=True))
    ).all()
    by_url = {url: product_id for product_id, url in rows}
    found: dict[str, int] = {}
    for item in record.items:
        product_id = by_url.get(item.url)
        if product_id is None and item.variants:
            prefix = _variant_url(item.url, "")
            product_id = next((pid for url, pid in by_url.items() if url.startswith(prefix)), None)
        if product_id is not None:
            found[item.key] = product_id
    return found


def build_read(db: Session, user: User, record: DiscoveryRecord) -> DiscoveryRead:
    watching = watched_products(db, user, record)
    items = [
        DiscoveredItem(
            key=i.key,
            url=i.url,
            title=i.title,
            image_url=i.image_url,
            price=i.price,
            price_max=i.price_max,
            currency=i.currency,  # type: ignore[arg-type]
            in_stock=i.in_stock,
            variants=(
                [
                    DiscoveredVariant(id=v.id, title=v.title, price=v.price, in_stock=v.in_stock)
                    for v in i.variants
                ]
                if i.variants
                else None
            ),
            watching=i.key in watching,
            product_id=watching.get(i.key),
        )
        for i in record.items
    ]
    return DiscoveryRead(
        discovery_id=record.id,
        source_url=record.source_url,
        domain=record.domain,
        strategy=record.strategy,  # type: ignore[arg-type]
        total_found=record.total_found,
        truncated=record.truncated,
        expires_at=record.expires_at,
        items=items,
    )


# --- bulk add ----------------------------------------------------------------------------


@dataclass
class AddOutcome:
    added: list[tuple[Product, Watch]]
    already_watching: list[tuple[Product, Watch]]
    failed: list[tuple[str, str, str]]  # (key, code, message)
    product_ids: dict[str, int] = field(default_factory=dict)  # item key -> product id


def _invalid(message: str) -> DiscoveryError:
    return DiscoveryError("invalid_selection", message, 422)


def _validate(
    record: DiscoveryRecord, selections: list[tuple[str, str | None]]
) -> list[tuple[StoredItem, ListingVariant | None]]:
    by_key = {i.key: i for i in record.items}
    chosen: list[tuple[StoredItem, ListingVariant | None]] = []
    seen: set[str] = set()
    for key, variant_id in selections:
        item = by_key.get(key)
        if item is None:
            raise _invalid(f"Unknown item {key!r}.")
        if key in seen:
            raise _invalid(f"Item {key!r} is selected twice.")
        seen.add(key)
        variant: ListingVariant | None = None
        if item.variants:
            if variant_id is None:
                raise _invalid(f"Pick a variant for {item.title!r}.")
            variant = next((v for v in item.variants if v.id == variant_id), None)
            if variant is None:
                raise _invalid(f"Variant {variant_id!r} is not one of this product's variants.")
        elif variant_id is not None:
            raise _invalid(f"{item.title!r} has no variants.")
        chosen.append((item, variant))
    return chosen


def _existing(db: Session, user: User, url: str) -> tuple[Product | None, Watch | None]:
    product = db.scalar(select(Product).where(Product.url == url))
    if product is None:
        return None, None
    watch = db.scalar(select(Watch).where(Watch.user_id == user.id, Watch.product_id == product.id))
    return product, watch


def _add_seeded(
    db: Session,
    user: User,
    record: DiscoveryRecord,
    item: StoredItem,
    variant: ListingVariant | None,
) -> tuple[Product, Watch, bool]:
    """Create the watch (and the product and retailer if new) from discovery data, without
    scraping. Returns (product, watch, watch_is_new)."""
    url = _variant_url(item.url, variant.id) if variant else item.url
    product, watch = _existing(db, user, url)
    if product is None:
        domain = domain_of(url)
        retailer = find_retailer(db, domain)
        if retailer is not None:
            _check_retailer_usable(retailer)
        else:
            retailer = Retailer(
                name=domain,
                domain=domain,
                scraper_key=item.scraper_key,
                active=True,
                rate_limit_seconds=NEW_RETAILER_RATE_LIMIT_SECONDS,
            )
        price = variant.price if variant is not None else item.price
        assert price is not None
        result = ScrapeResult(
            price=price,
            in_stock=variant.in_stock if variant is not None else item.in_stock,
            title=item.title,
            external_id=variant.id if variant is not None else None,
            currency=item.currency,
            image_url=item.image_url,
        )
        product, _ = create_product(
            db,
            normalized=url,
            domain=domain,
            retailer=retailer,
            result=result,
            scraped_at=record.created_at,
        )
        watch = None
    if watch is not None:
        return product, watch, False
    watch = Watch(user_id=user.id, product_id=product.id)
    db.add(watch)
    db.flush()
    return product, watch, True


def _add_live(db: Session, user: User, item: StoredItem) -> tuple[Product, Watch, bool]:
    product, watch = _existing(db, user, item.url)
    if product is not None and watch is not None:
        return product, watch, False
    product, watch, _ = add_product_for_user(db, user, item.url)
    return product, watch, True


def add_discovered(
    db: Session, user: User, discovery_id: str, selections: list[tuple[str, str | None]]
) -> AddOutcome:
    """Bulk add from a cached discovery. One savepoint per seeded item, so a failure never
    rolls back the others; committed once at the end."""
    record = discovery_cache.get(discovery_id, user.id)
    if record is None:
        raise DiscoveryError("discovery_expired", EXPIRED_MESSAGE, 404)
    chosen = _validate(record, selections)

    outcome = AddOutcome([], [], [])
    live = 0
    for item, variant in chosen:
        try:
            if item.price is None:
                if live >= MAX_LIVE_ADDS:
                    raise AddProductError(
                        "price_unknown", "Add this one from its product URL.", 400
                    )
                live += 1
                product, watch, new_watch = _add_live(db, user, item)
            else:
                with db.begin_nested():
                    product, watch, new_watch = _add_seeded(db, user, record, item, variant)
        except AddProductError as exc:
            outcome.failed.append((item.key, exc.code, exc.message))
            continue
        except SQLAlchemyError:
            logger.exception("Bulk add failed for %s", item.url)
            outcome.failed.append(
                (item.key, "add_failed", "Couldn't add this product. Try again later.")
            )
            continue
        (outcome.added if new_watch else outcome.already_watching).append((product, watch))
        outcome.product_ids[item.key] = product.id
    db.commit()
    for product, watch in outcome.added + outcome.already_watching:
        db.refresh(product)
        db.refresh(watch)
    return outcome
