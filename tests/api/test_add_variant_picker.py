"""POST /products offers the variants of a multi-price Shopify product (SPEC 20.9)."""

import re
from pathlib import Path

import pytest
import responses
from sqlalchemy import select

from app.models import Product, Retailer
from app.services.variants import variants_cache
from tests.unit.scraper_support import real_html

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
HOST = "store.example"
PAGE = f"http://{HOST}/products/hoodie"
JS = f"{PAGE}.js"


def js_body() -> str:
    return (FIXTURES / "json" / "shopify_different_price_variants.json").read_text()


@pytest.fixture(autouse=True)
def mock_http():
    from app.services.robots import robots_cache

    robots_cache.clear()
    variants_cache.clear()
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        rsps.get(re.compile(r"http://[a-z.]+(:8080)?/robots\.txt"), status=404)
        rsps.get(JS, body=js_body(), content_type="text/javascript; charset=utf-8")
        yield rsps
    robots_cache.clear()
    variants_cache.clear()


def add(client, headers, url):
    return client.post("/api/v1/products", json={"url": url}, headers=headers)


def check_picker(resp):
    assert resp.status_code == 400
    detail = resp.json()["detail"]
    assert detail["code"] == "variant_required"
    assert detail["message"] == "This product has several variants. Pick one to add it."
    choices = detail["variants"]
    assert choices["title"] == "Hoodie"
    assert choices["currency"] == "USD"
    assert choices["variants"]
    for v in choices["variants"]:
        assert v["url"] == f"{PAGE}?variant={v['id']}"
    return choices


def test_known_retailer_returns_variants_and_variant_url_adds(
    client, auth_headers, db_session, mock_http
):
    db_session.add(Retailer(name="Store", domain=HOST, scraper_key="shopify", rate_limit_seconds=1))
    db_session.flush()
    choices = check_picker(add(client, auth_headers, PAGE))
    assert db_session.scalars(select(Product)).all() == []
    resp = add(client, auth_headers, choices["variants"][0]["url"])
    assert resp.status_code == 201
    assert resp.json()["title"].startswith("Hoodie")


def test_new_domain_detect_returns_variants(client, auth_headers, db_session, mock_http):
    mock_http.get(PAGE, body="x", content_type="text/html", headers={"X-ShopId": "1"})
    choices = check_picker(add(client, auth_headers, PAGE))
    assert db_session.scalar(select(Retailer).where(Retailer.domain == HOST)) is None
    assert add(client, auth_headers, choices["variants"][1]["url"]).status_code == 201


def test_unknown_variant_also_returns_variants(client, auth_headers, db_session, mock_http):
    url = f"{PAGE}?variant=999"
    mock_http.get(url, body="x", content_type="text/html", headers={"X-ShopId": "1"})
    check_picker(add(client, auth_headers, url))


def test_failed_add_primes_the_variants_cache(client, auth_headers, mock_http):
    mock_http.get(PAGE, body="x", content_type="text/html", headers={"X-ShopId": "1"})
    check_picker(add(client, auth_headers, PAGE))
    cached = variants_cache.get(f"http://{HOST}/products/hoodie")
    assert cached is not None and cached.title == "Hoodie"


def test_generic_store_variant_required_has_no_variants(client, auth_headers, mock_http):
    url = "https://shop.example.com/p/hoodie"
    mock_http.get("https://shop.example.com/robots.txt", status=404)
    mock_http.get(
        url,
        body=real_html("generic_multiple_variants.html"),
        content_type="text/html",
    )
    resp = add(client, auth_headers, url)
    assert resp.status_code == 400
    detail = resp.json()["detail"]
    assert detail["code"] == "variant_required"
    assert "variants" not in detail
