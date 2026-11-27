"""Dev-only backfill of realistic daily price history for demo charts.

Usage: python -m app.seed_history [--days 90] [--product-id N ...] [--force]
"""

import argparse
import logging
import random
import statistics
import sys
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.models import PriceSnapshot, Product

logger = logging.getLogger(__name__)

MIN_FACTOR = 0.78
MAX_FACTOR = 1.22
BASE_MIN = 0.88
BASE_MAX = 1.15


def _generate_series(
    rng: random.Random, anchor: Decimal, current: Decimal, days: int
) -> list[tuple[Decimal, bool]]:
    """Return (price, in_stock) for days 1..days before the start, nearest day first.

    Walks backwards from ``anchor`` so the series joins smoothly onto real data.
    """
    anchor_f = float(anchor)
    current_f = float(current)
    base = 1.0
    dip_left = 0
    dip_depth = 0.0
    oos_left = 0
    prices: list[float] = []
    stocks: list[bool] = []
    for _ in range(days):
        base *= 1 + rng.uniform(-0.015, 0.015)
        if rng.random() < 0.03:  # occasional step change
            base *= 1 + rng.choice([-1, 1]) * rng.uniform(0.03, 0.08)
        base = min(BASE_MAX, max(BASE_MIN, base))
        if dip_left == 0 and rng.random() < 0.05:
            dip_left = rng.randint(2, 7)
            dip_depth = rng.uniform(0.05, 0.20)
        factor = base
        if dip_left > 0:
            factor *= 1 - dip_depth
            dip_left -= 1
        price = anchor_f * factor
        prices.append(min(current_f * MAX_FACTOR, max(current_f * MIN_FACTOR, price)))
        if oos_left > 0:
            in_stock = False
            oos_left -= 1
        else:
            in_stock = True
            if rng.random() < 0.02:
                oos_left = rng.randint(1, 4) - 1
                in_stock = False
        stocks.append(in_stock)
    # Keep the series inside the IQR fences used by analytics.filter_outliers so
    # sale dips and drifts are never discarded as outliers.
    q1, _, q3 = (
        statistics.quantiles(prices, n=4, method="inclusive")
        if len(prices) > 1
        else (prices[0],) * 3
    )
    margin = 1.2 * (q3 - q1)
    low, high = q1 - margin, q3 + margin
    return [
        (max(Decimal("0.01"), Decimal(str(round(min(high, max(low, p)), 2)))), stock)
        for p, stock in zip(prices, stocks, strict=True)
    ]


def seed_history(
    db: Session,
    days: int = 90,
    product_ids: Sequence[int] | None = None,
    now: datetime | None = None,
) -> dict[int, int]:
    """Backfill daily snapshots. Returns product id -> snapshots added."""
    today = (now or datetime.now(UTC)).astimezone(UTC).date()
    stmt = select(Product).order_by(Product.id)
    if product_ids:
        stmt = stmt.where(Product.id.in_(product_ids))
    added: dict[int, int] = {}
    for product in db.scalars(stmt).all():
        if product.current_price is None:
            continue
        earliest = db.execute(
            select(PriceSnapshot.scraped_at, PriceSnapshot.price)
            .where(PriceSnapshot.product_id == product.id)
            .order_by(PriceSnapshot.scraped_at)
            .limit(1)
        ).first()
        start = earliest.scraped_at.astimezone(UTC).date() if earliest else today
        if earliest and (today - start).days >= days:
            logger.info("Skipped %s (already has history)", product.title)
            added[product.id] = 0
            continue
        anchor = earliest.price if earliest else product.current_price
        rng = random.Random(product.id)
        series = _generate_series(rng, anchor, product.current_price, days)
        for offset, (price, in_stock) in enumerate(series, start=1):
            day = start - timedelta(days=offset)
            when = datetime(day.year, day.month, day.day, tzinfo=UTC) + timedelta(
                hours=rng.randint(0, 23), minutes=rng.randint(0, 59)
            )
            db.add(
                PriceSnapshot(
                    product_id=product.id, price=price, in_stock=in_stock, scraped_at=when
                )
            )
        db.commit()
        added[product.id] = len(series)
        logger.info("Seeded %d days for %s", len(series), product.title)
    return added


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backfill demo price history (dev only).")
    parser.add_argument("--days", type=int, default=90)
    parser.add_argument("--product-id", type=int, action="append", dest="product_ids")
    parser.add_argument("--force", action="store_true", help="run even with a non-dev config")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    if args.days < 1:
        parser.error("--days must be at least 1")
    # HTTPS deployments must set COOKIE_SECURE=true; local dev runs without it.
    if get_settings().COOKIE_SECURE and not args.force:
        print(
            "Refusing to seed demo history: COOKIE_SECURE is enabled, so this looks "
            "like a deployed environment. Pass --force to override.",
            file=sys.stderr,
        )
        return 1
    with SessionLocal() as db:
        result = seed_history(db, days=args.days, product_ids=args.product_ids)
        total = db.scalar(select(func.count()).select_from(PriceSnapshot))
    print(
        f"Seeded {sum(result.values())} snapshots across "
        f"{sum(1 for n in result.values() if n)} products ({total} snapshots total)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
