"""Polite HTTP fetching for product pages: SSRF-pinned, robots-aware, rate-limited."""

import logging
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Literal
from urllib.parse import urljoin, urlsplit

import requests

from app.config import get_settings
from app.scrapers.blockwall import detect_block
from app.services import url_safety
from app.services.pinned_adapter import PinnedAdapter
from app.services.rate_limit import rate_limiter
from app.services.robots import MAX_ROBOTS_BYTES, robots_cache

logger = logging.getLogger(__name__)

FetchCode = Literal[
    "fetch_failed",
    "not_found",
    "blocked",
    "disallowed_by_robots",
    "unsafe_url",
    "invalid_url",
    "offsite_redirect",
    "rate_limited",
]

MAX_REDIRECTS = 5
DEFAULT_RETRY_AFTER = 600.0
MAX_RETRY_AFTER = 3600.0
RETRIABLE_STATUSES = frozenset({500, 502, 503, 504})
CHUNK_BYTES = 64 * 1024
ACCEPT = "text/html,application/xhtml+xml,application/json;q=0.9"


_API_KEY = re.compile(r"(api[_-]?key=)[^&\s'\"]+", re.IGNORECASE)


def redact(text: str) -> str:
    """Hide API keys (apiKey=...) in URLs before they reach logs, errors or the database."""
    return _API_KEY.sub(r"\1***", text)


class FetchError(Exception):
    """A page could not be fetched. `code` says why; str(exc) is a short message."""

    def __init__(
        self,
        code: FetchCode,
        message: str,
        *,
        retry_after: float | None = None,
        block_reason: str | None = None,
    ):
        super().__init__(redact(message))
        self.code = code
        self.retry_after = retry_after
        self.block_reason = block_reason


@dataclass(frozen=True)
class FetchResponse:
    url: str
    status: int
    headers: Mapping[str, str]
    text: str
    truncated: bool = False  # only with allow_truncated: the body was cut at SCRAPER_MAX_BYTES


_session = requests.Session()
_session.trust_env = False
_adapter_hosts = lambda: get_settings().scraper_allowed_hosts  # noqa: E731
_session.mount("http://", PinnedAdapter(_adapter_hosts, label="URL"))
_session.mount("https://", PinnedAdapter(_adapter_hosts, label="URL"))

_sleep = time.sleep  # patchable in tests


def _check_url(url: str) -> None:
    try:
        url_safety.check_outbound_url(
            url, allowed_hosts=get_settings().scraper_allowed_hosts, label="URL"
        )
    except url_safety.InvalidURLError as exc:
        raise FetchError("invalid_url", str(exc)) from None
    except url_safety.UnsafeURLError as exc:
        raise FetchError("unsafe_url", str(exc)) from None


def _on_domain(url: str, domain: str) -> bool:
    host = (urlsplit(url).hostname or "").lower().rstrip(".").removeprefix("www.")
    return host == domain or host.endswith("." + domain)


def _send(url: str, limiter_domain: str, rate_limit_seconds: float) -> requests.Response:
    """One rate-limited, SSRF-checked GET without redirects; the body is not yet read."""
    _check_url(url)
    rate_limiter.wait(limiter_domain, rate_limit_seconds)
    _session.cookies.clear()
    try:
        return _session.get(
            url,
            headers={
                "User-Agent": get_settings().SCRAPER_USER_AGENT,
                "Accept": ACCEPT,
                "Accept-Language": "en-US",
            },
            timeout=get_settings().SCRAPER_TIMEOUT_SECONDS,
            allow_redirects=False,
            stream=True,
        )
    except requests.RequestException as exc:
        if "Blocked: " in str(exc):  # the connection-time SSRF guard refused the address
            raise FetchError("unsafe_url", "URL must not point to a private address") from None
        raise


def _read_body(response: requests.Response, limit: int) -> tuple[bytes, bool]:
    """Read up to `limit` bytes; the flag says whether the body was longer."""
    chunks: list[bytes] = []
    size = 0
    try:
        for chunk in response.iter_content(CHUNK_BYTES):
            chunks.append(chunk)
            size += len(chunk)
            if size > limit:
                return b"".join(chunks)[:limit], True
    finally:
        response.close()
    return b"".join(chunks), False


def _decode(response: requests.Response, content: bytes) -> str:
    # requests defaults text/* to ISO-8859-1 when no charset is declared; trust only
    # an explicit charset, otherwise assume UTF-8.
    declared = "charset=" in response.headers.get("content-type", "").lower()
    encoding = (response.encoding if declared else None) or "utf-8"
    try:
        return content.decode(encoding, errors="replace")
    except LookupError:
        return content.decode("utf-8", errors="replace")


def _redirect_target(response: requests.Response, url: str) -> str | None:
    location = response.headers.get("location")
    if response.status_code in (301, 302, 303, 307, 308) and location:
        return urljoin(url, location)
    return None


def fetch_robots_txt(url: str, limiter_domain: str, rate_limit_seconds: float) -> tuple[int, str]:
    """GET robots.txt (following up to 5 redirects, no robots recursion); returns
    (status, text). Raises FetchError for unsafe URLs, requests exceptions for network
    errors."""
    for _ in range(MAX_REDIRECTS + 1):
        response = _send(url, limiter_domain, rate_limit_seconds)
        target = _redirect_target(response, url)
        if target is None:
            content, _ = _read_body(response, MAX_ROBOTS_BYTES)
            return response.status_code, _decode(response, content)
        response.close()
        url = target
    raise FetchError("fetch_failed", "Too many redirects fetching robots.txt")


