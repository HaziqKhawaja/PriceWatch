"""Shared fixtures for the fetch-layer tests (import the `*_fixture` names into the module)."""

from types import SimpleNamespace

import pytest

from app.config import get_settings
from app.services import fetcher
from app.services.rate_limit import DomainRateLimiter
from app.services.robots import robots_cache


class RecordingLimiter(DomainRateLimiter):
    """Rate limiter on a fake clock that records every wait() request."""

    def __init__(self):
        self.now = 1000.0
        self.waits: list[tuple[str, float]] = []
        self.slept: list[float] = []
        super().__init__(clock=lambda: self.now, sleep=self._sleep_fake)

    def _sleep_fake(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds

    def wait(self, domain: str, rate_limit_seconds: float) -> None:
        self.waits.append((domain, rate_limit_seconds))
        super().wait(domain, rate_limit_seconds)


@pytest.fixture(autouse=True, name="polite")
def polite_fixture(monkeypatch):
    """Fresh robots cache, fake-clock limiter and no real backoff sleeps per test."""
    robots_cache.clear()
    limiter = RecordingLimiter()
    sleeps: list[float] = []
    monkeypatch.setattr(fetcher, "rate_limiter", limiter)
    monkeypatch.setattr(fetcher, "_sleep", sleeps.append)
    yield SimpleNamespace(limiter=limiter, sleeps=sleeps)
    robots_cache.clear()


@pytest.fixture(name="scraper_env")
def scraper_env_fixture(monkeypatch):
    """Set scraper settings via env for one test; the settings cache is reset after."""

    def set_env(**values: str) -> None:
        for key, value in values.items():
            monkeypatch.setenv(key, value)
        get_settings.cache_clear()

    yield set_env
    monkeypatch.undo()
    get_settings.cache_clear()
