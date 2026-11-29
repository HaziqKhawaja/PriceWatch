import logging
import random
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import exists, or_, select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.models import PriceSnapshot, Product, Retailer, ScrapeRun, Watch
from app.scrapers.base import ParseError, UnsupportedURLError
from app.scrapers.registry import get_scraper_by_key
from app.services import alerts, email_alerts, webhooks
from app.services.rate_limit import rate_limiter
from app.services.scraping import FetchError, scrape

logger = logging.getLogger(__name__)

STALE_AFTER = timedelta(minutes=60)
ERROR_SUMMARY_LIMIT = 4000
TRUNCATED_SUFFIX = "...(truncated)"
START_RUN_LOCK_KEY = 0x5052_4943  # pg advisory lock serializing run starts
MAX_BACKOFF = timedelta(days=7)
ERROR_MESSAGE_LIMIT = 1000

_random = random.Random()


class RunInProgressError(Exception):
    """A scrape run is already active (finished_at IS NULL and started < 60 min ago)."""


def start_scrape_run(db: Session) -> ScrapeRun:
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": START_RUN_LOCK_KEY})
    now = datetime.now(UTC)
    active = db.scalar(
        select(ScrapeRun.id)
        .where(ScrapeRun.finished_at.is_(None), ScrapeRun.started_at > now - STALE_AFTER)
        .limit(1)
    )
    if active is not None:
        db.rollback()
        raise RunInProgressError()
    run = ScrapeRun(started_at=now, products_attempted=0, succeeded=0, failed=0, error_summary=None)
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def _summary(errors: list[str]) -> str | None:
    if not errors:
        return None
    text = "\n".join(errors)
    if len(text) > ERROR_SUMMARY_LIMIT:
        text = text[: ERROR_SUMMARY_LIMIT - len(TRUNCATED_SUFFIX)] + TRUNCATED_SUFFIX
    return text


def next_scrape_time(now: datetime, base: timedelta) -> datetime:
    """now + base, spread uniformly by +/- SCRAPE_JITTER_PERCENT."""
    percent = get_settings().SCRAPE_JITTER_PERCENT
    factor = 1 + _random.uniform(-percent, percent) / 100
    return now + base * factor


def _interval() -> timedelta:
    return timedelta(minutes=get_settings().SCRAPE_INTERVAL_MINUTES)


def _scrape_product(db: Session, product_id: int) -> None:
    product = db.get(Product, product_id)
    retailer = db.get(Retailer, product.retailer_id)
    scraper = get_scraper_by_key(retailer.scraper_key)
    if scraper is None:
        raise LookupError(f"No scraper for key {retailer.scraper_key!r}")
    result = scrape(
        product.url,
        scraper,
        domain=retailer.domain,
        rate_limit_seconds=retailer.rate_limit_seconds,
    )

    # None = unspecified dollars: keep the stored currency. An explicit change is rejected,
    # except on a never-scraped product (added unpriced), which adopts the first scrape's.
    if product.last_scraped_at is None and result.currency is not None:
        product.currency = result.currency
    elif result.currency is not None and result.currency != product.currency:
        raise ParseError(
            f"Currency changed from {product.currency} to {result.currency}",
            code="currency_changed",
        )

    previous = db.scalar(
        select(PriceSnapshot)
        .where(PriceSnapshot.product_id == product.id)
        .order_by(PriceSnapshot.scraped_at.desc(), PriceSnapshot.id.desc())
        .limit(1)
    )
    now = datetime.now(UTC)
    snapshot = PriceSnapshot(
        product_id=product.id, price=result.price, in_stock=result.in_stock, scraped_at=now
    )
    db.add(snapshot)
    product.current_price = result.price
    product.in_stock = result.in_stock
    if result.image_url:  # a page without an image keeps the last known one
        product.image_url = result.image_url
    product.last_scraped_at = now
    product.scrape_status = "ok"
    product.scrape_error_code = None
    product.scrape_error = None
    product.consecutive_failures = 0
    product.next_scrape_at = next_scrape_time(now, _interval())
    if retailer.blocked_until is not None:
        retailer.blocked_until = None
        retailer.block_reason = None
    if result.title and result.title != product.title:
        product.title = result.title
    db.flush()
    notification_ids = alerts.evaluate_watches(db, product, previous, snapshot)
    db.commit()
    try:
        webhooks.deliver_notifications(db, notification_ids)
    except Exception:
        db.rollback()
        logger.exception("Webhook delivery failed for product %s", product_id)
    try:
        email_alerts.deliver_email_notifications(db, notification_ids)
    except Exception:
        db.rollback()
        logger.exception("Email delivery failed for product %s", product_id)


