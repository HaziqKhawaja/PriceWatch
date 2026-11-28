import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import requests
import responses
from sqlalchemy import func, select

from app.models import PriceSnapshot, Product, Retailer, User, Watch
from app.services.auth import create_access_token, create_user

HTML = Path(__file__).resolve().parent.parent / "fixtures" / "html"
URL = "http://shopalpha.mock:8080/items/1001"
GG_URL = "http://gammagoods.mock:8080/items/1003"


def html(name: str) -> str:
    return (HTML / name).read_text()


@pytest.fixture(autouse=True)
def mock_http():
    from app.services.robots import robots_cache

    robots_cache.clear()
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        # No robots.txt on the mock hosts: everything is allowed.
        rsps.get(re.compile(r"http://[a-z]+\.mock:8080/robots\.txt"), status=404)
        yield rsps
    robots_cache.clear()


def page_calls(rsps):
    return [c for c in rsps.calls if not c.request.url.endswith("/robots.txt")]


@pytest.fixture
def second_headers(db_session):
    other = create_user(db_session, "other@example.com", "other-password")
    return {"Authorization": f"Bearer {create_access_token(other)}"}


def add(client, headers, url=URL):
    return client.post("/api/v1/products", json={"url": url}, headers=headers)


def test_create_product(client, auth_headers, seed_retailers, mock_http, db_session):
    mock_http.get(URL, content_type="text/html", body=html("shopalpha_in_stock.html"))
    resp = add(client, auth_headers)
    assert resp.status_code == 201
    body = resp.json()
    assert body["url"] == URL
    assert body["title"] == "Acme Noise-Cancelling Headphones"
    assert body["external_id"] == "SA-1001"
    assert body["current_price"] == "129.99"
    assert body["currency"] == "USD"
    assert body["in_stock"] is True
    assert body["last_scraped_at"] is not None
    assert body["retailer"]["domain"] == "shopalpha.mock"
    assert body["retailer"]["name"] == "ShopAlpha"
    assert body["watch"]["target_price"] is None
    assert body["watch"]["notify_on_restock"] is False
    assert body["watch"]["active"] is True
    assert db_session.scalar(select(func.count()).select_from(PriceSnapshot)) == 1
    snap = db_session.scalars(select(PriceSnapshot)).one()
    assert snap.price == Decimal("129.99")
    assert snap.product_id == body["id"]


def test_url_is_normalized(client, auth_headers, seed_retailers, mock_http):
    mock_http.get(URL, content_type="text/html", body=html("shopalpha_in_stock.html"))
    resp = add(client, auth_headers, "HTTP://ShopAlpha.mock:8080/items/1001/#x")
    assert resp.status_code == 201
    assert resp.json()["url"] == URL
    assert add(client, auth_headers, URL).status_code == 200
    assert len(page_calls(mock_http)) == 1


def test_second_user_reuses_product(
    client, auth_headers, second_headers, seed_retailers, mock_http, db_session
):
    mock_http.get(URL, content_type="text/html", body=html("shopalpha_in_stock.html"))
    first = add(client, auth_headers)
    second = add(client, second_headers)
    assert second.status_code == 200
    assert len(page_calls(mock_http)) == 1
    assert second.json()["id"] == first.json()["id"]
    assert second.json()["watch"]["id"] != first.json()["watch"]["id"]
    assert db_session.scalar(select(func.count()).select_from(Watch)) == 2
    assert db_session.scalar(select(func.count()).select_from(PriceSnapshot)) == 1


def test_same_user_repost_returns_same_watch(client, auth_headers, seed_retailers, mock_http):
    mock_http.get(URL, content_type="text/html", body=html("shopalpha_in_stock.html"))
    first = add(client, auth_headers)
    again = add(client, auth_headers)
    assert again.status_code == 200
    assert again.json()["watch"]["id"] == first.json()["watch"]["id"]
    assert len(page_calls(mock_http)) == 1


def test_other_scrapers(client, auth_headers, seed_retailers, mock_http):
    mock_http.get(GG_URL, content_type="text/html", body=html("gammagoods_out_of_stock.html"))
    body = add(client, auth_headers, GG_URL).json()
    assert body["current_price"] == "1129.99"
    assert body["in_stock"] is False


GENERIC_URL = "https://shop.example.com/p/widget"


def product_page(availability: str | None = "InStock", price: str | None = "19.99") -> str:
    offer = {"@type": "Offer", "priceCurrency": "USD"}
    if price is not None:
        offer["price"] = price
    if availability:
        offer["availability"] = f"https://schema.org/{availability}"
    data = {"@context": "https://schema.org", "@type": "Product", "name": "Widget", "sku": "W-1"}
    data["offers"] = offer
    import json

    return (
        f'<html><head><script type="application/ld+json">{json.dumps(data)}</script></head></html>'
    )


