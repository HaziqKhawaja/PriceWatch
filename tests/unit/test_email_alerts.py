from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models import Notification, Product, Retailer, Watch
from app.services import email_alerts, mailer, tokens
from app.services.mailer import MailError

TITLE = '<b>Acme</b> & "Co"'


@pytest.fixture
def make(db_session, seed_retailers, user):
    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "shopalpha.mock"))
    product = Product(
        retailer=retailer,
        url="http://shopalpha.mock:8080/items/1?a=1&b=<2>",
        title=TITLE,
        current_price=Decimal("1234.50"),
        currency="CAD",
        in_stock=True,
    )
    db_session.add(product)
    db_session.flush()

    def _make(type_="price_drop", notify=True, verified=True, message="Dropped <now>"):
        from datetime import UTC, datetime

        user.email_verified_at = datetime.now(UTC) if verified else None
        w = Watch(
            user_id=user.id,
            product_id=product.id,
            target_price=Decimal("1500"),
            notify_by_email=notify,
        )
        db_session.add(w)
        db_session.flush()
        n = Notification(watch_id=w.id, type=type_, message=message, price=Decimal("1234.50"))
        db_session.add(n)
        db_session.flush()
        return product, w, n

    return _make


def test_price_drop_content(email_on, make):
    p, w, n = make()
    subject, text, html, headers = email_alerts.build_alert_email(n)
    assert subject == f"Price drop: {TITLE} is now CA$1,234.50"
    assert "Dropped <now>" in text
    assert "CA$1,500.00" in text
    assert f"http://app.test/products/{p.id}" in text
    assert p.url in text
    token = tokens.create_unsubscribe_token(w.id)
    assert f"http://app.test/unsubscribe?token={token}" in text
    assert headers == {
        "List-Unsubscribe": f"<http://app.test/api/v1/email/unsubscribe?token={token}>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }
    # HTML escapes all user and retailer text.
    assert "Dropped &lt;now&gt;" in html
    assert "Dropped <now>" not in html
    assert "a=1&amp;b=&lt;2&gt;" in html
    assert "<2>" not in html
    assert f"http://app.test/products/{p.id}" in html


def test_restock_subject_and_no_target(email_on, make):
    _, _, n = make("restock")
    subject, text, _, _ = email_alerts.build_alert_email(n)
    assert subject == f"Back in stock: {TITLE}"
    assert "target price" not in text.lower()


def test_verification_email(email_on, user, monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "send_email", lambda *a, **k: sent.append(a))
    email_alerts.send_verification_email(user)
    to, subject, text, html = sent[0]
    assert (to, subject) == (user.email, "Verify your email for PriceWatch")
    assert "http://app.test/verify-email?token=" in text
    token = text.split("token=")[1].split()[0]
    assert tokens.read_verify_token(token) == (user.id, user.email)
    assert "24 hours" in text
    assert token in html


def deliver(db_session, n):
    email_alerts.deliver_email_notifications(db_session, [n.id])
    db_session.refresh(n)


def test_skips_watches_without_opt_in(email_on, fake_smtp, db_session, make):
    _, _, n = make(notify=False)
    deliver(db_session, n)
    assert n.email_status is None and n.email_error is None
    assert fake_smtp.log == []


def test_disabled_is_skipped(fake_smtp, db_session, make):
    _, _, n = make()
    deliver(db_session, n)
    assert (n.email_status, n.email_error) == ("skipped", "Email is not configured")
    assert fake_smtp.log == []


def test_unverified_is_skipped(email_on, fake_smtp, db_session, make):
    _, _, n = make(verified=False)
    deliver(db_session, n)
    assert (n.email_status, n.email_error) == ("skipped", "Email address not verified")
    assert fake_smtp.log == []


def test_sent(email_on, fake_smtp, db_session, make, user):
    _, _, n = make()
    n.email_error = "stale"
    deliver(db_session, n)
    assert (n.email_status, n.email_error) == ("sent", None)
    msg = fake_smtp.log[0].messages[0]
    assert msg["To"] == user.email
    assert msg["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"


def test_failed_truncates_error(email_on, db_session, make, monkeypatch):
    def boom(*a, **k):
        raise MailError("x" * 900)

    monkeypatch.setattr(mailer, "send_email", boom)
    _, _, n = make()
    deliver(db_session, n)
    assert n.email_status == "failed" and len(n.email_error) == 500


def test_unexpected_error_does_not_raise(email_on, db_session, make, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("bug")

    monkeypatch.setattr(mailer, "send_email", boom)
    _, _, n = make()
    deliver(db_session, n)
    assert n.email_status is None


def test_unknown_notification_id_is_ignored(email_on, db_session):
    email_alerts.deliver_email_notifications(db_session, [999_999])
