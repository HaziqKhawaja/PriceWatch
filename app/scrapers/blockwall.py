"""Detect bot walls: 401/403 responses and CAPTCHA / challenge pages."""

import re
from collections.abc import Mapping

INSPECT_BYTES = 200 * 1024

# Markers that identify a challenge page on their own.
_STRONG_MARKERS: dict[str, str] = {
    "api-services-support@amazon.com": "Amazon robot check",
    "px-captcha": "PerimeterX challenge",
    "cf-chl-": "Cloudflare challenge",
}
# Markers that real product pages can also carry (review forms, bot-detection scripts),
# so they count only when the page has no schema.org Product data.
_WEAK_MARKERS: dict[str, str] = {
    "robot check": "Amazon robot check",
    "challenge-platform": "Cloudflare challenge",
    "g-recaptcha": "CAPTCHA challenge",
    "h-captcha": "CAPTCHA challenge",
}
_PRODUCT_DATA = re.compile(
    r'"@type"\s*:\s*"product"|itemtype\s*=\s*["\']https?://schema\.org/product', re.IGNORECASE
)


def detect_block(status: int, headers: Mapping[str, str], body: str) -> str | None:
    """Return a short reason if the response is a block or challenge, else None."""
    if status in (401, 403):
        return f"HTTP {status}"
    if headers.get("cf-mitigated", "").lower() == "challenge":
        return "Cloudflare challenge"
    text = body[:INSPECT_BYTES].lower()
    for marker, reason in _STRONG_MARKERS.items():
        if marker in text:
            return reason
    if "access denied" in text and "reference #" in text:
        return "Akamai access denied"
    if not _PRODUCT_DATA.search(text):
        for marker, reason in _WEAK_MARKERS.items():
            if marker in text:
                return reason
    return None
