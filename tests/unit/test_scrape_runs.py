from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import responses
from sqlalchemy import select

from app.models import PriceSnapshot, Product, Retailer, ScrapeRun, User, Watch
from app.scrapers.base import ParseError, ScrapeResult, UnsupportedURLError
from app.services import scrape_runs
from app.services.auth import create_user
from app.services.rate_limit import DomainRateLimiter
from app.services.scrape_runs import (
    RunInProgressError,
    execute_scrape_run,
    next_scrape_time,
    run_scrape_cycle,
    start_scrape_run,
)
from app.services.scraping import FetchError

HTML = Path(__file__).resolve().parent.parent / "fixtures" / "html"
SA = "http://shopalpha.mock:8080/items/1"
BM = "http://betamart.mock:8080/items/2"
GG = "http://gammagoods.mock:8080/items/3"


def html(name):
    return (HTML / name).read_text()


class KeepOpen:
    """Session wrapper whose close() is a no-op so writes stay in the test transaction."""

    def __init__(self, session):
        self._s = session

    def __getattr__(self, name):
        return getattr(self._s, name)

    def close(self):
        pass


@pytest.fixture
def factory(db_session):
    return lambda: KeepOpen(db_session)


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(scrape_runs, "rate_limiter", DomainRateLimiter(sleep=lambda s: None))
    from app.services import fetcher
    from app.services.robots import RobotsDecision, robots_cache

    monkeypatch.setattr(fetcher, "_sleep", lambda s: None)
    # robots.txt is covered by the fetcher tests; allow everything here.
    monkeypatch.setattr(
        robots_cache, "check", lambda url, **kw: RobotsDecision(allowed=True, crawl_delay=None)
    )


@pytest.fixture
def evaluate_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(
        scrape_runs.alerts,
        "evaluate_watches",
        lambda db, product, previous, current: calls.append((product.id, previous, current)) or [],
    )
    return calls


def make_product(db, domain, url, title="Old title", price="1.00", watched=True, paused=False):
    """Only watched products are scraped (SPEC 20.10), so watch it unless told otherwise."""
    retailer = db.scalar(select(Retailer).where(Retailer.domain == domain))
    p = Product(retailer=retailer, url=url, title=title, current_price=Decimal(price))
    db.add(p)
    db.flush()
    if watched:
        email = "runs@example.com"
        user = db.scalar(select(User).where(User.email == email)) or create_user(
            db, email, "pw-pw-pw-pw"
        )
        db.add(Watch(user_id=user.id, product_id=p.id, active=not paused))
    db.commit()
    return p


def new_run(db):
    return start_scrape_run(db)


@responses.activate
def test_all_succeed(db_session, seed_retailers, factory, evaluate_calls):
    p1 = make_product(db_session, "shopalpha.mock", SA)
    p2 = make_product(db_session, "betamart.mock", BM)
    responses.get(SA, content_type="text/html", body=html("shopalpha_in_stock.html"))
    responses.get(BM, content_type="text/html", body=html("betamart_product.html"))
    run = new_run(db_session)

    execute_scrape_run(run.id, factory)

    db_session.refresh(run)
    assert (run.products_attempted, run.succeeded, run.failed) == (2, 2, 0)
    assert run.error_summary is None
    assert run.finished_at is not None
    for p in (p1, p2):
        db_session.refresh(p)
        assert p.last_scraped_at is not None
        assert p.current_price is not None
        assert p.in_stock is not None
        assert (
            len(
                db_session.scalars(
                    select(PriceSnapshot).where(PriceSnapshot.product_id == p.id)
                ).all()
            )
            == 1
        )
    assert p1.title == "Acme Noise-Cancelling Headphones"
    assert p1.current_price == Decimal("129.99")
    assert len(evaluate_calls) == 2