def parse_retry_after(value: str | None, now: datetime | None = None) -> float:
    """Seconds from a Retry-After header (delta or HTTP date); default 600, capped at 3600."""
    if not value:
        return DEFAULT_RETRY_AFTER
    value = value.strip()
    try:
        seconds = float(value)
    except ValueError:
        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return DEFAULT_RETRY_AFTER
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        seconds = (when - (now or datetime.now(UTC))).total_seconds()
    return min(max(seconds, 0.0), MAX_RETRY_AFTER)


def _classify(
    response: requests.Response, url: str, domain: str, text: str, expect: str
) -> FetchResponse:
    """Turn a final (non-redirect) response into a FetchResponse or raise FetchError.
    Retriable failures are signalled by the caller before this point."""
    status = response.status_code
    reason = detect_block(status, response.headers, text)
    if reason is not None:
        raise FetchError("blocked", f"Blocked by {url} ({reason})", block_reason=reason)
    if status == 429 or (status == 503 and "retry-after" in response.headers):
        rate_limiter.penalize(domain)
        retry_after = parse_retry_after(response.headers.get("retry-after"))
        raise FetchError("rate_limited", f"HTTP {status} fetching {url}", retry_after=retry_after)
    if status in (404, 410):
        raise FetchError("not_found", f"HTTP {status} fetching {url}")
    if not 200 <= status < 300:
        raise FetchError("fetch_failed", f"HTTP {status} fetching {url}")
    ctype = response.headers.get("content-type")
    # Shopify serves its JSON product endpoint (/products/<handle>.js) as text/javascript.
    accepted = {
        "html": ("html",),
        "json": ("json", "javascript"),
        "xml": ("xml", "text/plain"),  # sitemaps
    }[expect]
    if ctype is not None and not any(kind in ctype.lower() for kind in accepted):
        raise FetchError("fetch_failed", f"Unexpected content type {ctype!r} fetching {url}")
    return FetchResponse(url=url, status=status, headers=response.headers, text=text)


def _get_hop(
    url: str, domain: str, spacing: float, expect: str, allow_truncated: bool = False
) -> FetchResponse | str:
    """Fetch one URL with retries. Returns the FetchResponse, or the redirect target URL.
    With `allow_truncated`, an oversized body is cut at SCRAPER_MAX_BYTES instead of failing."""
    settings = get_settings()
    attempt = 0
    while True:
        try:
            response = _send(url, domain, spacing)
        except FetchError:
            raise
        except (requests.ConnectionError, requests.Timeout) as exc:
            error = f"Network error fetching {url}: {exc}"
        except requests.RequestException as exc:
            raise FetchError("fetch_failed", f"Network error fetching {url}: {exc}") from None
        else:
            target = _redirect_target(response, url)
            if target is not None:
                response.close()
                return target
            content, too_big = _read_body(response, settings.SCRAPER_MAX_BYTES)
            status = response.status_code
            if too_big and 200 <= status < 300 and not allow_truncated:
                raise FetchError("fetch_failed", f"Response from {url} is too large")
            text = _decode(response, content)
            retriable = status in RETRIABLE_STATUSES and not (
                status == 503 and "retry-after" in response.headers
            )
            if retriable and detect_block(status, response.headers, text) is None:
                error = f"HTTP {status} fetching {url}"
            else:
                result = _classify(response, url, domain, text, expect)
                return replace(result, truncated=too_big) if too_big else result
        if attempt >= settings.SCRAPER_MAX_RETRIES:
            raise FetchError("fetch_failed", error)
        delay = 2**attempt
        logger.warning(
            "Fetch failed (%s); retry %d/%d in %ds",
            redact(error),
            attempt + 1,
            settings.SCRAPER_MAX_RETRIES,
            delay,
        )
        _sleep(delay)
        attempt += 1


def fetch(
    url: str,
    *,
    domain: str,
    rate_limit_seconds: float,
    expect: Literal["html", "json", "xml"] = "html",
    check_robots: bool = True,
    allow_truncated: bool = False,
) -> FetchResponse:
    """Fetch a page politely. Redirects are followed manually (max 5) and every hop is
    checked for SSRF, domain and robots.txt. Raises FetchError."""
    domain = domain.lower().removeprefix("www.")
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        _check_url(current)
        if not _on_domain(current, domain):
            raise FetchError("offsite_redirect", f"{current} is not on {domain}")
        spacing = rate_limit_seconds
        if check_robots:
            decision = robots_cache.check(
                current, domain=domain, rate_limit_seconds=rate_limit_seconds
            )
            if not decision.allowed:
                raise FetchError("disallowed_by_robots", f"robots.txt disallows {current}")
            spacing = max(spacing, decision.crawl_delay or 0)
        result = _get_hop(current, domain, spacing, expect, allow_truncated)
        if isinstance(result, FetchResponse):
            return result
        current = result
    raise FetchError("fetch_failed", f"Too many redirects fetching {url}")
