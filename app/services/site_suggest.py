"""Company-name site suggestions (SPEC 19.11): known retailers plus an external brand search.

Queries are never logged, and the provider key never appears in logs or responses.
"""

import logging
import math
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol

import requests
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import Retailer, User
from app.schemas.site_suggest import SiteSuggestion, SiteSuggestRead
from app.scrapers.registry import get_scraper_by_key
from app.services.auth_limits import SlidingWindowLimiter

logger = logging.getLogger(__name__)

MAX_SUGGESTIONS = 8
CACHE_MAX_ENTRIES = 2_000
PROVIDER_TIMEOUT_SECONDS = 2
MOCK_PORT = 8080
LOGODEV_SEARCH_URL = "https://api.logo.dev/v2/search"
USER_AGENT = "PriceWatch/1.0"
SUGGEST_PATH = "/discover/suggest"

# Registrable domains never suggested. A trailing ".*" matches any public suffix.
MARKETPLACE_AND_SOCIAL_DOMAINS = frozenset(
    {
        "amazon.*",
        "ebay.*",
        "etsy.com",
        "aliexpress.com",
        "temu.com",
        "shein.com",
        "wish.com",
        "alibaba.com",
        "facebook.com",
        "instagram.com",
        "x.com",
        "twitter.com",
        "tiktok.com",
        "youtube.com",
        "linkedin.com",
        "wikipedia.org",
        "reddit.com",
        "pinterest.com",
    }
)
# Scrapers browsing can't use: Amazon is never supported, Best Buy needs its API key and
# discovery rejects it regardless (SPEC 19.4).
UNBROWSABLE_SCRAPERS = frozenset({"amazon", "bestbuy"})
SECOND_LEVEL_LABELS = frozenset({"co", "com", "net", "org"})
# Two-letter TLDs kept: the supported regions plus TLDs used as generic ones.
ALLOWED_CC_TLDS = frozenset(
    {"ca", "us", "io", "co", "ai", "me", "tv", "gg", "fm", "ly", "so", "to", "sh"}
)
REGIONS: dict[str, Literal["US", "CA"]] = {"ca": "CA", "us": "US"}

_URL_LIKE = re.compile(r"^[^\s]+\.[a-z]{2,}(/.*)?$", re.IGNORECASE)
_LABEL = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
_TLD = re.compile(r"^[a-z]{2,24}$")