@pytest.mark.parametrize(
    ("stored", "scraped", "ok", "final"),
    [
        ("USD", None, True, "USD"),
        ("CAD", None, True, "CAD"),
        ("CAD", "CAD", True, "CAD"),
        ("USD", "CAD", False, "USD"),
        ("CAD", "USD", False, "CAD"),
    ],
)
def test_rescrape_currency_rules(
    db_session, seed_retailers, factory, evaluate_calls, monkeypatch, stored, scraped, ok, final
):
    p = make_product(db_session, "shopalpha.mock", SA)
    p.currency = stored
    p.last_scraped_at = datetime.now(UTC)
    db_session.commit()
    monkeypatch.setattr(
        scrape_runs,
        "scrape",
        lambda *a, **k: ScrapeResult(Decimal("9.00"), True, "T", None, scraped),
    )
    run = new_run(db_session)

    execute_scrape_run(run.id, factory)

    db_session.refresh(p)
    snapshots = db_session.scalars(
        select(PriceSnapshot).where(PriceSnapshot.product_id == p.id)
    ).all()
    assert p.currency == final
    if ok:
        assert p.scrape_status == "ok" and len(snapshots) == 1
        assert p.current_price == Decimal("9.00")
    else:
        assert (p.scrape_status, p.scrape_error_code) == ("parse_failed", "currency_changed")
        assert snapshots == [] and p.current_price == Decimal("1.00")


def test_first_scrape_of_an_unpriced_product_adopts_the_scraped_currency(
    db_session, seed_retailers, factory, evaluate_calls, monkeypatch
):
    p = make_product(db_session, "shopalpha.mock", SA)
    p.currency, p.current_price, p.in_stock, p.last_scraped_at = "USD", None, None, None
    db_session.commit()
    monkeypatch.setattr(
        scrape_runs,
        "scrape",
        lambda *a, **k: ScrapeResult(Decimal("9.00"), True, "Real Title", None, "CAD"),
    )
    run = new_run(db_session)

    execute_scrape_run(run.id, factory)

    db_session.refresh(p)
    assert (p.scrape_status, p.currency) == ("ok", "CAD")
    assert p.current_price == Decimal("9.00") and p.title == "Real Title"
    assert p.last_scraped_at is not None
    assert len(db_session.scalars(select(PriceSnapshot)).all()) == 1


@responses.activate
def test_failures_isolated(db_session, seed_retailers, factory, evaluate_calls):
    make_product(db_session, "shopalpha.mock", SA)
    bad_fetch = make_product(db_session, "betamart.mock", BM)
    bad_parse = make_product(db_session, "gammagoods.mock", GG)
    ok = make_product(db_session, "shopalpha.mock", SA + "9")
    responses.get(SA, content_type="text/html", body=html("shopalpha_in_stock.html"))
    responses.get(BM, status=404)
    responses.get(GG, content_type="text/html", body=html("malformed.html"))
    responses.get(SA + "9", content_type="text/html", body=html("shopalpha_in_stock.html"))
    run = new_run(db_session)

    execute_scrape_run(run.id, factory)

    db_session.refresh(run)
    assert (run.products_attempted, run.succeeded, run.failed) == (4, 2, 2)
    assert run.finished_at is not None
    assert f"{bad_fetch.id} {BM}: FetchError" in run.error_summary
    assert f"{bad_parse.id} {GG}: ParseError" in run.error_summary
    db_session.refresh(ok)
    assert ok.last_scraped_at is not None
    db_session.refresh(bad_fetch)
    assert bad_fetch.last_scraped_at is None


@responses.activate
def test_inactive_retailer_skipped(db_session, seed_retailers, factory, evaluate_calls):
    make_product(db_session, "shopalpha.mock", SA)
    make_product(db_session, "betamart.mock", BM)
    db_session.scalar(select(Retailer).where(Retailer.domain == "betamart.mock")).active = False
    db_session.commit()
    responses.get(SA, content_type="text/html", body=html("shopalpha_in_stock.html"))
    run = new_run(db_session)

    execute_scrape_run(run.id, factory)

    db_session.refresh(run)
    assert (run.products_attempted, run.succeeded, run.failed) == (1, 1, 0)
    assert [c.request.url for c in responses.calls] == [SA]