def _record_failure(db: Session, product_id: int, exc: Exception) -> None:
    """Persist the product's scrape status after a failed attempt (call after rollback)."""
    product = db.get(Product, product_id)
    if product is None:
        return
    now = datetime.now(UTC)
    message = f"{type(exc).__name__}: {exc}"[:ERROR_MESSAGE_LIMIT]
    code = exc.code if isinstance(exc, FetchError) else None
    if isinstance(exc, FetchError) and code == "blocked":
        retailer = db.get(Retailer, product.retailer_id)
        retailer.blocked_until = now + timedelta(days=get_settings().BLOCK_COOLDOWN_DAYS)
        retailer.block_reason = exc.block_reason or str(exc)
        product.scrape_status = "blocked"
        product.next_scrape_at = retailer.blocked_until
    elif isinstance(exc, FetchError) and code == "disallowed_by_robots":
        product.scrape_status = "disallowed"
        product.next_scrape_at = next_scrape_time(now, _interval())
    elif isinstance(exc, FetchError) and code == "rate_limited":
        wait = timedelta(seconds=exc.retry_after) if exc.retry_after else _interval()
        product.next_scrape_at = now + wait
    else:
        product.consecutive_failures += 1
        if isinstance(exc, ParseError):
            product.scrape_status, code = "parse_failed", exc.code
        elif isinstance(exc, UnsupportedURLError):
            product.scrape_status, code = "fetch_failed", exc.code
        else:
            product.scrape_status = "fetch_failed"
            code = code or "fetch_failed"
        backoff = min(_interval() * 2**product.consecutive_failures, MAX_BACKOFF)
        product.next_scrape_at = next_scrape_time(now, backoff)
    product.scrape_error_code = code
    product.scrape_error = message
    db.commit()


def _due_filter(now: datetime):
    return or_(Product.next_scrape_at.is_(None), Product.next_scrape_at <= now)


def _watched():
    """Only products somebody watches (active or paused) are checked, by the scheduler and
    manual runs alike (SPEC 20.10). No wake-up logic is needed when a watch is added later:
    an unwatched product keeps its past `next_scrape_at`, so it is due on the next tick."""
    return exists().where(Watch.product_id == Product.id)


def has_due_products(db: Session) -> bool:
    """True if some product is due and its retailer is active and not in cooldown."""
    now = datetime.now(UTC)
    return (
        db.scalar(
            select(Product.id)
            .join(Retailer, Product.retailer_id == Retailer.id)
            .where(
                _due_filter(now),
                _watched(),
                Retailer.active.is_(True),
                or_(Retailer.blocked_until.is_(None), Retailer.blocked_until <= now),
            )
            .limit(1)
        )
        is not None
    )


def execute_scrape_run(
    run_id: int,
    session_factory: Callable[[], Session] = SessionLocal,
    *,
    due_only: bool = True,
) -> None:
    """Scrape due watched products (scheduler), or every watched product (`due_only=False`,
    manual admin runs). Cooldowns, robots.txt and rate limits apply either way."""
    db = session_factory()
    attempted = succeeded = failed = skipped = 0
    errors: list[str] = []
    try:
        try:
            rate_limiter.reset_penalties()
            now = datetime.now(UTC)
            query = select(Product.id, Product.url, Product.retailer_id).order_by(
                Product.next_scrape_at.asc().nulls_first(), Product.id
            )
            query = query.where(_watched())
            if due_only:
                query = query.where(_due_filter(now))
            rows = db.execute(query).all()
            for product_id, url, retailer_id in rows:
                retailer = db.get(Retailer, retailer_id)
                if not retailer.active or (
                    retailer.blocked_until is not None
                    and retailer.blocked_until > datetime.now(UTC)
                ):
                    skipped += 1
                    continue
                attempted += 1
                try:
                    _scrape_product(db, product_id)
                    succeeded += 1
                except Exception as exc:
                    db.rollback()
                    if isinstance(exc, FetchError) and exc.code == "disallowed_by_robots":
                        attempted -= 1
                        skipped += 1
                    else:
                        failed += 1
                        errors.append(f"{product_id} {url}: {type(exc).__name__}: {exc}")
                    logger.warning("Scrape failed for product %s: %s", product_id, exc)
                    try:
                        _record_failure(db, product_id, exc)
                    except Exception:
                        db.rollback()
                        logger.exception("Could not record failure for product %s", product_id)
        except Exception as exc:
            db.rollback()
            logger.exception("Scrape run %s aborted", run_id)
            errors.append(f"run aborted: {type(exc).__name__}: {exc}")
        finally:
            run = db.get(ScrapeRun, run_id)
            if run is not None:
                run.products_attempted = attempted
                run.succeeded = succeeded
                run.failed = failed
                run.skipped = skipped
                run.error_summary = _summary(errors)
                run.finished_at = datetime.now(UTC)
                db.commit()
        logger.info(
            "Scrape run %s finished: attempted=%d succeeded=%d failed=%d skipped=%d",
            run_id,
            attempted,
            succeeded,
            failed,
            skipped,
        )
    finally:
        db.close()


def run_scrape_cycle(session_factory: Callable[[], Session] = SessionLocal) -> int | None:
    db = session_factory()
    try:
        if not has_due_products(db):
            logger.debug("Scrape cycle skipped: nothing due")
            return None
        run = start_scrape_run(db)
        run_id = run.id
    except RunInProgressError:
        logger.info("Scrape cycle skipped: a run is already in progress")
        return None
    finally:
        db.close()
    execute_scrape_run(run_id, session_factory)
    return run_id
