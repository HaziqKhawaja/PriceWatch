"""robots.txt checking (RFC 9309) with an in-memory per-origin cache."""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

import requests
from protego import Protego

from app.config import get_settings

ROBOTS_TOKEN = "PriceWatch"
MAX_ROBOTS_BYTES = 500 * 1024
FAILURE_TTL_SECONDS = 3600

logger = logging.getLogger(__name__)

_ALLOW_ALL = "User-agent: *\nAllow: /\n"
_DISALLOW_ALL = "User-agent: *\nDisallow: /\n"


@dataclass(frozen=True)
class RobotsDecision:
    allowed: bool
    crawl_delay: float | None = None


class RobotsCache:
    """Fetches and caches robots.txt per scheme+netloc. Thread-safe."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._entries: dict[str, tuple[float, Protego]] = {}

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def check(
        self, url: str, *, domain: str | None = None, rate_limit_seconds: float = 0.0
    ) -> RobotsDecision:
        """Is PriceWatch allowed to fetch url? `domain`/`rate_limit_seconds` space the
        robots.txt request through the rate limiter (default: the URL's own host)."""
        parts = urlsplit(url)
        origin = f"{parts.scheme.lower()}://{parts.netloc.lower()}"
        parser = self._lookup(origin)
        if parser is None:
            limiter_domain = domain or (parts.hostname or "").removeprefix("www.")
            parser = self._load(origin, limiter_domain, rate_limit_seconds)
        delay = parser.crawl_delay(ROBOTS_TOKEN)
        return RobotsDecision(
            allowed=bool(parser.can_fetch(url, ROBOTS_TOKEN)),
            crawl_delay=float(delay) if delay is not None else None,
        )

    def sitemaps(
        self, url: str, *, domain: str | None = None, rate_limit_seconds: float = 0.0
    ) -> list[str]:
        """The `Sitemap:` URLs declared in the origin's robots.txt (empty if none)."""
        parts = urlsplit(url)
        origin = f"{parts.scheme.lower()}://{parts.netloc.lower()}"
        parser = self._lookup(origin)
        if parser is None:
            limiter_domain = domain or (parts.hostname or "").removeprefix("www.")
            parser = self._load(origin, limiter_domain, rate_limit_seconds)
        return list(parser.sitemaps)

    def _lookup(self, origin: str) -> Protego | None:
        with self._lock:
            entry = self._entries.get(origin)
        if entry is None or entry[0] <= self._clock():
            return None
        return entry[1]

    def _load(self, origin: str, limiter_domain: str, rate_limit_seconds: float) -> Protego:
        from app.services.fetcher import FetchError, fetch_robots_txt  # circular at import

        ttl = FAILURE_TTL_SECONDS
        try:
            status, body = fetch_robots_txt(
                f"{origin}/robots.txt", limiter_domain, rate_limit_seconds
            )
        except (FetchError, requests.RequestException) as exc:
            logger.warning("robots.txt unavailable for %s (%s); disallowing", origin, exc)
            rules = _DISALLOW_ALL
        else:
            if 200 <= status < 300:
                rules = body
                ttl = get_settings().ROBOTS_CACHE_HOURS * 3600
            elif status == 429 or status >= 500:
                logger.warning("robots.txt for %s returned %d; disallowing", origin, status)
                rules = _DISALLOW_ALL
            else:
                rules = _ALLOW_ALL
                ttl = get_settings().ROBOTS_CACHE_HOURS * 3600
        parser = Protego.parse(rules)
        with self._lock:
            self._entries[origin] = (self._clock() + ttl, parser)
        return parser


robots_cache = RobotsCache()