def detail(resp):
    body = resp.json()["detail"]
    assert set(body) == {"code", "message"}
    return body


def test_unknown_domain_creates_retailer(client, auth_headers, mock_http, db_session):
    mock_http.get("https://shop.example.com/robots.txt", status=404)
    mock_http.get(GENERIC_URL, content_type="text/html", body=product_page(None))
    resp = add(client, auth_headers, GENERIC_URL)
    assert resp.status_code == 201
    body = resp.json()
    assert body["in_stock"] is None
    assert body["current_price"] == "19.99"
    assert body["scrape_status"] == "ok"
    assert body["scrape_error_code"] is None and body["scrape_error"] is None
    assert body["next_scrape_at"] is not None
    assert body["retailer"]["name"] == body["retailer"]["domain"] == "shop.example.com"
    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "shop.example.com"))
    assert (retailer.scraper_key, retailer.rate_limit_seconds, retailer.active) == (
        "generic",
        5,
        True,
    )
    snap = db_session.scalars(select(PriceSnapshot)).one()
    assert snap.in_stock is None
    # A second product on the same domain reuses the retailer (www. is stripped).
    other = "https://www.shop.example.com/p/gadget"
    mock_http.get("https://www.shop.example.com/robots.txt", status=404)
    mock_http.get(other, content_type="text/html", body=product_page("OutOfStock"))
    second = add(client, auth_headers, other)
    assert second.status_code == 201
    assert second.json()["retailer"]["id"] == body["retailer"]["id"]
    assert second.json()["in_stock"] is False
    assert (
        db_session.scalar(
            select(func.count()).select_from(Retailer).where(Retailer.domain == "shop.example.com")
        )
        == 1
    )


def test_failed_detection_creates_no_retailer(client, auth_headers, mock_http, db_session):
    mock_http.get("https://shop.example.com/robots.txt", status=404)
    mock_http.get(GENERIC_URL, content_type="text/html", body="<html><body>hi</body></html>")
    resp = add(client, auth_headers, GENERIC_URL)
    assert resp.status_code == 400
    assert detail(resp)["code"] == "no_product_data"
    assert db_session.scalar(select(func.count()).select_from(Retailer)) == 0
    assert db_session.scalar(select(func.count()).select_from(Product)) == 0


def test_no_price_and_unsupported_currency(client, auth_headers, mock_http):
    mock_http.get("https://shop.example.com/robots.txt", status=404)
    mock_http.get(GENERIC_URL, content_type="text/html", body=product_page("InStock", None))
    resp = add(client, auth_headers, GENERIC_URL)
    assert (resp.status_code, detail(resp)["code"]) == (400, "no_price")
    mock_http.replace(
        "GET",
        GENERIC_URL,
        content_type="text/html",
        body=product_page().replace("USD", "EUR"),
    )
    resp = add(client, auth_headers, GENERIC_URL)
    assert (resp.status_code, detail(resp)["code"]) == (400, "unsupported_currency")


def test_tracking_params_stripped(client, auth_headers, seed_retailers, mock_http):
    mock_http.get(URL, content_type="text/html", body=html("shopalpha_in_stock.html"))
    first = add(client, auth_headers, URL + "?utm_source=x&fbclid=1&keep=2&ref=z")
    assert first.status_code == 201
    assert first.json()["url"] == URL + "?keep=2"
    assert add(client, auth_headers, URL + "?keep=2&gclid=9").status_code == 200


@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("ftp://shopalpha.mock/x", "invalid_url"),
        ("not-a-url", "invalid_url"),
        ("", "invalid_url"),
        ("http://user:pw@shopalpha.mock/x", "invalid_url"),
        ("http://localhost/x", "unsafe_url"),
        ("http://10.0.0.5/x", "unsafe_url"),
    ],
)
def test_invalid_and_unsafe_urls(client, auth_headers, seed_retailers, url, code):
    resp = add(client, auth_headers, url)
    assert resp.status_code == 400
    assert detail(resp)["code"] == code
    assert detail(resp)["message"]


def test_amazon_rejected_without_fetching(client, auth_headers, seed_retailers, mock_http):
    resp = add(client, auth_headers, "https://www.amazon.com/dp/B000000000")
    assert resp.status_code == 400
    assert detail(resp)["code"] == "api_key_required"
    assert len(mock_http.calls) == 0