def test_error_summary_truncated(db_session, seed_retailers, factory, evaluate_calls):
    for i in range(80):
        make_product(
            db_session, "shopalpha.mock", f"http://shopalpha.mock:8080/items/x{i}" + "a" * 50
        )
    with responses.RequestsMock(assert_all_requests_are_fired=False):
        run = new_run(db_session)
        execute_scrape_run(run.id, factory)
    db_session.refresh(run)
    assert run.failed == 80
    assert len(run.error_summary) <= 4000
    assert run.error_summary.endswith("...(truncated)")


def test_start_run_in_progress_and_stale(db_session):
    now = datetime.now(UTC)
    stale = ScrapeRun(started_at=now - timedelta(hours=2))
    db_session.add(stale)
    db_session.commit()
    run = start_scrape_run(db_session)
    assert run.finished_at is None
    assert run.products_attempted == 0
    with pytest.raises(RunInProgressError):
        start_scrape_run(db_session)


def test_run_scrape_cycle_skips_when_in_progress(db_session, seed_retailers, factory):
    make_product(db_session, "shopalpha.mock", SA)
    db_session.add(ScrapeRun(started_at=datetime.now(UTC)))
    db_session.commit()
    assert run_scrape_cycle(factory) is None
    assert db_session.query(ScrapeRun).count() == 1


def test_run_scrape_cycle_creates_no_run_when_nothing_due(db_session, seed_retailers, factory):
    p = make_product(db_session, "shopalpha.mock", SA)
    p.next_scrape_at = datetime.now(UTC) + timedelta(hours=1)
    db_session.commit()
    assert run_scrape_cycle(factory) is None
    assert db_session.query(ScrapeRun).count() == 0


def test_run_scrape_cycle_ignores_due_products_of_cooling_retailers(
    db_session, seed_retailers, factory
):
    p = make_product(db_session, "shopalpha.mock", SA)
    p.retailer.blocked_until = datetime.now(UTC) + timedelta(days=1)
    db_session.commit()
    assert run_scrape_cycle(factory) is None
    assert db_session.query(ScrapeRun).count() == 0


@responses.activate
def test_manual_run_scrapes_products_that_are_not_due(
    db_session, seed_retailers, factory, evaluate_calls
):
    p = make_product(db_session, "shopalpha.mock", SA)
    p.next_scrape_at = datetime.now(UTC) + timedelta(hours=1)
    db_session.commit()
    responses.get(SA, content_type="text/html", body=html("shopalpha_in_stock.html"))
    run = new_run(db_session)

    execute_scrape_run(run.id, factory, due_only=False)

    db_session.refresh(run)
    assert (run.products_attempted, run.succeeded) == (1, 1)


@responses.activate
def test_unwatched_products_are_skipped_by_due_and_manual_runs(
    db_session, seed_retailers, factory, evaluate_calls, monkeypatch
):
    make_product(db_session, "shopalpha.mock", SA, watched=False)
    calls = fake_scrape(monkeypatch, OK_RESULT)
    assert scrape_runs.has_due_products(db_session) is False
    assert counts(run_once(db_session, factory)) == (0, 0, 0, 0)
    assert counts(run_once(db_session, factory, due_only=False)) == (0, 0, 0, 0)
    assert calls == []


def test_paused_only_products_are_checked(
    db_session, seed_retailers, factory, evaluate_calls, monkeypatch
):
    make_product(db_session, "shopalpha.mock", SA, paused=True)
    calls = fake_scrape(monkeypatch, OK_RESULT)
    assert scrape_runs.has_due_products(db_session) is True
    assert counts(run_once(db_session, factory)) == (1, 1, 0, 0)
    assert [c[0] for c in calls] == [SA]


def test_watching_a_skipped_product_makes_it_due_again(
    db_session, seed_retailers, factory, evaluate_calls, monkeypatch
):
    p = make_product(db_session, "shopalpha.mock", SA, watched=False)
    calls = fake_scrape(monkeypatch, OK_RESULT)
    assert counts(run_once(db_session, factory)) == (0, 0, 0, 0)
    user = create_user(db_session, "late@example.com", "pw-pw-pw-pw")
    db_session.add(Watch(user_id=user.id, product_id=p.id))
    db_session.commit()
    assert scrape_runs.has_due_products(db_session) is True
    assert counts(run_once(db_session, factory)) == (1, 1, 0, 0)
    assert [c[0] for c in calls] == [SA]


