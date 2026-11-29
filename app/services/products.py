from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import unquote, urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import PriceSnapshot, Product, Retailer, User, Watch
from app.schemas.variants import ProductVariant, VariantChoices, VariantOption
from app.scrapers.base import ParseError, ScrapeResult, UnsupportedURLError, resolve_currency
from app.scrapers.registry import detect, get_scraper_by_key
from app.scrapers.shopify import ShopifyVariants, product_handle, variant_url
from app.services import url_safety
from app.services.scrape_runs import next_scrape_time
from app.services.scraping import FetchError, scrape

NEW_RETAILER_RATE_LIMIT_SECONDS = 5
TRACKING_PARAMS = frozenset({"fbclid", "gclid", "ref", "ref_", "tag"})


class AddProductError(Exception):
    """Adding a product failed for a reason the user can act on (spec 16.7)."""

    def __init__(
        self,
        code: str,
        message: str,
        status: int = 400,
        retry_after: float | None = None,
        variants: VariantChoices | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.retry_after = retry_after  # seconds; set on 429 errors (Retry-After)
        self.variants = variants  # set on variant_required for Shopify stores (SPEC 20.9)

    def detail(self) -> dict:
        """The HTTP error detail: {code, message}, plus `variants` only when set."""
        detail: dict = {"code": self.code, "message": self.message}
        if self.variants is not None:
            detail["variants"] = self.variants.model_dump(mode="json")
        return detail


def variant_models(data: ShopifyVariants, origin: str, handle: str) -> list[ProductVariant]:
    return [
        ProductVariant(
            id=v.id,
            title=v.title,
            options=list(v.options),
            price=v.price,
            in_stock=v.available,
            image_url=v.image_url,
            url=variant_url(origin, handle, v.id),
        )
        for v in data.variants
    ]


def _variant_required(normalized: str, exc: ParseError) -> AddProductError | None:
    """The picker error for a Shopify variant_required with attached variants (SPEC 20.9);
    also primes the variants cache so a later Change variant needs no fetch."""
    data = exc.variants
    handle = product_handle(normalized)
    if exc.code != "variant_required" or not isinstance(data, ShopifyVariants) or not handle:
        return None
    from app.services.variants import variants_cache  # circular at module level

    parts = urlsplit(normalized)
    origin = f"{parts.scheme}://{parts.netloc}"
    variants_cache.put(f"{origin}/products/{handle}", data)
    choices = VariantChoices(
        title=data.title,
        currency=resolve_currency(None, normalized),
        options=[VariantOption(name=n, values=list(v)) for n, v in data.options],
        variants=variant_models(data, origin, handle),
    )
    return AddProductError(
        "variant_required",
        "This product has several variants. Pick one to add it.",
        400,
        variants=choices,
    )


_FETCH_ERRORS: dict[str, tuple[str, int, str]] = {
    "invalid_url": ("invalid_url", 400, "That doesn't look like a valid http(s) product URL."),
    "unsafe_url": ("unsafe_url", 400, "That URL points to a private or internal address."),
    "offsite_redirect": (
        "offsite_redirect",
        400,
        "That URL redirects to a different site, which PriceWatch won't follow.",
    ),
    "disallowed_by_robots": (
        "disallowed_by_robots",
        400,
        "The store's robots.txt doesn't allow PriceWatch to fetch this page.",
    ),
    "blocked": (
        "blocked",
        502,
        "The store refused PriceWatch (blocked or CAPTCHA). It won't be retried for a while.",
    ),
    "not_found": ("fetch_failed", 502, "The page was not found."),
    "rate_limited": (
        "fetch_failed",
        502,
        "The store asked PriceWatch to slow down; try again later.",
    ),
    "fetch_failed": (
        "fetch_failed",
        502,
        "PriceWatch couldn't fetch that page. Try again later.",
    ),
}

_PARSE_MESSAGES = {
    "no_product_data": "This page has no product data PriceWatch can read.",
    "no_price": "Product data was found, but no usable price.",
    "ambiguous_price": "The page lists several products or a price range, so the price is unclear.",
    "variant_required": (
        "This product has several variants with different prices. "
        "Pick one on the store page and paste that URL."
    ),
    "unsupported_currency": "Only prices in USD or CAD are supported.",
    "currency_changed": (
        "The store now lists this product in a different currency than the one it was added in."
    ),
}


def map_scrape_error(exc: Exception) -> AddProductError:
    """Translate a scraping exception into the add-product error (spec 16.7)."""
    if isinstance(exc, FetchError):
        code, status, message = _FETCH_ERRORS.get(exc.code, _FETCH_ERRORS["fetch_failed"])
        return AddProductError(code, message, status)
    if isinstance(exc, UnsupportedURLError):
        return AddProductError("api_key_required", str(exc), 400)
    if isinstance(exc, ParseError):
        if exc.code in _PARSE_MESSAGES:
            return AddProductError(exc.code, _PARSE_MESSAGES[exc.code], 400)
        return AddProductError(
            "no_product_data", "PriceWatch couldn't read product details from this page.", 400
        )
    raise exc


def normalize_url(url: str) -> str:
    """Lowercase scheme and host; drop fragment and trailing slash; keep port/path/query."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if ":" in host:
        host = f"[{host}]"
    netloc = host
    if parts.port is not None:
        netloc = f"{host}:{parts.port}"
    if parts.username:
        userinfo = parts.username + (f":{parts.password}" if parts.password else "")
        netloc = f"{userinfo}@{netloc}"
    path = parts.path.rstrip("/")
    return urlunsplit((parts.scheme.lower(), netloc, path, parts.query, ""))


def _is_tracking(name: str) -> bool:
    name = unquote(name).lower()
    return name.startswith("utm_") or name in TRACKING_PARAMS


def strip_tracking_params(url: str) -> str:
    """Drop utm_*, fbclid, gclid, ref, ref_ and tag query params; keep everything else."""
    parts = urlsplit(url)
    if not parts.query:
        return url
    kept = [p for p in parts.query.split("&") if p and not _is_tracking(p.split("=", 1)[0])]
    return urlunsplit(parts._replace(query="&".join(kept)))


def domain_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().rstrip(".").removeprefix("www.")


def find_retailer(db: Session, host: str) -> Retailer | None:
    """The retailer whose domain equals host or is a parent domain of it (longest wins)."""
    matches = [
        r for r in db.scalars(select(Retailer)) if host == r.domain or host.endswith("." + r.domain)
    ]
    return max(matches, key=lambda r: len(r.domain), default=None)


def _check_url(url: str) -> None:
    try:
        url_safety.check_outbound_url(
            url, allowed_hosts=get_settings().scraper_allowed_hosts, label="URL"
        )
    except url_safety.InvalidURLError as exc:
        raise AddProductError("invalid_url", str(exc)) from None
    except url_safety.UnsafeURLError as exc:
        raise AddProductError("unsafe_url", str(exc)) from None


def _check_retailer_usable(retailer: Retailer) -> None:
    if not retailer.active:
        raise AddProductError("unsupported_retailer", f"{retailer.name} is disabled.")
    if retailer.blocked_until is not None and retailer.blocked_until > datetime.now(UTC):
        raise AddProductError(
            "blocked",
            f"{retailer.name} is refusing PriceWatch right now; "
            f"retry after {retailer.blocked_until:%Y-%m-%d}.",
            502,
        )


def mark_blocked(db: Session, retailer: Retailer, exc: FetchError) -> None:
    """Put the whole retailer in cooldown after a blocked response (spec 16.3.1)."""
    retailer.blocked_until = datetime.now(UTC) + timedelta(days=get_settings().BLOCK_COOLDOWN_DAYS)
    retailer.block_reason = exc.block_reason or str(exc)
    db.commit()


def _scrape_known(db: Session, retailer: Retailer, url: str) -> ScrapeResult:
    scraper = get_scraper_by_key(retailer.scraper_key)
    if scraper is None:
        raise AddProductError("unsupported_retailer", f"{retailer.name} is not supported.")
    try:
        return scrape(
            url,
            scraper,
            domain=retailer.domain,
            rate_limit_seconds=retailer.rate_limit_seconds,
        )
    except (FetchError, ParseError, UnsupportedURLError) as exc:
        if isinstance(exc, FetchError) and exc.code == "blocked":
            mark_blocked(db, retailer, exc)
        raise map_scrape_error(exc) from exc


@dataclass
class _Scraped:
    result: ScrapeResult
    retailer: Retailer


def _scrape_new(db: Session, url: str, domain: str) -> _Scraped:
    try:
        detection = detect(url, domain=domain, rate_limit_seconds=NEW_RETAILER_RATE_LIMIT_SECONDS)
    except (FetchError, ParseError, UnsupportedURLError) as exc:
        raise map_scrape_error(exc) from exc
    retailer = Retailer(
        name=domain,
        domain=domain,
        scraper_key=detection.scraper.key,
        active=True,
        rate_limit_seconds=NEW_RETAILER_RATE_LIMIT_SECONDS,
    )
    return _Scraped(detection.result, retailer)


def _insert_product(
    db: Session,
    *,
    normalized: str,
    domain: str,
    retailer: Retailer,
    build: Callable[[Retailer], Product],
) -> tuple[Product, bool]:
    """Insert `build(retailer)`. If a concurrent request inserted the same URL, or created this
    new domain's retailer first, the winner's rows are reused. Returns (product, created)."""
    try:
        with db.begin_nested():
            product = build(retailer)
            db.add(product)
    except IntegrityError:
        product = db.scalar(select(Product).where(Product.url == normalized))
        if product is not None:
            return product, False
        winner = find_retailer(db, domain) if retailer.id is None else None
        if winner is None:
            raise
        with db.begin_nested():
            product = build(winner)
            db.add(product)
    return product, True


def _retailer_ref(retailer: Retailer) -> dict:
    # A not-yet-persisted retailer (new domain) is saved with the product.
    return {"retailer": retailer} if retailer.id is None else {"retailer_id": retailer.id}


def create_product(
    db: Session,
    *,
    normalized: str,
    domain: str,
    retailer: Retailer,
    result: ScrapeResult,
    scraped_at: datetime,
) -> tuple[Product, bool]:
    """Insert a product with its first snapshot (taken at `scraped_at`). Returns
    (product, created)."""

    def new_product(retailer: Retailer) -> Product:
        product = Product(
            **_retailer_ref(retailer),
            url=normalized,
            title=result.title,
            currency=resolve_currency(result.currency, normalized),
            external_id=result.external_id,
            current_price=result.price,
            in_stock=result.in_stock,
            image_url=result.image_url,
            last_scraped_at=scraped_at,
            scrape_status="ok",
            next_scrape_at=next_scrape_time(
                scraped_at, timedelta(minutes=get_settings().SCRAPE_INTERVAL_MINUTES)
            ),
        )
        product.snapshots.append(
            PriceSnapshot(price=result.price, in_stock=result.in_stock, scraped_at=scraped_at)
        )
        return product

    return _insert_product(
        db, normalized=normalized, domain=domain, retailer=retailer, build=new_product
    )


def create_unpriced_product(
    db: Session,
    *,
    normalized: str,
    domain: str,
    retailer: Retailer,
    title: str,
    currency: str | None,
    image_url: str | None,
) -> tuple[Product, bool]:
    """Insert a never-scraped product (no price, no snapshot) that is due on the next
    scheduler tick (SPEC 19.5). Returns (product, created)."""

    def new_product(retailer: Retailer) -> Product:
        return Product(
            **_retailer_ref(retailer),
            url=normalized,
            title=title,
            currency=resolve_currency(currency, normalized),
            image_url=image_url,
            scrape_status="ok",
            next_scrape_at=datetime.now(UTC),
        )

    return _insert_product(
        db, normalized=normalized, domain=domain, retailer=retailer, build=new_product
    )


def add_product_for_user(db: Session, user: User, url: str) -> tuple[Product, Watch, bool]:
    url = url.strip()
    _check_url(url)
    normalized = strip_tracking_params(normalize_url(url))
    domain = domain_of(normalized)

    product = db.scalar(select(Product).where(Product.url == normalized))
    created = product is None
    if product is None:
        retailer = find_retailer(db, domain)
        try:
            if retailer is not None:
                _check_retailer_usable(retailer)
                result = _scrape_known(db, retailer, normalized)
            else:
                scraped = _scrape_new(db, normalized, domain)
                result, retailer = scraped.result, scraped.retailer
        except AddProductError as err:
            cause = err.__cause__
            picker = _variant_required(normalized, cause) if isinstance(cause, ParseError) else None
            if picker is not None:
                raise picker from None
            raise
        product, created = create_product(
            db,
            normalized=normalized,
            domain=domain,
            retailer=retailer,
            result=result,
            scraped_at=datetime.now(UTC),
        )

    watch = db.scalar(select(Watch).where(Watch.user_id == user.id, Watch.product_id == product.id))
    if watch is None:
        watch = Watch(user_id=user.id, product_id=product.id)
        db.add(watch)
    db.commit()
    db.refresh(product)
    db.refresh(watch)
    return product, watch, created
