"""In-memory sliding-window rate limits for auth endpoints.

Correct only because production runs exactly one machine (SPEC 17.3).
"""

import math
import threading
import time
from collections import deque
from collections.abc import Callable
from typing import Literal

from fastapi import HTTPException, status

# Above this many tracked keys, hit() sweeps every key, so spoofed IPs or random
# emails can't grow memory without bound between accesses.
SWEEP_THRESHOLD = 10_000


class SlidingWindowLimiter:
    def __init__(
        self, limit: int, window_seconds: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.limit = limit
        self.window = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float] | None:
        hits = self._hits.get(key)
        if hits is None:
            return None
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        if not hits:
            del self._hits[key]
            return None
        return hits

    def retry_after(self, key: str) -> float | None:
        """Seconds until a slot frees, or None if a hit is allowed now."""
        with self._lock:
            now = self._clock()
            hits = self._prune(key, now)
            if hits is None or len(hits) < self.limit:
                return None
            return hits[0] + self.window - now

    def hit(self, key: str) -> None:
        with self._lock:
            now = self._clock()
            if len(self._hits) >= SWEEP_THRESHOLD:
                for stale in list(self._hits):
                    self._prune(stale, now)
            hits = self._prune(key, now)
            if hits is None:
                hits = self._hits[key] = deque()
            hits.append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()


login_email_failures = SlidingWindowLimiter(5, 15 * 60)
login_ip_attempts = SlidingWindowLimiter(20, 15 * 60)
register_ip_attempts = SlidingWindowLimiter(5, 60 * 60)
# Keyed by str(user.id).
verify_email_sends = SlidingWindowLimiter(3, 60 * 60)


def too_many(
    kind: Literal["login", "sign-up", "verification email"], retry_after: float
) -> HTTPException:
    minutes = max(1, math.ceil(retry_after / 60))
    unit = "minute" if minutes == 1 else "minutes"
    what = "verification emails" if kind == "verification email" else f"{kind} attempts"
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=f"Too many {what}. Try again in {minutes} {unit}.",
        headers={"Retry-After": str(math.ceil(retry_after))},
    )