@responses.activate
def test_run_scrape_cycle_runs(db_session, seed_retailers, factory, evaluate_calls):
    make_product(db_session, "shopalpha.mock", SA)
    responses.get(SA, content_type="text/html", body=html("shopalpha_in_stock.html"))
    run_id = run_scrape_cycle(factory)
    run = db_session.get(ScrapeRun, run_id)
    assert run.finished_at is not None
    assert run.succeeded == 1


@responses.activate
def test_evaluate_watches_previous(db_session, seed_retailers, factory, evaluate_calls):
    make_product(db_session, "shopalpha.mock", SA)
    responses.get(SA, content_type="text/html", body=html("shopalpha_in_stock.html"))
    execute_scrape_run(new_run(db_session).id, factory)
    first = evaluate_calls[0]
    assert first[1] is None
    # finish the first run so a second can start
    db_session.query(ScrapeRun).update({"finished_at": datetime.now(UTC)})
    db_session.query(Product).update({"next_scrape_at": None})
    execute_scrape_run(new_run(db_session).id, factory)
    second = evaluate_calls[1]
    assert second[1] is first[2]
    assert second[2] is not first[2]


def _alert_setup(db, hook_status):
    from app.models import Notification, Watch
    from app.services.auth import create_user

    p = make_product(db, "shopalpha.mock", SA, watched=False)
    u = create_user(db, "alert@example.com", "pw-pw-pw-pw")
    w = Watch(
        user_id=u.id,
        product_id=p.id,
        target_price=Decimal("500"),
        webhook_url="http://hook.example/in",
    )
    db.add(w)
    db.commit()
    responses.get(SA, content_type="text/html", body=html("shopalpha_in_stock.html"))
    responses.post("http://hook.example/in", status=hook_status)
    return p, Notification


@responses.activate
def test_alert_creates_notification_and_calls_webhook(db_session, seed_retailers, factory):
    p, Notification = _alert_setup(db_session, 200)
    run = new_run(db_session)
    execute_scrape_run(run.id, factory)
    db_session.refresh(run)
    assert (run.succeeded, run.failed) == (1, 0)
    n = db_session.scalar(select(Notification))
    assert n.type == "price_drop"
    assert n.delivered is True
    assert [c.request.url for c in responses.calls] == [SA, "http://hook.example/in"]


@responses.activate
def test_webhook_500_still_counts_success(db_session, seed_retailers, factory):
    p, Notification = _alert_setup(db_session, 500)
    run = new_run(db_session)
    execute_scrape_run(run.id, factory)
    db_session.refresh(run)
    assert (run.succeeded, run.failed) == (1, 0)
    n = db_session.scalar(select(Notification))
    assert n.delivered is False
    assert n.delivery_error == "HTTP 500"
    db_session.refresh(p)
    assert p.last_scraped_at is not None


@responses.activate
def test_webhook_exception_does_not_fail_product(db_session, seed_retailers, factory, monkeypatch):
    _alert_setup(db_session, 200)

    def boom(db, ids):
        raise RuntimeError("boom")

    monkeypatch.setattr(scrape_runs.webhooks, "deliver_notifications", boom)
    run = new_run(db_session)
    execute_scrape_run(run.id, factory)
    db_session.refresh(run)
    assert (run.succeeded, run.failed) == (1, 0)


def test_missing_scraper_counts_as_failure(db_session, seed_retailers, factory, evaluate_calls):
    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "shopalpha.mock"))
    retailer.scraper_key = "nonexistent"
    make_product(db_session, "shopalpha.mock", SA)
    run = new_run(db_session)
    execute_scrape_run(run.id, factory)
    db_session.refresh(run)
    assert (run.products_attempted, run.succeeded, run.failed) == (1, 0, 1)
    assert "LookupError" in run.error_summary


