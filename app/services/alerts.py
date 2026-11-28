from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Notification, PriceSnapshot, Product, Watch


def _money(value: Decimal, currency: str = "USD") -> str:
    prefix = "CA$" if currency == "CAD" else "$"
    return f"{prefix}{value:,.2f}"


def _last_known_stock(db: Session, current: PriceSnapshot) -> bool | None:
    """Stock at the latest earlier snapshot that recorded it (null = unknown is skipped)."""
    return db.scalar(
        select(PriceSnapshot.in_stock)
        .where(
            PriceSnapshot.product_id == current.product_id,
            PriceSnapshot.id < current.id,
            PriceSnapshot.in_stock.is_not(None),
        )
        .order_by(PriceSnapshot.scraped_at.desc(), PriceSnapshot.id.desc())
        .limit(1)
    )


def evaluate_watches(
    db: Session, product: Product, previous: PriceSnapshot | None, current: PriceSnapshot
) -> list[int]:
    """Create Notification rows for active watches and flush; return their ids.

    Does not commit and does no network I/O.
    """
    watches = db.scalars(
        select(Watch)
        .where(Watch.product_id == product.id, Watch.active.is_(True))
        .order_by(Watch.id)
    ).all()
    price = current.price
    last_known_stock = _last_known_stock(db, current) if previous is not None else None
    notifications: list[Notification] = []
    for watch in watches:
        target = watch.target_price
        if target is not None:
            if price <= target:
                if not watch.price_alert_active:
                    watch.price_alert_active = True
                    notifications.append(
                        Notification(
                            watch_id=watch.id,
                            type="price_drop",
                            message=(
                                f"Price dropped to {_money(price, product.currency)} "
                                f"(target {_money(target, product.currency)}): {product.title}"
                            ),
                            price=price,
                        )
                    )
            else:
                watch.price_alert_active = False
        if watch.notify_on_restock and last_known_stock is False and current.in_stock is True:
            notifications.append(
                Notification(
                    watch_id=watch.id,
                    type="restock",
                    message=f"Back in stock at {_money(price, product.currency)}: {product.title}",
                    price=price,
                )
            )
    db.add_all(notifications)
    db.flush()
    return [n.id for n in notifications]