def test_inactive_retailer(client, auth_headers, seed_retailers, db_session):
    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "shopalpha.mock"))
    retailer.active = False
    db_session.commit()
    resp = add(client, auth_headers)
    assert resp.status_code == 400
    assert detail(resp) == {"code": "unsupported_retailer", "message": "ShopAlpha is disabled."}


def test_blocked_sets_cooldown_then_rejects(
    client, auth_headers, seed_retailers, mock_http, db_session
):
    mock_http.get(URL, status=403)
    resp = add(client, auth_headers)
    assert (resp.status_code, detail(resp)["code"]) == (502, "blocked")
    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "shopalpha.mock"))
    db_session.refresh(retailer)
    assert retailer.blocked_until is not None and retailer.block_reason
    calls = len(page_calls(mock_http))
    again = add(client, auth_headers, URL + "?other=1")
    assert (again.status_code, detail(again)["code"]) == (502, "blocked")
    assert "retry after" in detail(again)["message"]
    assert len(page_calls(mock_http)) == calls  # no request during the cooldown


def test_existing_product_reused_during_cooldown(
    client, auth_headers, second_headers, seed_retailers, mock_http, db_session
):
    mock_http.get(URL, content_type="text/html", body=html("shopalpha_in_stock.html"))
    assert add(client, auth_headers).status_code == 201
    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "shopalpha.mock"))
    retailer.blocked_until = datetime.now(UTC) + timedelta(days=1)
    db_session.commit()
    assert add(client, second_headers).status_code == 200


def test_disallowed_by_robots(client, auth_headers, seed_retailers, mock_http):
    mock_http.remove("GET", re.compile(r"http://[a-z]+\.mock:8080/robots\.txt"))
    mock_http.get(
        "http://shopalpha.mock:8080/robots.txt",
        body="User-agent: *\nDisallow: /items\n",
        content_type="text/plain",
    )
    resp = add(client, auth_headers)
    assert (resp.status_code, detail(resp)["code"]) == (400, "disallowed_by_robots")
    assert len(page_calls(mock_http)) == 0


def test_upstream_error_persists_nothing(
    client, auth_headers, seed_retailers, mock_http, db_session
):
    mock_http.get(URL, status=500)
    resp = add(client, auth_headers)
    assert resp.status_code == 502
    assert detail(resp)["code"] == "fetch_failed"
    for model in (Product, PriceSnapshot, Watch):
        assert db_session.scalar(select(func.count()).select_from(model)) == 0


def test_not_found_reports_fetch_failed(client, auth_headers, seed_retailers, mock_http):
    mock_http.get(URL, status=404)
    resp = add(client, auth_headers)
    assert (resp.status_code, detail(resp)["code"]) == (502, "fetch_failed")
    assert detail(resp)["message"] == "The page was not found."


def test_rate_limited_reports_fetch_failed(client, auth_headers, seed_retailers, mock_http):
    mock_http.get(URL, status=429, headers={"Retry-After": "5"})
    resp = add(client, auth_headers)
    assert (resp.status_code, detail(resp)["code"]) == (502, "fetch_failed")
    assert "slow down" in detail(resp)["message"]


def test_network_error_502(client, auth_headers, seed_retailers, mock_http):
    mock_http.get(URL, body=requests.ConnectionError("boom"))
    assert add(client, auth_headers).status_code == 502


def test_parse_failure_is_no_product_data(
    client, auth_headers, seed_retailers, mock_http, db_session
):
    mock_http.get(URL, content_type="text/html", body=html("malformed.html"))
    resp = add(client, auth_headers)
    assert resp.status_code == 400
    assert detail(resp)["code"] == "no_product_data"
    assert db_session.scalar(select(func.count()).select_from(Product)) == 0


def test_product_exposes_scrape_fields(client, auth_headers, seed_retailers, mock_http, db_session):
    mock_http.get(URL, content_type="text/html", body=html("shopalpha_in_stock.html"))
    pid = add(client, auth_headers).json()["id"]
    product = db_session.get(Product, pid)
    product.scrape_status = "blocked"
    product.scrape_error_code = "blocked"
    product.scrape_error = "refused"
    db_session.commit()
    for body in (
        client.get(f"/api/v1/products/{pid}", headers=auth_headers).json(),
        client.get("/api/v1/products", headers=auth_headers).json()["items"][0],
    ):
        assert body["scrape_status"] == "blocked"
        assert body["scrape_error_code"] == "blocked"
        assert body["scrape_error"] == "refused"
        assert body["next_scrape_at"] is not None


def test_requires_auth(client):
    assert client.post("/api/v1/products", json={"url": URL}).status_code == 401
    assert client.get("/api/v1/products").status_code == 401
    assert client.get("/api/v1/products/1").status_code == 401