def test_run_aborted_is_recorded(db_session, factory):
    run = new_run(db_session)

    class BrokenExecute(KeepOpen):
        def execute(self, *args, **kwargs):
            raise RuntimeError("db exploded")

    execute_scrape_run(run.id, lambda: BrokenExecute(db_session))
    db_session.refresh(run)
    assert run.finished_at is not None
    assert run.error_summary.startswith("run aborted: RuntimeError")


def test_execute_missing_run_row_is_noop(db_session, factory):
    execute_scrape_run(999999, factory)
    assert db_session.scalar(select(ScrapeRun).where(ScrapeRun.id == 999999)) is None


# --- S1: scheduling, cooldowns, backoff ---


@pytest.fixture
def no_jitter(monkeypatch):
    monkeypatch.setattr(scrape_runs._random, "uniform", lambda a, b: 0)


def fake_scrape(monkeypatch, behaviour):
    calls = []

    def _scrape(url, scraper, **kwargs):
        calls.append((url, kwargs))
        if isinstance(behaviour, Exception):
            raise behaviour
        if callable(behaviour):
            return behaviour(url)
        return behaviour

    monkeypatch.setattr(scrape_runs, "scrape", _scrape)
    return calls


OK_RESULT = ScrapeResult(Decimal("9.99"), True, "New title", "X")
INTERVAL = timedelta(minutes=360)


def run_once(db, factory, due_only=True):
    db.query(ScrapeRun).update({"finished_at": datetime.now(UTC)})
    run = new_run(db)
    execute_scrape_run(run.id, factory, due_only=due_only)
    db.refresh(run)
    return run


def counts(run):
    return (run.products_attempted, run.succeeded, run.failed, run.skipped)


def retailer_of(db, domain):
    return db.scalar(select(Retailer).where(Retailer.domain == domain))


def test_next_scrape_time_jitter(monkeypatch):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    monkeypatch.setattr(scrape_runs._random, "uniform", lambda a, b: b)
    assert next_scrape_time(now, timedelta(minutes=100)) == now + timedelta(minutes=110)
    monkeypatch.setattr(scrape_runs._random, "uniform", lambda a, b: a)
    assert next_scrape_time(now, timedelta(minutes=100)) == now + timedelta(minutes=90)


def test_success_sets_schedule_and_calls_with_retailer(
    db_session, seed_retailers, factory, evaluate_calls, no_jitter, monkeypatch
):
    p = make_product(db_session, "shopalpha.mock", SA)
    p.scrape_status, p.consecutive_failures, p.scrape_error = "fetch_failed", 3, "x"
    p.scrape_error_code = "fetch_failed"
    db_session.commit()
    calls = fake_scrape(monkeypatch, OK_RESULT)
    before = datetime.now(UTC)
    run = run_once(db_session, factory)
    assert counts(run) == (1, 1, 0, 0)
    assert calls == [(SA, {"domain": "shopalpha.mock", "rate_limit_seconds": 1})]
    db_session.refresh(p)
    assert (p.scrape_status, p.consecutive_failures) == ("ok", 0)
    assert p.scrape_error is None and p.scrape_error_code is None
    assert before + INTERVAL <= p.next_scrape_at <= datetime.now(UTC) + INTERVAL


def test_not_due_products_not_selected(
    db_session, seed_retailers, factory, evaluate_calls, monkeypatch
):
    p = make_product(db_session, "shopalpha.mock", SA)
    p.next_scrape_at = datetime.now(UTC) + timedelta(hours=1)
    due = make_product(db_session, "shopalpha.mock", SA + "2")
    due.next_scrape_at = None
    db_session.commit()
    calls = fake_scrape(monkeypatch, OK_RESULT)
    run = run_once(db_session, factory)
    assert counts(run) == (1, 1, 0, 0)
    assert [c[0] for c in calls] == [SA + "2"]


