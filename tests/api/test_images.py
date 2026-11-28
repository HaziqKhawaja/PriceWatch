from datetime import UTC, datetime

import pytest
import responses

from app.models import Product, Retailer, Watch
from app.services import images
from app.services.tokens import create_image_token

IMG = "http://img.example/a.png"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


@pytest.fixture(autouse=True)
def _clear_cache():
    images.image_cache.clear()
    yield
    images.image_cache.clear()


@responses.activate
def test_proxy_serves_image_publicly_with_security_headers(client):
    responses.get(IMG, body=PNG, content_type="image/png")
    resp = client.get(f"/api/v1/images/{create_image_token(IMG)}")  # no auth, no CSRF
    assert resp.status_code == 200
    assert resp.content == PNG
    assert resp.headers["content-type"] == "image/png"
    assert resp.headers["cache-control"] == "public, max-age=86400, immutable"
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["content-security-policy"] == "default-src 'none'; sandbox"
    assert resp.headers["content-disposition"] == "inline"


def test_bad_token_is_404(client):
    assert client.get("/api/v1/images/not-a-token").status_code == 404


@responses.activate
def test_upstream_failures_are_502_with_empty_body(client):
    responses.get(IMG, body=b"<svg/>", content_type="image/svg+xml")
    resp = client.get(f"/api/v1/images/{create_image_token(IMG)}")
    assert (resp.status_code, resp.content) == (502, b"")
    responses.replace(responses.GET, IMG, status=500)
    assert client.get(f"/api/v1/images/{create_image_token(IMG)}").status_code == 502


def test_private_target_is_502(client):
    token = create_image_token("http://127.0.0.1/a.png")
    resp = client.get(f"/api/v1/images/{token}")
    assert (resp.status_code, resp.content) == (502, b"")


def seed(db, image_url):
    retailer = Retailer(name="S", domain="shopalpha.mock", scraper_key="shopalpha", active=True)
    db.add(retailer)
    db.flush()
    product = Product(
        retailer_id=retailer.id,
        url="http://shopalpha.mock:8080/items/1",
        title="T",
        image_url=image_url,
        last_scraped_at=datetime.now(UTC),
    )
    db.add(product)
    db.flush()
    return product


def check(value, expected_raw):
    if expected_raw is None:
        assert value is None
    else:
        assert value.startswith("/api/v1/images/")
        assert expected_raw not in value


@pytest.mark.parametrize("raw", [IMG, None])
def test_payloads_include_image_url(client, auth_headers, db_session, user, raw):
    product = seed(db_session, raw)
    watch = Watch(user_id=user.id, product_id=product.id)
    db_session.add(watch)
    db_session.flush()

    listing = client.get("/api/v1/products", headers=auth_headers).json()
    check(listing["items"][0]["image_url"], raw)
    detail = client.get(f"/api/v1/products/{product.id}", headers=auth_headers).json()
    check(detail["image_url"], raw)
    watches = client.get("/api/v1/watches", headers=auth_headers).json()
    check(watches["items"][0]["product"]["image_url"], raw)
    summary = client.get("/api/v1/watches/summary", headers=auth_headers).json()
    check(summary["items"][0]["product"]["image_url"], raw)
    patched = client.patch(f"/api/v1/watches/{watch.id}", json={}, headers=auth_headers).json()
    check(patched["product"]["image_url"], raw)


@responses.activate
def test_add_product_returns_image_path(client, auth_headers, seed_retailers):
    import json
    import re

    ld = {
        "@type": "Product",
        "name": "T",
        "image": "http://shopalpha.mock:8080/images/1001.png",
        "offers": {
            "price": "5.00",
            "priceCurrency": "USD",
            "availability": "https://schema.org/InStock",
        },
    }
    html = f'<script type="application/ld+json">{json.dumps(ld)}</script>'
    responses.get(re.compile(r".*/robots\.txt"), status=404)
    responses.get("http://shopalpha.mock:8080/items/1001", body=html, content_type="text/html")
    payload = {"url": "http://shopalpha.mock:8080/items/1001"}
    resp = client.post("/api/v1/products", json=payload, headers=auth_headers)
    assert resp.status_code == 201
    check(resp.json()["image_url"], "shopalpha.mock")
