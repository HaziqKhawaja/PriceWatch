from pathlib import Path

import pytest

from app.scrapers.blockwall import INSPECT_BYTES, detect_block

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "html"


def load(name: str) -> str:
    return (FIXTURES / name).read_text()


@pytest.mark.parametrize("status", [401, 403])
def test_auth_statuses_block(status):
    assert detect_block(status, {}, "") == f"HTTP {status}"


def test_cf_mitigated_header():
    assert detect_block(200, {"cf-mitigated": "challenge"}, "") == "Cloudflare challenge"


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("blockwall_amazon.html", "Amazon robot check"),
        ("blockwall_cloudflare.html", "Cloudflare challenge"),
        ("blockwall_akamai.html", "Akamai access denied"),
        ("blockwall_perimeterx.html", "PerimeterX challenge"),
        ("blockwall_recaptcha.html", "CAPTCHA challenge"),
    ],
)
@pytest.mark.parametrize("status", [200, 503])
def test_challenge_pages(name, reason, status):
    assert detect_block(status, {}, load(name)) == reason


def test_product_page_with_recaptcha_is_not_blocked():
    assert detect_block(200, {}, load("blockwall_product_with_recaptcha.html")) is None


def test_product_microdata_suppresses_weak_markers():
    body = '<div itemtype="https://schema.org/Product"></div><div class="h-captcha"></div>'
    assert detect_block(200, {}, body) is None


def test_strong_marker_wins_even_with_product_data():
    body = '"@type":"Product" <div id="px-captcha"></div>'
    assert detect_block(200, {}, body) == "PerimeterX challenge"


def test_cloudflare_script_on_real_product_page_is_not_blocked():
    body = '{"@type": "Product"} <script src="/cdn-cgi/challenge-platform/scripts/jsd/main.js">'
    assert detect_block(200, {}, body) is None


def test_access_denied_alone_is_not_akamai():
    assert detect_block(200, {}, "<h1>Access Denied</h1> for this admin page") is None


def test_clean_page_and_case_insensitivity():
    assert detect_block(200, {}, "<html>hello</html>") is None
    assert detect_block(200, {}, "ROBOT CHECK") == "Amazon robot check"


def test_only_first_200kb_inspected():
    assert detect_block(200, {}, "x" * INSPECT_BYTES + "px-captcha") is None
    assert detect_block(200, {}, "x" * (INSPECT_BYTES - 10) + "px-captcha") is not None


def test_robot_check_phrase_on_product_page_is_not_a_block():
    body = '<script type="application/ld+json">{"@type": "Product"}</script><p>Robot check kit</p>'
    assert detect_block(200, {}, body) is None


def test_large_product_page_with_captcha_scripts_early_is_not_blocked():
    # Real Shopify pages are 1MB+ with review/newsletter CAPTCHAs near the top and the
    # JSON-LD far below the inspected prefix.
    body = '<div class="g-recaptcha h-captcha"></div>' + "x" * 300_000
    body += '<script type="application/ld+json">{"@type": "Product"}</script>'
    assert detect_block(200, {}, body) is None


def test_weak_markers_ignored_on_large_pages_without_product_data():
    body = '<div class="g-recaptcha"></div>' + "x" * 200_000
    assert detect_block(200, {}, body) is None


def test_product_group_counts_as_product_data():
    body = '<div class="h-captcha"></div><script>{"@type": "ProductGroup"}</script>'
    assert detect_block(200, {}, body) is None