def test_due_ordering_nulls_first(db_session, seed_retailers, factory, evaluate_calls, monkeypatch):
    now = datetime.now(UTC)
    a = make_product(db_session, "shopalpha.mock", SA)
    b = make_product(db_session, "shopalpha.mock", SA + "2")
    c = make_product(db_session, "shopalpha.mock", SA + "3")
    a.next_scrape_at = now - timedelta(hours=1)
    b.next_scrape_at = None
    c.next_scrape_at = now - timedelta(hours=2)
    db_session.commit()
    calls = fake_scrape(monkeypatch, OK_RESULT)
    run_once(db_session, factory)
    assert [x[0] for x in calls] == [SA + "2", SA + "3", SA]


def test_inactive_retailer_skipped_keeps_schedule(
    db_session, seed_retailers, factory, evaluate_calls, monkeypatch
):
    p = make_product(db_session, "betamart.mock", BM)
    due = datetime.now(UTC) - timedelta(minutes=5)
    p.next_scrape_at = due
    retailer_of(db_session, "betamart.mock").active = False
    db_session.commit()
    calls = fake_scrape(monkeypatch, OK_RESULT)
    run = run_once(db_session, factory)
    assert counts(run) == (0, 0, 0, 1)
    assert calls == []
    db_session.refresh(p)
    assert p.next_scrape_at == due


def test_blocked_sets_cooldown_and_skips_rest_of_run(
    db_session, seed_retailers, factory, evaluate_calls, monkeypatch
):
    p1 = make_product(db_session, "shopalpha.mock", SA)
    p2 = make_product(db_session, "shopalpha.mock", SA + "2")
    other = make_product(db_session, "betamart.mock", BM)
    for i, p in enumerate((p1, p2, other)):
        p.next_scrape_at = datetime.now(UTC) - timedelta(hours=3 - i)
    db_session.commit()
    err = FetchError("blocked", "HTTP 403", block_reason="HTTP 403")

    def behaviour(url):
        if url.startswith("http://shopalpha"):
            raise err
        return OK_RESULT

    calls = fake_scrape(monkeypatch, behaviour)
    before = datetime.now(UTC)
    run = run_once(db_session, factory)
    assert counts(run) == (2, 1, 1, 1)
    assert [c[0] for c in calls] == [SA, BM]
    retailer = retailer_of(db_session, "shopalpha.mock")
    assert retailer.block_reason == "HTTP 403"
    assert retailer.blocked_until >= before + timedelta(days=7)
    db_session.refresh(p1)
    assert p1.scrape_status == "blocked"
    assert p1.scrape_error_code == "blocked"
    assert "HTTP 403" in p1.scrape_error
    assert p1.next_scrape_at == retailer.blocked_until
    assert p1.consecutive_failures == 0
    db_session.refresh(p2)
    assert p2.scrape_status == "ok"

    # A later run (still in cooldown) skips the retailer entirely.
    p2.next_scrape_at = datetime.now(UTC) - timedelta(minutes=1)
    other.next_scrape_at = datetime.now(UTC) + timedelta(hours=5)
    db_session.commit()
    calls.clear()
    run2 = run_once(db_session, factory)
    assert counts(run2) == (0, 0, 0, 1)
    assert calls == []


def test_cooldown_expiry_probe_clears_block(
    db_session, seed_retailers, factory, evaluate_calls, monkeypatch
):
    p = make_product(db_session, "shopalpha.mock", SA)
    retailer = retailer_of(db_session, "shopalpha.mock")
    retailer.blocked_until = datetime.now(UTC) - timedelta(minutes=1)
    retailer.block_reason = "HTTP 403"
    p.scrape_status = "blocked"
    p.next_scrape_at = retailer.blocked_until
    db_session.commit()
    fake_scrape(monkeypatch, OK_RESULT)
    run = run_once(db_session, factory)
    assert counts(run) == (1, 1, 0, 0)
    db_session.refresh(retailer)
    assert retailer.blocked_until is None and retailer.block_reason is None
    db_session.refresh(p)
    assert p.scrape_status == "ok"


