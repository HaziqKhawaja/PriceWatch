import threading
import time
from collections.abc import Callable

MAX_PENALTY = 8


class DomainRateLimiter:
    """Ensure at least `rate_limit_seconds` between requests to the same domain,
    scaled by a per-domain penalty multiplier (doubled on each 429, capped at x8)."""

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next_allowed: dict[str, float] = {}
        self._multipliers: dict[str, int] = {}

    def wait(self, domain: str, rate_limit_seconds: float) -> None:
        with self._lock:
            now = self._clock()
            slot = max(now, self._next_allowed.get(domain, now))
            spacing = max(rate_limit_seconds, 0) * self._multipliers.get(domain, 1)
            self._next_allowed[domain] = slot + spacing
        delay = slot - now
        if delay > 0:
            self._sleep(delay)

    def penalize(self, domain: str) -> None:
        """Double the domain's spacing multiplier (cap x8) after a 429."""
        with self._lock:
            self._multipliers[domain] = min(self._multipliers.get(domain, 1) * 2, MAX_PENALTY)

    def multiplier(self, domain: str) -> int:
        with self._lock:
            return self._multipliers.get(domain, 1)

    def reset_penalties(self) -> None:
        """Forget all penalties (called at the start of every scrape run)."""
        with self._lock:
            self._multipliers.clear()


rate_limiter = DomainRateLimiter()
