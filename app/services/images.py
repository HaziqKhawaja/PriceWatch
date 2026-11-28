"""Image proxy fetching (SPEC 19.6): SSRF-checked, size-capped, cached in memory."""

import threading
from collections import OrderedDict
from dataclasses import dataclass
from http.cookiejar import DefaultCookiePolicy
from urllib.parse import urljoin

import requests

from app.config import get_settings
from app.services import url_safety
from app.services.pinned_adapter import PinnedAdapter

ALLOWED_TYPES = frozenset({"image/jpeg", "image/png", "image/webp", "image/gif", "image/avif"})
MAX_REDIRECTS = 3
TIMEOUT_SECONDS = 5
CACHE_BUDGET_BYTES = 100 * 1024 * 1024
CHUNK_BYTES = 64 * 1024


class ImageFetchError(Exception):
    """The image could not be fetched or is not an allowed image."""


@dataclass(frozen=True)
class Image:
    body: bytes
    content_type: str


_session = requests.Session()
_session.trust_env = False
_session.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))  # never store CDN cookies
_hosts = lambda: get_settings().scraper_allowed_hosts  # noqa: E731
_session.mount("http://", PinnedAdapter(_hosts, label="URL"))
_session.mount("https://", PinnedAdapter(_hosts, label="URL"))


class ImageCache:
    """Thread-safe LRU of image bodies keyed by URL, bounded by total bytes."""

    def __init__(self, budget: int = CACHE_BUDGET_BYTES):
        self._budget = budget
        self._size = 0
        self._items: OrderedDict[str, Image] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, url: str) -> Image | None:
        with self._lock:
            image = self._items.get(url)
            if image is not None:
                self._items.move_to_end(url)
            return image

    def put(self, url: str, image: Image) -> None:
        if len(image.body) > self._budget:
            return
        with self._lock:
            old = self._items.pop(url, None)
            if old is not None:
                self._size -= len(old.body)
            self._items[url] = image
            self._size += len(image.body)
            while self._size > self._budget:
                _, evicted = self._items.popitem(last=False)
                self._size -= len(evicted.body)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._size = 0


image_cache = ImageCache()


def _check(url: str) -> None:
    try:
        url_safety.check_outbound_url(
            url, allowed_hosts=get_settings().scraper_allowed_hosts, label="URL"
        )
    except url_safety.UnsafeURLError as exc:
        raise ImageFetchError(str(exc)) from None


def _read_capped(response: requests.Response, limit: int) -> bytes:
    declared = response.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise ImageFetchError("Image is too large")
    chunks: list[bytes] = []
    size = 0
    for chunk in response.iter_content(CHUNK_BYTES):
        size += len(chunk)
        if size > limit:
            raise ImageFetchError("Image is too large")
        chunks.append(chunk)
    return b"".join(chunks)


def _download(url: str) -> Image:
    settings = get_settings()
    for _ in range(MAX_REDIRECTS + 1):
        _check(url)
        try:
            response = _session.get(
                url,
                headers={"User-Agent": settings.SCRAPER_USER_AGENT, "Accept": "image/*"},
                timeout=TIMEOUT_SECONDS,
                allow_redirects=False,
                stream=True,
            )
        except requests.RequestException as exc:
            raise ImageFetchError(f"Request failed: {type(exc).__name__}") from None
        try:
            location = response.headers.get("location")
            if response.status_code in (301, 302, 303, 307, 308) and location:
                url = urljoin(url, location)
                continue
            if response.status_code != 200:
                raise ImageFetchError(f"Upstream status {response.status_code}")
            content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
            if content_type not in ALLOWED_TYPES:
                raise ImageFetchError("Not an allowed image type")
            try:
                body = _read_capped(response, settings.IMAGE_PROXY_MAX_BYTES)
            except requests.RequestException as exc:
                raise ImageFetchError(f"Read failed: {type(exc).__name__}") from None
            if not body:
                raise ImageFetchError("Empty image")
            return Image(body, content_type)
        finally:
            response.close()
    raise ImageFetchError("Too many redirects")


def fetch_image(url: str) -> Image:
    """The image at `url` (a URL the server signed); raises ImageFetchError on any failure."""
    cached = image_cache.get(url)
    if cached is not None:
        return cached
    image = _download(url)
    image_cache.put(url, image)
    return image
