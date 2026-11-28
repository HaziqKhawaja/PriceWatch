"""Email delivery for notifications and address verification (SPEC 18.6)."""

import logging
from html import escape

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Notification, User
from app.services import mailer, tokens
from app.services.alerts import _money
from app.services.mailer import MailError

ERROR_LIMIT = 500

logger = logging.getLogger(__name__)

_BODY = "font-family:Arial,Helvetica,sans-serif;font-size:15px;color:#1a1a1a;line-height:1.5"
_BUTTON = (
    "display:inline-block;padding:10px 18px;background:#2563eb;color:#ffffff;"
    "text-decoration:none;border-radius:6px"
)
_FOOT = "font-size:12px;color:#666666"


def _truncate(message: str) -> str:
    return message[:ERROR_LIMIT]


def _wrap_html(inner: str, footer: str) -> str:
    return (
        f'<div style="{_BODY}">{inner}<hr style="border:0;border-top:1px solid #dddddd">'
        f'<p style="{_FOOT}">{footer}</p></div>'
    )


def build_alert_email(notification: Notification) -> tuple[str, str, str, dict[str, str]]:
    """Return (subject, text, html, headers) for a notification."""
    settings = get_settings()
    watch = notification.watch
    product = watch.product
    base = settings.APP_BASE_URL
    currency = product.currency
    if notification.type == "price_drop":
        price = _money(notification.price, currency) if notification.price is not None else "?"
        subject = f"Price drop: {product.title} is now {price}"
    else:
        subject = f"Back in stock: {product.title}"

    token = tokens.create_unsubscribe_token(watch.id)
    unsubscribe_page = f"{base}/unsubscribe?token={token}"
    unsubscribe_api = f"{base}/api/v1/email/unsubscribe?token={token}"
    view_url = f"{base}/products/{product.id}"
    target = None
    if notification.type == "price_drop" and watch.target_price is not None:
        target = _money(watch.target_price, currency)
    footer = "You're getting this because email alerts are on for this watch."

    lines = [notification.message, ""]
    if target:
        lines.append(f"Your target price: {target}")
    lines += [
        f"View on PriceWatch: {view_url}",
        f"View at the retailer: {product.url}",
        "",
        "-- ",
        f"{footer} Turn them off: {unsubscribe_page}",
    ]
    text = "\n".join(lines) + "\n"

    parts = [f"<p>{escape(notification.message)}</p>"]
    if target:
        parts.append(f"<p>Your target price: <strong>{escape(target)}</strong></p>")
    parts.append(
        f'<p><a href="{escape(view_url, quote=True)}" style="{_BUTTON}">View on PriceWatch</a></p>'
    )
    parts.append(f'<p><a href="{escape(product.url, quote=True)}">View at the retailer</a></p>')
    html = _wrap_html(
        "".join(parts),
        f'{escape(footer)} <a href="{escape(unsubscribe_page, quote=True)}">Turn them off</a>.',
    )
    headers = {
        "List-Unsubscribe": f"<{unsubscribe_api}>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }
    return subject, text, html, headers


def send_verification_email(user: User) -> None:
    """Email a 24-hour verification link. Raises MailError on failure."""
    link = f"{get_settings().APP_BASE_URL}/verify-email?token={tokens.create_verify_token(user)}"
    subject = "Verify your email for PriceWatch"
    text = (
        "Confirm this email address to receive PriceWatch alerts:\n\n"
        f"{link}\n\n"
        "This link expires in 24 hours. If you didn't create a PriceWatch account, "
        "you can ignore this email.\n"
    )
    html = _wrap_html(
        "<p>Confirm this email address to receive PriceWatch alerts.</p>"
        f'<p><a href="{escape(link, quote=True)}" style="{_BUTTON}">Verify email</a></p>',
        "This link expires in 24 hours. If you didn't create a PriceWatch account, "
        "you can ignore this email.",
    )
    mailer.send_email(user.email, subject, text, html)


def deliver_email_notifications(db: Session, notification_ids: list[int]) -> None:
    """Email each notification whose watch opted in. Never raises for delivery failures."""
    enabled = get_settings().email_enabled
    for notification_id in notification_ids:
        try:
            notification = db.get(Notification, notification_id)
            if notification is None or not notification.watch.notify_by_email:
                continue
            if not enabled:
                notification.email_status = "skipped"
                notification.email_error = "Email is not configured"
                continue
            user = notification.watch.user
            if user.email_verified_at is None:
                notification.email_status = "skipped"
                notification.email_error = "Email address not verified"
                continue
            try:
                subject, text, html, headers = build_alert_email(notification)
                mailer.send_email(user.email, subject, text, html, headers)
            except MailError as exc:
                notification.email_status = "failed"
                notification.email_error = _truncate(str(exc))
            else:
                notification.email_status = "sent"
                notification.email_error = None
        except Exception:
            logger.exception("Email delivery failed for notification %s", notification_id)
    try:
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Could not record email delivery results")