def test_blocked_probe_extends_cooldown(
    db_session, seed_retailers, factory, evaluate_calls, monkeypatch
):
    make_product(db_session, "shopalpha.mock", SA)
    retailer = retailer_of(db_session, "shopalpha.mock")
    retailer.blocked_until = datetime.now(UTC) - timedelta(minutes=1)
    db_session.commit()
    fake_scrape(monkeypatch, FetchError("blocked", "challenge"))
    run = run_once(db_session, factory)
    assert counts(run) == (1, 0, 1, 0)
    db_session.refresh(retailer)
    assert retailer.blocked_until > datetime.now(UTC) + timedelta(days=6)
    assert retailer.block_reason == "challenge"


def test_disallowed_counts_as_skipped(
    db_session, seed_retailers, factory, evaluate_calls, no_jitter, monkeypatch
):
    p = make_product(db_session, "shopalpha.mock", SA)
    fake_scrape(monkeypatch, FetchError("disallowed_by_robots", "robots says no"))
    run = run_once(db_session, factory)
    assert counts(run) == (0, 0, 0, 1)
    assert run.error_summary is None
    db_session.refresh(p)
    assert p.scrape_status == "disallowed"
    assert p.scrape_error_code == "disallowed_by_robots"
    assert p.consecutive_failures == 0
    assert p.next_scrape_at > datetime.now(UTC) + INTERVAL - timedelta(minutes=1)
    assert db_session.scalars(select(PriceSnapshot)).all() == []


def test_rate_limited_reschedules(db_session, seed_retailers, factory, evaluate_calls, monkeypatch):
    p = make_product(db_session, "shopalpha.mock", SA)
    fake_scrape(monkeypatch, FetchError("rate_limited", "429", retry_after=900))
    before = datetime.now(UTC)
    run = run_once(db_session, factory)
    assert counts(run) == (1, 0, 1, 0)
    db_session.refresh(p)
    assert p.scrape_status == "ok"
    assert p.scrape_error_code == "rate_limited"
    assert p.consecutive_failures == 0
    assert before + timedelta(seconds=900) <= p.next_scrape_at
    assert p.next_scrape_at <= datetime.now(UTC) + timedelta(seconds=900)


def test_rate_limited_without_retry_after_uses_interval(
    db_session, seed_retailers, factory, evaluate_calls, monkeypatch
):
    p = make_product(db_session, "shopalpha.mock", SA)
    fake_scrape(monkeypatch, FetchError("rate_limited", "429"))
    run_once(db_session, factory)
    db_session.refresh(p)
    assert p.next_scrape_at > datetime.now(UTC) + INTERVAL - timedelta(minutes=1)


def test_failure_backoff_doubles_and_caps(
    db_session, seed_retailers, factory, evaluate_calls, no_jitter, monkeypatch
):
    p = make_product(db_session, "shopalpha.mock", SA)
    fake_scrape(monkeypatch, FetchError("fetch_failed", "boom"))
    for n, delta in enumerate([INTERVAL * 2, INTERVAL * 4, INTERVAL * 8], start=1):
        p.next_scrape_at = None
        db_session.commit()
        run = run_once(db_session, factory)
        assert counts(run) == (1, 0, 1, 0)
        db_session.refresh(p)
        assert p.consecutive_failures == n
        assert p.scrape_status == "fetch_failed"
        assert p.scrape_error_code == "fetch_failed"
        gap = p.next_scrape_at - datetime.now(UTC)
        assert delta - timedelta(minutes=1) < gap <= delta
    p.next_scrape_at = None
    p.consecutive_failures = 20
    db_session.commit()
    run_once(db_session, factory)
    db_session.refresh(p)
    gap = p.next_scrape_at - datetime.now(UTC)
    assert timedelta(days=7) - timedelta(minutes=1) < gap <= timedelta(days=7)


def test_other_fetch_code_is_recorded(
    db_session, seed_retailers, factory, evaluate_calls, monkeypatch
):
    p = make_product(db_session, "shopalpha.mock", SA)
    fake_scrape(monkeypatch, FetchError("not_found", "404"))
    run_once(db_session, factory)
    db_session.refresh(p)
    assert (p.scrape_status, p.scrape_error_code) == ("fetch_failed", "not_found")