@pytest.mark.parametrize(
    "payload",
    [{}, {"url": 5}],
)
def test_invalid_payload_422(client, auth_headers, payload):
    resp = client.post("/api/v1/products", json=payload, headers=auth_headers)
    assert resp.status_code == 422


@pytest.fixture
def three_products(client, auth_headers, seed_retailers, mock_http):
    mock_http.get(URL, content_type="text/html", body=html("shopalpha_in_stock.html"))
    mock_http.get(GG_URL, content_type="text/html", body=html("gammagoods_out_of_stock.html"))
    mock_http.get(
        "http://betamart.mock:8080/items/1002",
        content_type="text/html",
        body=html("betamart_product.html"),
    )
    ids = [
        add(client, auth_headers, u).json()["id"]
        for u in (URL, GG_URL, "http://betamart.mock:8080/items/1002")
    ]
    return ids


def test_list_pagination(client, auth_headers, three_products):
    resp = client.get("/api/v1/products", headers=auth_headers)
    body = resp.json()
    assert body["total"] == 3
    assert body["limit"] == 50
    assert body["offset"] == 0
    assert [i["id"] for i in body["items"]] == three_products
    assert "watch" not in body["items"][0]
    page = client.get("/api/v1/products?limit=1&offset=1", headers=auth_headers).json()
    assert page["total"] == 3
    assert [i["id"] for i in page["items"]] == [three_products[1]]


@pytest.mark.parametrize("query", ["limit=0", "limit=201", "offset=-1"])
def test_list_bad_pagination(client, auth_headers, query):
    assert client.get(f"/api/v1/products?{query}", headers=auth_headers).status_code == 422


def test_list_filters(client, auth_headers, three_products, db_session):
    gg = db_session.scalar(select(Retailer).where(Retailer.scraper_key == "gammagoods"))
    by_id = client.get(f"/api/v1/products?retailer={gg.id}", headers=auth_headers).json()
    assert [i["id"] for i in by_id["items"]] == [three_products[1]]
    by_name = client.get("/api/v1/products?retailer=gammaGOODS", headers=auth_headers).json()
    assert by_name["total"] == 1
    assert client.get("/api/v1/products?retailer=nope", headers=auth_headers).json()["total"] == 0
    out = client.get("/api/v1/products?in_stock=false", headers=auth_headers).json()
    assert [i["id"] for i in out["items"]] == [three_products[1]]
    inn = client.get("/api/v1/products?in_stock=true", headers=auth_headers).json()
    assert inn["total"] == 2


def test_detail(client, auth_headers, three_products):
    resp = client.get(f"/api/v1/products/{three_products[0]}", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["current_price"] == "129.99"
    assert body["retailer"]["name"] == "ShopAlpha"
    assert "watch" not in body


def test_detail_404(client, auth_headers):
    resp = client.get("/api/v1/products/99999", headers=auth_headers)
    assert resp.status_code == 404
    assert resp.json() == {"detail": "Product not found"}


def test_unused_user_import():
    assert User


def test_cad_product_keeps_currency(client, auth_headers, mock_http):
    mock_http.get("https://shop.example.com/robots.txt", status=404)
    mock_http.get(
        GENERIC_URL,
        content_type="text/html",
        body=product_page().replace("USD", "CAD"),
    )
    resp = add(client, auth_headers, GENERIC_URL)
    assert resp.status_code == 201
    assert resp.json()["currency"] == "CAD"
    watches = client.get("/api/v1/watches", headers=auth_headers).json()
    assert watches["items"][0]["product"]["currency"] == "CAD"


@pytest.mark.parametrize(
    ("url", "expected"),
    [("https://shop.example.ca/p/widget", "CAD"), ("https://shop.example.com/p/widget", "USD")],
)
def test_unspecified_dollars_resolved_by_domain(client, auth_headers, mock_http, url, expected):
    host = url.split("/")[2]
    mock_http.get(f"https://{host}/robots.txt", status=404)
    body = product_page(price="$19.99").replace('"priceCurrency": "USD", ', "")
    mock_http.get(url, content_type="text/html", body=body)
    resp = add(client, auth_headers, url)
    assert resp.status_code == 201
    assert resp.json()["currency"] == expected


def test_unsupported_currency_message(client, auth_headers, mock_http):
    mock_http.get("https://shop.example.com/robots.txt", status=404)
    mock_http.get(GENERIC_URL, content_type="text/html", body=product_page().replace("USD", "EUR"))
    resp = add(client, auth_headers, GENERIC_URL)
    assert detail(resp)["message"] == "Only prices in USD or CAD are supported."