class RedactSuggestQuery(logging.Filter):
    """Strips the query string from uvicorn access-log lines for the suggest endpoint, so
    typed store names never reach the logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            path = args[2]
            if path.split("?", 1)[0].endswith(SUGGEST_PATH) and "?" in path:
                record.args = (*args[:2], path.split("?", 1)[0] + "?q=[redacted]", *args[3:])
        return True


def looks_like_url_or_domain(query: str) -> bool:
    return "://" in query or _URL_LIKE.match(query) is not None


# --- providers ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ProviderHit:
    name: str
    domain: str
    logo_url: str | None


class ProviderError(Exception):
    """The provider failed; the message never contains the query or the key."""


class SiteProvider(Protocol):
    name: Literal["none", "logodev"]

    def suggest(self, query: str) -> list[ProviderHit]: ...


class NoneProvider:
    name: Literal["none", "logodev"] = "none"

    def suggest(self, query: str) -> list[ProviderHit]:
        return []


class LogoDevProvider:
    name: Literal["none", "logodev"] = "logodev"

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    def suggest(self, query: str) -> list[ProviderHit]:
        try:
            response = requests.get(
                LOGODEV_SEARCH_URL,
                params={"q": query, "method": "typeahead", "limit": 10},
                headers={"Authorization": f"Bearer {self._api_key}", "User-Agent": USER_AGENT},
                timeout=PROVIDER_TIMEOUT_SECONDS,
                allow_redirects=False,
            )
        except requests.RequestException as exc:  # messages can embed the URL and query
            raise ProviderError(type(exc).__name__) from None
        if response.status_code != 200:
            raise ProviderError(f"HTTP {response.status_code}")
        try:
            data = response.json()["data"]
        except (ValueError, KeyError, TypeError):
            raise ProviderError("malformed response") from None
        if not isinstance(data, list):
            raise ProviderError("malformed response")
        hits = []
        for row in data:
            if not isinstance(row, dict):
                continue
            name, domain, logo = row.get("name"), row.get("domain"), row.get("logo_url")
            if not isinstance(name, str) or not isinstance(domain, str):
                continue
            hits.append(ProviderHit(name, domain, logo if isinstance(logo, str) else None))
        return hits


def get_provider(settings: Settings) -> SiteProvider:
    if settings.SITE_SUGGEST_PROVIDER == "logodev":
        key = settings.SITE_SUGGEST_API_KEY.strip()
        if key:
            return LogoDevProvider(key)
        logger.warning("SITE_SUGGEST_PROVIDER=logodev but SITE_SUGGEST_API_KEY is empty; disabled")
    return NoneProvider()


# --- cache and limiter -------------------------------------------------------------------


class SuggestCache:
    """Thread-safe in-memory TTL + LRU cache of provider hits, per process."""

    def __init__(
        self, max_entries: int = CACHE_MAX_ENTRIES, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._max = max_entries
        self._clock = clock
        self._lock = threading.Lock()
        self._entries: OrderedDict[str, tuple[float, list[ProviderHit]]] = OrderedDict()

    def get(self, key: str) -> list[ProviderHit] | None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if entry[0] <= self._clock():
                del self._entries[key]
                return None
            self._entries.move_to_end(key)
            return entry[1]

    def put(self, key: str, hits: list[ProviderHit], ttl_seconds: float) -> None:
        with self._lock:
            self._entries[key] = (self._clock() + ttl_seconds, hits)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


suggest_cache = SuggestCache()
# Keyed by str(user.id); the limit is refreshed from settings on every use.
suggest_hits = SlidingWindowLimiter(60, 60)


class SuggestRateLimited(Exception):
    def __init__(self, retry_after: float) -> None:
        self.retry_after = retry_after
        minutes = max(1, math.ceil(retry_after / 60))
        unit = "minute" if minutes == 1 else "minutes"
        self.message = f"Too many store searches. Try again in {minutes} {unit}."
        super().__init__(self.message)


# --- domain rules ------------------------------------------------------------------------


def registrable_domain(domain: str) -> str:
    labels = domain.split(".")
    if len(labels) >= 3 and labels[-2] in SECOND_LEVEL_LABELS and len(labels[-1]) == 2:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def _is_valid_hostname(domain: str) -> bool:
    labels = domain.split(".")
    return (
        len(domain) <= 253
        and len(labels) >= 2
        and all(_LABEL.match(label) for label in labels)
        and _TLD.match(labels[-1]) is not None
    )


def _normalize_domain(raw: str) -> str:
    return raw.strip().lower().rstrip(".").removeprefix("www.")


def _is_denied(registrable: str) -> bool:
    if registrable in MARKETPLACE_AND_SOCIAL_DOMAINS:
        return True
    return f"{registrable.split('.')[0]}.*" in MARKETPLACE_AND_SOCIAL_DOMAINS


def _region(domain: str) -> Literal["US", "CA"] | None:
    return REGIONS.get(domain.rsplit(".", 1)[-1])


def _alnum(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _brand_matches(query: str, name: str, registrable: str) -> bool:
    needle = _alnum(query)
    if not needle:
        return False
    return _alnum(name).startswith(needle) or _alnum(registrable.split(".")[0]).startswith(needle)


def _url_for(domain: str, mock_hosts: frozenset[str]) -> str:
    return f"http://{domain}:{MOCK_PORT}/" if domain in mock_hosts else f"https://{domain}/"


def _is_usable(retailer: Retailer) -> bool:
    if not retailer.active:
        return False
    if retailer.blocked_until is not None and retailer.blocked_until > datetime.now(UTC):
        return False
    scraper = get_scraper_by_key(retailer.scraper_key)
    return scraper is not None and scraper.key not in UNBROWSABLE_SCRAPERS


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# --- service -----------------------------------------------------------------------------


def _known_retailers(db: Session, query: str) -> list[Retailer]:
    pattern = _escape_like(query) + "%"
    rows = db.scalars(
        select(Retailer)
        .where(
            or_(
                Retailer.name.ilike(pattern, escape="\\"),
                Retailer.domain.ilike(pattern, escape="\\"),
            )
        )
        .order_by(Retailer.name, Retailer.id)
    )
    return [r for r in rows if _is_usable(r)]


def _external_hits(provider: SiteProvider, query: str, settings: Settings) -> list[ProviderHit]:
    key = " ".join(query.lower().split())
    cached = suggest_cache.get(key)
    if cached is not None:
        return cached
    try:
        hits = provider.suggest(query)
    except ProviderError as exc:
        logger.warning("Site suggestion provider %s failed: %s", provider.name, exc)
        return []
    suggest_cache.put(key, hits, settings.SITE_SUGGEST_CACHE_HOURS * 3600)
    return hits


def suggest(db: Session, user: User, query: str) -> SiteSuggestRead:
    """Suggestions for a trimmed 2-64 character query. Raises SuggestRateLimited."""
    settings = get_settings()
    provider = get_provider(settings)
    if looks_like_url_or_domain(query):
        return SiteSuggestRead(suggestions=[], provider=provider.name)

    suggest_hits.limit = settings.SITE_SUGGEST_RATE_LIMIT_PER_MINUTE
    wait = suggest_hits.retry_after(str(user.id))
    if wait is not None:
        raise SuggestRateLimited(wait)
    suggest_hits.hit(str(user.id))

    mock_hosts = settings.scraper_allowed_hosts
    suggestions: list[SiteSuggestion] = []
    by_domain: dict[str, int] = {}
    for retailer in _known_retailers(db, query):
        if retailer.domain in by_domain:
            continue
        by_domain[retailer.domain] = len(suggestions)
        suggestions.append(
            SiteSuggestion(
                name=retailer.name,
                domain=retailer.domain,
                url=_url_for(retailer.domain, mock_hosts),
                logo_url=None,
                region=_region(retailer.domain),
                source="known",
            )
        )

    hits = _external_hits(provider, query, settings)
    if hits:
        retailers = list(db.scalars(select(Retailer)))
        unusable = {r.domain for r in retailers if not _is_usable(r)}
        seen: set[str] = set()
        for hit in hits:
            domain = _normalize_domain(hit.domain)
            if not _is_valid_hostname(domain):
                continue
            registrable = registrable_domain(domain)
            tld = registrable.rsplit(".", 1)[-1]
            if (
                registrable in seen
                or _is_denied(registrable)
                or (len(tld) == 2 and tld not in ALLOWED_CC_TLDS)
                or not _brand_matches(query, hit.name, registrable)
                or any(domain == d or domain.endswith("." + d) for d in unusable)
            ):
                continue
            seen.add(registrable)
            logo = hit.logo_url if hit.logo_url and hit.logo_url.startswith("https://") else None
            known_at = by_domain.get(domain)
            if known_at is not None:  # the known entry wins but takes the logo
                if suggestions[known_at].logo_url is None and logo is not None:
                    suggestions[known_at] = SiteSuggestion(
                        **{**suggestions[known_at].model_dump(), "logo_url": logo}
                    )
                continue
            suggestions.append(
                SiteSuggestion(
                    name=hit.name.strip() or domain,
                    domain=domain,
                    url=f"https://{domain}/",
                    logo_url=logo,
                    region=_region(domain),
                    source="external",
                )
            )
    return SiteSuggestRead(suggestions=suggestions[:MAX_SUGGESTIONS], provider=provider.name)