def test_parse_error_and_generic_exception(
    db_session, seed_retailers, factory, evaluate_calls, monkeypatch
):
    p1 = make_product(db_session, "shopalpha.mock", SA)
    p2 = make_product(db_session, "shopalpha.mock", SA + "2")

    def behaviour(url):
        if url == SA:
            raise ParseError("no price")
        raise RuntimeError("weird")

    fake_scrape(monkeypatch, behaviour)
    run = run_once(db_session, factory)
    assert counts(run) == (2, 0, 2, 0)
    assert "ParseError" in run.error_summary and "RuntimeError" in run.error_summary
    db_session.refresh(p1)
    db_session.refresh(p2)
    assert (p1.scrape_status, p1.scrape_error_code) == ("parse_failed", "parse_failed")
    assert (p2.scrape_status, p2.scrape_error_code) == ("fetch_failed", "fetch_failed")
    assert p1.consecutive_failures == p2.consecutive_failures == 1


def test_parse_error_code_and_unsupported_url(
    db_session, seed_retailers, factory, evaluate_calls, monkeypatch
):
    p1 = make_product(db_session, "shopalpha.mock", SA)
    p2 = make_product(db_session, "shopalpha.mock", SA + "2")

    def behaviour(url):
        if url == SA:
            raise ParseError("no price", code="no_price")
        raise UnsupportedURLError("Best Buy needs an API key; see README")

    fake_scrape(monkeypatch, behaviour)
    run = run_once(db_session, factory)
    assert counts(run) == (2, 0, 2, 0)
    db_session.refresh(p1)
    db_session.refresh(p2)
    assert (p1.scrape_status, p1.scrape_error_code) == ("parse_failed", "no_price")
    assert (p2.scrape_status, p2.scrape_error_code) == ("fetch_failed", "api_key_required")
    assert "API key" in p2.scrape_error
    assert p1.consecutive_failures == p2.consecutive_failures == 1


def test_record_failure_error_is_swallowed(
    db_session, seed_retailers, factory, evaluate_calls, monkeypatch
):
    make_product(db_session, "shopalpha.mock", SA)
    fake_scrape(monkeypatch, FetchError("fetch_failed", "boom"))

    def broken(db, product_id, exc):
        raise RuntimeError("db gone")

    monkeypatch.setattr(scrape_runs, "_record_failure", broken)
    run = run_once(db_session, factory)
    assert counts(run) == (1, 0, 1, 0)


def test_run_resets_penalties(db_session, seed_retailers, factory, monkeypatch):
    called = []
    monkeypatch.setattr(scrape_runs.rate_limiter, "reset_penalties", lambda: called.append(1))
    run_once(db_session, factory)
    assert called == [1]


@responses.activate
def test_email_sent_after_webhook_for_opted_in_verified_watch(
    db_session, seed_retailers, factory, email_on, fake_smtp
):
    from app.models import User, Watch

    p, Notification = _alert_setup(db_session, 200)
    db_session.scalar(select(Watch)).notify_by_email = True
    db_session.scalar(select(User)).email_verified_at = datetime.now(UTC)
    db_session.commit()
    run = new_run(db_session)
    execute_scrape_run(run.id, factory)
    n = db_session.scalar(select(Notification))
    assert n.delivered is True
    assert n.email_status == "sent"
    assert len(fake_smtp.log[0].messages) == 1


@responses.activate
def test_email_exception_does_not_fail_product_or_webhook(
    db_session, seed_retailers, factory, monkeypatch
):
    p, Notification = _alert_setup(db_session, 200)

    def boom(db, ids):
        raise RuntimeError("boom")

    monkeypatch.setattr(scrape_runs.email_alerts, "deliver_email_notifications", boom)
    run = new_run(db_session)
    execute_scrape_run(run.id, factory)
    db_session.refresh(run)
    assert (run.succeeded, run.failed) == (1, 0)
    assert db_session.scalar(select(Notification)).delivered is True
