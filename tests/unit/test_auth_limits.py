import pytest

from app.services.auth_limits import SlidingWindowLimiter, too_many


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_allows_until_limit_then_reports_wait():
    clock = FakeClock()
    lim = SlidingWindowLimiter(2, 60, clock)
    assert lim.retry_after("k") is None
    lim.hit("k")
    clock.now += 10
    lim.hit("k")
    assert lim.retry_after("k") == pytest.approx(50)
    assert lim.retry_after("other") is None


def test_window_expiry_frees_slot():
    clock = FakeClock()
    lim = SlidingWindowLimiter(1, 60, clock)
    lim.hit("k")
    assert lim.retry_after("k") == pytest.approx(60)
    clock.now += 60
    assert lim.retry_after("k") is None


def test_reset_and_clear():
    lim = SlidingWindowLimiter(1, 60, FakeClock())
    lim.hit("a")
    lim.hit("b")
    lim.reset("a")
    assert lim.retry_after("a") is None
    assert lim.retry_after("b") is not None
    lim.clear()
    assert lim.retry_after("b") is None


def test_prunes_empty_keys():
    clock = FakeClock()
    lim = SlidingWindowLimiter(5, 60, clock)
    lim.hit("a")
    lim.hit("b")
    clock.now += 61
    lim.hit("b")
    assert lim.retry_after("a") is None
    assert set(lim._hits) == {"b"}
    assert len(lim._hits["b"]) == 1


def test_too_many_messages():
    exc = too_many("login", 30)
    assert exc.status_code == 429
    assert exc.detail == "Too many login attempts. Try again in 1 minute."
    assert exc.headers == {"Retry-After": "30"}
    exc = too_many("sign-up", 11.5 * 60)
    assert exc.detail == "Too many sign-up attempts. Try again in 12 minutes."
    assert exc.headers == {"Retry-After": "690"}


def test_hit_sweeps_stale_keys_past_threshold(monkeypatch):
    monkeypatch.setattr("app.services.auth_limits.SWEEP_THRESHOLD", 3)
    clock = FakeClock()
    lim = SlidingWindowLimiter(5, 60, clock)
    for key in ("a", "b", "c"):
        lim.hit(key)
    clock.now += 61
    lim.hit("d")
    assert set(lim._hits) == {"d"}
