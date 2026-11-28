"""Manual tools. `python -m app.cli check_url <url>` shows how PriceWatch would handle a URL.

It makes one page request (plus robots.txt, and the product .js for Shopify), writes nothing
to the database and is meant for manual live checks, never CI.
"""

import argparse
import sys
from collections.abc import Sequence

from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.db import SessionLocal
from app.scrapers.base import BaseScraper, ScrapeResult, resolve_currency
from app.scrapers.registry import detect, get_scraper_by_key, get_scraper_for_url
from app.services import url_safety
from app.services.products import (
    NEW_RETAILER_RATE_LIMIT_SECONDS,
    domain_of,
    find_retailer,
    map_scrape_error,
    normalize_url,
    strip_tracking_params,
)
from app.services.robots import robots_cache
from app.services.scraping import scrape


def _fail(code: str, message: str) -> int:
    print(f"error: {code}: {message}")
    return 1


def _known_retailer(domain: str):
    """The stored retailer for this domain (read-only), or None if absent or no DB."""
    try:
        with SessionLocal() as db:
            retailer = find_retailer(db, domain)
            if retailer is not None:
                db.expunge(retailer)
            return retailer
    except SQLAlchemyError:
        return None


def _print_result(result: ScrapeResult, url: str) -> None:
    stock = "unknown" if result.in_stock is None else ("yes" if result.in_stock else "no")
    print(f"price: {result.price} {resolve_currency(result.currency, url)}")
    print(f"in_stock: {stock}")
    print(f"title: {result.title}")
    print(f"external_id: {result.external_id or '-'}")


def check_url(url: str) -> int:
    try:
        url_safety.check_outbound_url(
            url, allowed_hosts=get_settings().scraper_allowed_hosts, label="URL"
        )
    except url_safety.InvalidURLError as exc:
        return _fail("invalid_url", str(exc))
    except url_safety.UnsafeURLError as exc:
        return _fail("unsafe_url", str(exc))

    url = strip_tracking_params(normalize_url(url))
    domain = domain_of(url)
    retailer = _known_retailer(domain)
    scraper: BaseScraper | None = None
    rate_limit: float = NEW_RETAILER_RATE_LIMIT_SECONDS
    if retailer is not None:
        domain, rate_limit = retailer.domain, retailer.rate_limit_seconds
        scraper = get_scraper_by_key(retailer.scraper_key)
        if scraper is None:
            return _fail("unsupported_retailer", f"No scraper for key {retailer.scraper_key!r}")
    else:
        scraper = get_scraper_for_url(url)

    try:
        decision = robots_cache.check(url, domain=domain, rate_limit_seconds=rate_limit)
        delay = "none" if decision.crawl_delay is None else f"{decision.crawl_delay:g}s"
        print(f"robots: {'allowed' if decision.allowed else 'disallowed'} (crawl delay: {delay})")
        if not decision.allowed:
            return _fail("disallowed_by_robots", "robots.txt disallows PriceWatch for this URL")
        if scraper is not None:
            result = scrape(url, scraper, domain=domain, rate_limit_seconds=rate_limit)
            key = scraper.key
        else:
            detection = detect(url, domain=domain, rate_limit_seconds=rate_limit)
            result, key = detection.result, detection.scraper.key
    except Exception as exc:
        err = map_scrape_error(exc)  # re-raises anything that isn't a scrape rejection
        return _fail(err.code, err.message)
    print(f"strategy: {key}")
    _print_result(result, url)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check_url", help="fetch and parse one product URL; writes nothing")
    check.add_argument("url")
    args = parser.parse_args(argv)
    if args.command == "check_url":
        return check_url(args.url)
    return 2  # pragma: no cover


if __name__ == "__main__":
    sys.exit(main())
