import json
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import responses
from sqlalchemy import func, select

from app.config import get_settings
from app.models import PriceSnapshot, Product, Retailer, Watch
from app.services import discovery as service
from app.services.auth import create_access_token, create_user
from app.services.tokens import create_image_token

HTML = Path(__file__).resolve().parent.parent / "fixtures" / "html"
SHOP = "https://shop.example"
IMG_PREFIX = "/api/v1/images/"


@pytest.fixture
def mock_http():
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        yield rsps


def robots(rsps, host=SHOP, body=None, status=404):
    rsps.get(f"{host}/robots.txt", body=body or "", status=status if body is None else 200)


def page(rsps, url, body, content_type="text/html", **kwargs):
    rsps.get(url, body=body, content_type=content_type, **kwargs)


def shopify_home(extra=""):
    return f'<html><head><link href="https://cdn.shopify.com/s.css">{extra}</head></html>'


def ld(data):
    return f'<script type="application/ld+json">{json.dumps(data)}</script>'


def product_page(name="Widget", price="19.99", currency="USD"):
    return (
        "<html><head>"
        + ld(
            {
                "@type": "Product",
                "name": name,
                "image": "https://cdn.example/w.png",
                "offers": {
                    "@type": "Offer",
                    "price": price,
                    "priceCurrency": currency,
                    "availability": "https://schema.org/InStock",
                },
            }
        )
        + "</head></html>"
    )


def shopify_products():
    return {
        "products": [
            {
                "title": "Mug",
                "handle": "mug",
                "variants": [{"id": 11, "title": "Default", "price": "12.00", "available": True}],
                "images": [{"src": "https://cdn.shopify.com/mug.png"}],
            },
            {
                "title": "Jacket",
                "handle": "jacket",
                "variants": [
                    {"id": 21, "title": "S", "price": "80.00", "available": True},
                    {"id": 22, "title": "XL", "price": "95.00", "available": False},
                ],
                "images": [],
            },
        ]
    }


def setup_shopify(rsps, collection=None):
    robots(rsps)
    page(rsps, f"{SHOP}{collection or ''}", shopify_home())
    path = f"/collections/{collection.rsplit('/', 1)[-1]}" if collection else ""
    page(
        rsps,
        f"{SHOP}{path}/products.json?limit=60",
        json.dumps(shopify_products()),
        "application/json",
    )


def run(client, headers, url=SHOP):
    return client.post("/api/v1/discover", json={"url": url}, headers=headers)


def add(client, headers, discovery_id, *items):
    body = {"items": [{"key": k, "variant_id": v} for k, v in items]}
    return client.post(f"/api/v1/discover/{discovery_id}/add", json=body, headers=headers)


def error(resp):
    return resp.json()["detail"]["code"]


@pytest.fixture
def second_headers(db_session):
    other = create_user(db_session, "other@example.com", "other-password")
    return {"Authorization": f"Bearer {create_access_token(other)}"}


@pytest.fixture
def env(monkeypatch):
    def set_env(**values):
        for key, value in values.items():
            monkeypatch.setenv(key, str(value))
        get_settings.cache_clear()

    yield set_env
    monkeypatch.undo()
    get_settings.cache_clear()


# --- layers ------------------------------------------------------------------------------


def test_shopify_layer(client, auth_headers, mock_http):
    setup_shopify(mock_http)
    resp = run(client, auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["strategy"] == "shopify"
    assert body["domain"] == "shop.example"
    assert body["source_url"] == SHOP
    assert body["total_found"] == 2 and body["truncated"] is False
    assert datetime.fromisoformat(body["expires_at"]) > datetime.now(UTC)
    mug, jacket = body["items"]
    assert mug["key"] == "i0"
    assert mug["url"] == f"{SHOP}/products/mug"
    assert (mug["price"], mug["price_max"], mug["currency"]) == ("12.00", None, "USD")
    assert mug["variants"] is None and mug["in_stock"] is True
    assert mug["image_url"].startswith(IMG_PREFIX)
    assert (mug["watching"], mug["product_id"]) == (False, None)
    assert (jacket["price"], jacket["price_max"]) == ("80.00", "95.00")
    assert jacket["image_url"] is None
    assert [(v["id"], v["price"], v["in_stock"]) for v in jacket["variants"]] == [
        ("21", "80.00", True),
        ("22", "95.00", False),
    ]
    # The signed image path decodes back to the retailer's URL only server-side.
    assert mug["image_url"] == IMG_PREFIX + create_image_token("https://cdn.shopify.com/mug.png")


def test_shopify_collection_uses_collection_feed(client, auth_headers, mock_http):
    setup_shopify(mock_http, "/collections/sale")
    resp = run(client, auth_headers, f"{SHOP}/collections/sale?utm_source=x")
    assert resp.status_code == 200
    assert resp.json()["source_url"] == f"{SHOP}/collections/sale"
    assert resp.json()["strategy"] == "shopify"


def test_shopify_currency_comes_from_the_page(client, auth_headers, mock_http):
    robots(mock_http)
    meta = '<meta property="og:price:currency" content="CAD">'
    page(mock_http, SHOP, shopify_home(meta))
    page(
        mock_http,
        f"{SHOP}/products.json?limit=60",
        json.dumps(shopify_products()),
        "application/json",
    )
    assert {i["currency"] for i in run(client, auth_headers).json()["items"]} == {"CAD"}


def test_structured_data_layer_with_full_products(client, auth_headers, mock_http):
    robots(mock_http)
    items = [
        {
            "@type": "ListItem",
            "item": {
                "@type": "Product",
                "name": f"Item {n}",
                "url": f"/products/{n}?utm_campaign=x",
                "image": f"/img/{n}.png",
                "offers": {"@type": "Offer", "price": f"{n}.50", "priceCurrency": "USD"},
            },
        }
        for n in (1, 2)
    ]
    items.append(
        {"@type": "ListItem", "item": {"@type": "Product", "name": "Dup", "url": "/products/1"}}
    )
    page(
        mock_http,
        f"{SHOP}/shop",
        "<html><head>" + ld({"@type": "ItemList", "itemListElement": items}) + "</head></html>",
    )
    resp = run(client, auth_headers, f"{SHOP}/shop")
    body = resp.json()
    assert body["strategy"] == "structured_data"
    assert [(i["url"], i["price"]) for i in body["items"]] == [
        (f"{SHOP}/products/1", "1.50"),
        (f"{SHOP}/products/2", "2.50"),
    ]
    assert body["items"][0]["image_url"] is not None
    # No enrichment: only robots.txt and the page itself were fetched.
    assert len(mock_http.calls) == 2


def test_url_only_item_list_is_enriched_on_a_new_domain(client, auth_headers, mock_http):
    robots(mock_http)
    elements = [{"@type": "ListItem", "url": f"/products/{n}"} for n in (1, 2, 3)]
    listing = (
        "<html><head>" + ld({"@type": "ItemList", "itemListElement": elements}) + "</head></html>"
    )
    page(mock_http, f"{SHOP}/shop", listing)
    page(mock_http, f"{SHOP}/products/1", product_page("One", "10.00"))
    page(mock_http, f"{SHOP}/products/2", "<html>no data</html>")  # skipped
    page(mock_http, f"{SHOP}/products/3", product_page("Three", "30.00"))
    body = run(client, auth_headers, f"{SHOP}/shop").json()
    assert body["strategy"] == "structured_data"
    assert [(i["title"], i["price"]) for i in body["items"]] == [
        ("One", "10.00"),
        ("Three", "30.00"),
    ]
    assert body["total_found"] == 3 and body["truncated"] is True
    assert body["items"][0]["image_url"] is not None


def test_url_only_item_list_uses_known_retailer_scraper(
    client, auth_headers, seed_retailers, mock_http
):
    host = "http://betamart.mock:8080"
    robots(mock_http, host)
    elements = [{"@type": "ListItem", "url": f"{host}/items/{n}"} for n in (1001, 1002)]
    listing = (
        "<html><head>" + ld({"@type": "ItemList", "itemListElement": elements}) + "</head></html>"
    )
    page(mock_http, f"{host}/catalog", listing)
    for n in (1001, 1002):
        page(mock_http, f"{host}/items/{n}", (HTML / "betamart_product.html").read_text())
    body = run(client, auth_headers, f"{host}/catalog").json()
    assert body["strategy"] == "structured_data"
    assert [i["title"] for i in body["items"]] == ["Zenith Mechanical Keyboard"] * 2


def test_sitemap_layer_via_robots_sitemap_line(client, auth_headers, mock_http):
    robots(mock_http, body=f"User-agent: *\nDisallow: /private/\nSitemap: {SHOP}/maps/main.xml\n")
    page(mock_http, SHOP, "<html><body>plain homepage</body></html>")
    urls = [
        f"{SHOP}/about",
        f"{SHOP}/products/a",
        f"{SHOP}/products/b",
        "https://cdn.example/products/z",
    ]
    xml = "".join(f"<url><loc>{u}</loc></url>" for u in urls)
    page(mock_http, f"{SHOP}/maps/main.xml", f"<urlset>{xml}</urlset>", "application/xml")
    page(mock_http, f"{SHOP}/products/a", product_page("A", "1.00"))
    page(mock_http, f"{SHOP}/products/b", product_page("B", "2.00"))
    body = run(client, auth_headers).json()
    assert body["strategy"] == "sitemap"
    assert [i["title"] for i in body["items"]] == ["A", "B"]
    assert body["total_found"] == 2 and body["truncated"] is False


def test_sitemap_index_prefers_product_children_and_skips_gz(client, auth_headers, mock_http):
    robots(mock_http)
    page(mock_http, SHOP, "<html></html>")
    index = (
        f"<sitemapindex><sitemap><loc>{SHOP}/pages.xml</loc></sitemap>"
        f"<sitemap><loc>{SHOP}/sitemap_products_1.xml.gz</loc></sitemap>"
        f"<sitemap><loc>{SHOP}/sitemap_products_2.xml</loc></sitemap></sitemapindex>"
    )
    page(mock_http, f"{SHOP}/sitemap.xml", index, "text/xml")
    page(
        mock_http,
        f"{SHOP}/sitemap_products_2.xml",
        f"<urlset><url><loc>{SHOP}/products/a</loc></url></urlset>",
        "text/xml",
    )
    page(mock_http, f"{SHOP}/products/a", product_page("A", "1.00"))
    body = run(client, auth_headers).json()
    assert body["strategy"] == "sitemap"
    assert [i["title"] for i in body["items"]] == ["A"]
    fetched = [c.request.url for c in mock_http.calls]
    assert f"{SHOP}/pages.xml" not in fetched
    assert f"{SHOP}/sitemap_products_1.xml.gz" not in fetched


def test_layer_order_shopify_before_structured_data(client, auth_headers, mock_http):
    robots(mock_http)
    data = ld(
        {"@type": "Product", "name": "Other", "url": "/products/other", "offers": {"price": "1"}}
    )
    page(mock_http, SHOP, shopify_home(data))
    page(
        mock_http,
        f"{SHOP}/products.json?limit=60",
        json.dumps(shopify_products()),
        "application/json",
    )
    assert run(client, auth_headers).json()["strategy"] == "shopify"


def test_falls_through_empty_layers(client, auth_headers, mock_http):
    robots(mock_http)
    page(mock_http, SHOP, shopify_home())  # Shopify marker, but products.json is empty
    page(mock_http, f"{SHOP}/products.json?limit=60", '{"products": []}', "application/json")
    page(mock_http, f"{SHOP}/sitemap.xml", "nope", "application/xml")
    body = run(client, auth_headers).json()
    assert body["strategy"] is None and body["items"] == []
    assert body["total_found"] == 0 and body["truncated"] is False


def test_later_layer_failures_are_skipped(client, auth_headers, mock_http):
    robots(mock_http)
    page(mock_http, SHOP, shopify_home())
    page(mock_http, f"{SHOP}/products.json?limit=60", "", status=500)
    page(mock_http, f"{SHOP}/sitemap.xml", "", status=404)
    resp = run(client, auth_headers)
    assert resp.status_code == 200 and resp.json()["items"] == []


def test_foreign_currencies_are_dropped_and_reported(client, auth_headers, mock_http):
    robots(mock_http)
    euro = {
        "@type": "Product",
        "name": "Euro",
        "url": "/products/e",
        "offers": {"price": "5", "priceCurrency": "EUR"},
    }
    page(mock_http, SHOP, "<html><head>" + ld(euro) + "</head></html>")
    page(mock_http, f"{SHOP}/sitemap.xml", "", status=404)
    resp = run(client, auth_headers)
    assert resp.status_code == 400 and error(resp) == "unsupported_currency"


def test_mixed_currencies_keep_the_supported_ones(client, auth_headers, mock_http):
    robots(mock_http)
    nodes = [
        {
            "@type": "Product",
            "name": n,
            "url": f"/products/{n}",
            "offers": {"price": "5", "priceCurrency": c},
        }
        for n, c in (("usd", "USD"), ("eur", "EUR"), ("cad", "CAD"))
    ]
    page(mock_http, SHOP, "<html><head>" + ld(nodes) + "</head></html>")
    body = run(client, auth_headers).json()
    assert [(i["title"], i["currency"]) for i in body["items"]] == [("usd", "USD"), ("cad", "CAD")]
    assert body["total_found"] == 2


def test_cap_truncates_and_keeps_total(client, auth_headers, mock_http, env):
    env(DISCOVERY_MAX_ITEMS=2)
    robots(mock_http)
    nodes = [
        {
            "@type": "Product",
            "name": f"P{n}",
            "url": f"/products/{n}",
            "offers": {"price": "5", "priceCurrency": "USD"},
        }
        for n in range(5)
    ]
    page(mock_http, SHOP, "<html><head>" + ld(nodes) + "</head></html>")
    body = run(client, auth_headers).json()
    assert [i["key"] for i in body["items"]] == ["i0", "i1"]
    assert body["total_found"] == 5 and body["truncated"] is True


def test_null_price_items_are_kept(client, auth_headers, mock_http):
    robots(mock_http)
    node = {"@type": "Product", "name": "Ask us", "url": "/products/ask"}
    page(mock_http, SHOP, "<html><head>" + ld(node) + "</head></html>")
    [item] = run(client, auth_headers).json()["items"]
    assert item["price"] is None and item["currency"] == "USD"


def test_offsite_candidates_are_dropped(client, auth_headers, mock_http):
    robots(mock_http)
    nodes = [
        {
            "@type": "Product",
            "name": "On",
            "url": "/products/on",
            "offers": {"price": "5", "priceCurrency": "USD"},
        },
        {
            "@type": "Product",
            "name": "Off",
            "url": "https://elsewhere.example/p/x",
            "offers": {"price": "5", "priceCurrency": "USD"},
        },
    ]
    page(mock_http, SHOP, "<html><head>" + ld(nodes) + "</head></html>")
    assert [i["title"] for i in run(client, auth_headers).json()["items"]] == ["On"]


# --- preflight and errors ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("ftp://shop.example/x", "invalid_url"),
        ("not a url", "invalid_url"),
        ("http://localhost/x", "unsafe_url"),
        ("https://amazon.com/s?k=x", "api_key_required"),
        ("https://www.bestbuy.com/site/searchpage.jsp", "unsupported_retailer"),
    ],
)
def test_preflight_errors(client, auth_headers, seed_retailers, mock_http, url, code):
    resp = run(client, auth_headers, url)
    assert resp.status_code == 400
    assert resp.json()["detail"]["code"] == code
    assert resp.json()["detail"]["message"]
    assert len(mock_http.calls) == 0


def test_bestbuy_message(client, auth_headers, seed_retailers):
    detail = run(client, auth_headers, "https://www.bestbuy.com/").json()["detail"]
    assert detail["message"] == "Browsing isn't available for Best Buy; add product URLs directly."


def test_disabled_retailer(client, auth_headers, seed_retailers, db_session, mock_http):
    db_session.scalar(select(Retailer).where(Retailer.domain == "betamart.mock")).active = False
    db_session.flush()
    resp = run(client, auth_headers, "http://betamart.mock:8080/catalog")
    assert resp.status_code == 400 and error(resp) == "unsupported_retailer"


def test_retailer_in_cooldown_is_blocked_before_any_fetch(
    client, auth_headers, seed_retailers, db_session, mock_http
):
    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "betamart.mock"))
    retailer.blocked_until = datetime.now(UTC) + timedelta(days=3)
    db_session.flush()
    resp = run(client, auth_headers, "http://betamart.mock:8080/catalog")
    assert resp.status_code == 502 and error(resp) == "blocked"
    assert len(mock_http.calls) == 0


def test_unknown_scraper_key(client, auth_headers, db_session):
    db_session.add(
        Retailer(
            name="Ghost",
            domain="ghost.example",
            scraper_key="nope",
            active=True,
            rate_limit_seconds=1,
        )
    )
    db_session.flush()
    resp = run(client, auth_headers, "https://ghost.example/")
    assert resp.status_code == 400 and error(resp) == "unsupported_retailer"


def test_robots_disallow_input_page(client, auth_headers, mock_http):
    robots(mock_http, body="User-agent: *\nDisallow: /shop\n")
    resp = run(client, auth_headers, f"{SHOP}/shop")
    assert resp.status_code == 400 and error(resp) == "disallowed_by_robots"


def test_input_page_failure_is_502(client, auth_headers, mock_http):
    robots(mock_http)
    page(mock_http, SHOP, "gone", status=404)
    resp = run(client, auth_headers)
    assert resp.status_code == 502 and error(resp) == "fetch_failed"


def test_input_page_blocked_sets_cooldown(
    client, auth_headers, seed_retailers, db_session, mock_http
):
    host = "http://betamart.mock:8080"
    robots(mock_http, host)
    page(mock_http, f"{host}/catalog", "denied", status=403)
    resp = run(client, auth_headers, f"{host}/catalog")
    assert resp.status_code == 502 and error(resp) == "blocked"
    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "betamart.mock"))
    assert retailer.blocked_until is not None


def test_block_during_later_layer_sets_cooldown_and_stops(
    client, auth_headers, seed_retailers, db_session, mock_http
):
    host = "http://betamart.mock:8080"
    robots(mock_http, host)
    page(mock_http, f"{host}/catalog", "<html></html>")
    page(mock_http, f"{host}/sitemap.xml", "denied", status=403)
    resp = run(client, auth_headers, f"{host}/catalog")
    assert resp.status_code == 200 and resp.json()["items"] == []
    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "betamart.mock"))
    assert retailer.blocked_until is not None


def test_url_too_long_is_422(client, auth_headers):
    resp = run(client, auth_headers, "https://shop.example/" + "a" * 2048)
    assert resp.status_code == 422


def test_requires_auth(client):
    assert client.post("/api/v1/discover", json={"url": SHOP}).status_code == 401
    assert client.post("/api/v1/discover/x/add", json={"items": []}).status_code == 401


# --- cache and rate limit ----------------------------------------------------------------


def test_cache_hit_returns_same_result_without_fetching(client, auth_headers, mock_http):
    setup_shopify(mock_http)
    first = run(client, auth_headers).json()
    calls = len(mock_http.calls)
    again = run(client, auth_headers, SHOP + "/?utm_source=x").json()
    assert again["discovery_id"] == first["discovery_id"]
    assert len(mock_http.calls) == calls


def test_cache_is_per_user(client, auth_headers, second_headers, mock_http):
    setup_shopify(mock_http)
    mine = run(client, auth_headers).json()
    theirs = run(client, second_headers).json()
    assert mine["discovery_id"] != theirs["discovery_id"]


def test_rate_limit_and_cache_hits_do_not_count(client, auth_headers, mock_http, env):
    env(DISCOVERY_RATE_LIMIT_PER_HOUR=2)
    robots(mock_http)
    for n in (1, 2, 3):
        page(mock_http, f"{SHOP}/c{n}", "<html></html>")
    page(mock_http, f"{SHOP}/sitemap.xml", "", status=404)
    assert run(client, auth_headers, f"{SHOP}/c1").status_code == 200
    assert run(client, auth_headers, f"{SHOP}/c1").status_code == 200  # cache hit
    assert run(client, auth_headers, f"{SHOP}/c1").status_code == 200  # cache hit
    assert run(client, auth_headers, f"{SHOP}/c2").status_code == 200
    resp = run(client, auth_headers, f"{SHOP}/c3")
    assert resp.status_code == 429
    assert error(resp) == "rate_limited"
    assert re.fullmatch(
        r"You've browsed a lot of stores recently\. Try again in (\d+) minutes\.",
        resp.json()["detail"]["message"],
    )
    assert 3590 <= int(resp.headers["retry-after"]) <= 3600
    assert run(client, auth_headers, f"{SHOP}/c1").status_code == 200  # still cached


def test_failed_attempts_count_toward_the_limit(client, auth_headers, mock_http, env):
    env(DISCOVERY_RATE_LIMIT_PER_HOUR=1)
    robots(mock_http)
    page(mock_http, f"{SHOP}/a", "gone", status=404)
    assert run(client, auth_headers, f"{SHOP}/a").status_code == 502
    assert run(client, auth_headers, f"{SHOP}/b").status_code == 429


def test_rate_limit_is_per_user(client, auth_headers, second_headers, mock_http, env):
    env(DISCOVERY_RATE_LIMIT_PER_HOUR=1)
    setup_shopify(mock_http)
    assert run(client, auth_headers).status_code == 200
    assert run(client, second_headers).status_code == 200


def test_singular_minute_message():
    exc = service._rate_limited(30)
    assert exc.message == "You've browsed a lot of stores recently. Try again in 1 minute."


# --- bulk add ----------------------------------------------------------------------------


def discovered(client, headers, mock_http):
    setup_shopify(mock_http)
    return run(client, headers).json()


def test_bulk_add_seeds_without_scraping(client, auth_headers, mock_http, db_session):
    body = discovered(client, auth_headers, mock_http)
    calls = len(mock_http.calls)
    resp = add(client, auth_headers, body["discovery_id"], ("i0", None), ("i1", "22"))
    assert resp.status_code == 200
    result = resp.json()
    assert result["failed"] == [] and result["already_watching"] == []
    mug, jacket = result["added"]
    assert result["product_ids"] == {"i0": mug["id"], "i1": jacket["id"]}
    assert len(mock_http.calls) == calls  # no per-product scrapes
    assert mug["url"] == f"{SHOP}/products/mug"
    assert mug["title"] == "Mug" and mug["current_price"] == "12.00"
    assert mug["retailer"]["domain"] == "shop.example"
    assert mug["image_url"].startswith(IMG_PREFIX)
    assert mug["watch"]["target_price"] is None and mug["watch"]["active"] is True
    assert jacket["url"] == f"{SHOP}/products/jacket?variant=22"
    assert jacket["current_price"] == "95.00" and jacket["in_stock"] is False
    assert jacket["external_id"] == "22"
    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "shop.example"))
    assert retailer.scraper_key == "shopify" and retailer.rate_limit_seconds == 5
    products = db_session.scalars(select(Product).order_by(Product.id)).all()
    assert len(products) == 2 and all(p.retailer_id == retailer.id for p in products)
    snaps = db_session.scalars(select(PriceSnapshot)).all()
    assert len(snaps) == 2
    created = datetime.fromisoformat(body["expires_at"]) - timedelta(minutes=15)
    for product in products:
        assert abs(product.last_scraped_at - created) < timedelta(seconds=5)
        assert product.next_scrape_at > datetime.now(UTC)
        assert product.scrape_status == "ok"
    assert products[0].image_url == "https://cdn.shopify.com/mug.png"
    assert db_session.scalar(select(func.count()).select_from(Watch)) == 2


def test_discovery_marks_added_items_as_watching(client, auth_headers, mock_http):
    body = discovered(client, auth_headers, mock_http)
    added = add(client, auth_headers, body["discovery_id"], ("i0", None), ("i1", "21")).json()[
        "added"
    ]
    again = run(client, auth_headers).json()  # cache hit, recomputed
    mug, jacket = again["items"]
    assert (mug["watching"], mug["product_id"]) == (True, added[0]["id"])
    assert (jacket["watching"], jacket["product_id"]) == (True, added[1]["id"])


def test_existing_product_gets_a_watch_and_second_add_is_already_watching(
    client, auth_headers, second_headers, mock_http, db_session
):
    body = discovered(client, auth_headers, mock_http)
    first = add(client, auth_headers, body["discovery_id"], ("i0", None)).json()
    other = run(client, second_headers).json()
    second = add(client, second_headers, other["discovery_id"], ("i0", None)).json()
    assert second["added"][0]["id"] == first["added"][0]["id"]
    assert second["added"][0]["watch"]["id"] != first["added"][0]["watch"]["id"]
    assert db_session.scalar(select(func.count()).select_from(Product)) == 1
    assert db_session.scalar(select(func.count()).select_from(PriceSnapshot)) == 1
    repeat = add(client, auth_headers, body["discovery_id"], ("i0", None)).json()
    assert repeat["added"] == []
    assert repeat["already_watching"][0]["id"] == first["added"][0]["id"]
    assert repeat["product_ids"] == {"i0": first["added"][0]["id"]}
    assert db_session.scalar(select(func.count()).select_from(Watch)) == 2


def test_known_retailer_seed_uses_its_scraper_key(
    client, auth_headers, seed_retailers, mock_http, db_session
):
    host = "http://shopalpha.mock:8080"
    robots(mock_http, host)
    node = {
        "@type": "Product",
        "name": "Alpha",
        "url": f"{host}/items/1001",
        "offers": {"price": "9.99", "priceCurrency": "CAD"},
    }
    page(mock_http, f"{host}/catalog", "<html><head>" + ld(node) + "</head></html>")
    body = run(client, auth_headers, f"{host}/catalog").json()
    result = add(client, auth_headers, body["discovery_id"], ("i0", None)).json()
    assert result["added"][0]["currency"] == "CAD"
    assert result["added"][0]["retailer"]["name"] == "ShopAlpha"
    assert (
        db_session.scalar(
            select(func.count()).select_from(Retailer).where(Retailer.domain == "shopalpha.mock")
        )
        == 1
    )


def test_structured_data_new_retailer_scraper_key(client, auth_headers, mock_http, db_session):
    robots(mock_http)
    node = {
        "@type": "Product",
        "name": "G",
        "url": "/p/g",
        "offers": {"price": "5", "priceCurrency": "USD"},
    }
    page(mock_http, f"{SHOP}/shop", "<html><head>" + ld(node) + "</head></html>")
    body = run(client, auth_headers, f"{SHOP}/shop").json()
    add(client, auth_headers, body["discovery_id"], ("i0", None))
    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "shop.example"))
    assert retailer.scraper_key == "generic"


@pytest.mark.parametrize(
    "items",
    [
        [("i9", None)],  # unknown key
        [("i0", None), ("i0", None)],  # duplicate
        [("i1", None)],  # variant product without variant_id
        [("i1", "999")],  # not one of its variants
        [("i0", "11")],  # variant_id on a non-variant item
    ],
)
def test_invalid_selection(client, auth_headers, mock_http, db_session, items):
    body = discovered(client, auth_headers, mock_http)
    resp = add(client, auth_headers, body["discovery_id"], *items)
    assert resp.status_code == 422
    assert error(resp) == "invalid_selection"
    assert db_session.scalar(select(func.count()).select_from(Product)) == 0


def test_body_validation(client, auth_headers, mock_http):
    body = discovered(client, auth_headers, mock_http)
    assert add(client, auth_headers, body["discovery_id"]).status_code == 422
    many = [(f"i{n}", None) for n in range(61)]
    assert add(client, auth_headers, body["discovery_id"], *many).status_code == 422


def test_expired_unknown_and_other_users_discovery(client, auth_headers, second_headers, mock_http):
    body = discovered(client, auth_headers, mock_http)
    for headers, discovery_id in (
        (second_headers, body["discovery_id"]),
        (auth_headers, "unknown"),
    ):
        resp = add(client, headers, discovery_id, ("i0", None))
        assert resp.status_code == 404 and error(resp) == "discovery_expired"
        assert (
            resp.json()["detail"]["message"] == "These results have expired. Browse the page again."
        )
    record = service.discovery_cache.get(body["discovery_id"], 1)
    assert record is None or record.user_id == 1
    service.discovery_cache.clear()
    resp = add(client, auth_headers, body["discovery_id"], ("i0", None))
    assert resp.status_code == 404


def test_partial_failure_isolation(client, auth_headers, mock_http, db_session):
    robots(mock_http)
    nodes = [
        {
            "@type": "Product",
            "name": "Good",
            "url": "/products/good",
            "offers": {"price": "5", "priceCurrency": "USD"},
        },
        {
            "@type": "Product",
            "name": "Also good",
            "url": "/products/also",
            "offers": {"price": "6", "priceCurrency": "USD"},
        },
    ]
    page(mock_http, f"{SHOP}/shop", "<html><head>" + ld(nodes) + "</head></html>")
    body = run(client, auth_headers, f"{SHOP}/shop").json()
    # The first item fails on a retailer disabled between discovery and add.
    db_session.add(
        Retailer(
            name="x",
            domain="shop.example",
            scraper_key="generic",
            active=False,
            rate_limit_seconds=5,
        )
    )
    db_session.flush()
    resp = add(client, auth_headers, body["discovery_id"], ("i0", None), ("i1", None)).json()
    assert [f["key"] for f in resp["failed"]] == ["i0", "i1"]
    assert {f["code"] for f in resp["failed"]} == {"unsupported_retailer"}
    assert resp["added"] == []


def test_failure_does_not_roll_back_other_items(
    client, auth_headers, mock_http, db_session, monkeypatch
):
    body = discovered(client, auth_headers, mock_http)
    real = service._add_seeded

    def flaky(db, user, record, item, variant):
        if item.key == "i0":
            raise service.AddProductError("blocked", "nope", 502)
        return real(db, user, record, item, variant)

    monkeypatch.setattr(service, "_add_seeded", flaky)
    resp = add(client, auth_headers, body["discovery_id"], ("i0", None), ("i1", "21")).json()
    assert [(f["key"], f["code"]) for f in resp["failed"]] == [("i0", "blocked")]
    assert len(resp["added"]) == 1


def test_database_error_is_isolated(client, auth_headers, mock_http, monkeypatch):
    from sqlalchemy.exc import OperationalError

    body = discovered(client, auth_headers, mock_http)

    def boom(*args, **kwargs):
        raise OperationalError("stmt", {}, Exception("db down"))

    monkeypatch.setattr(service, "_add_seeded", boom)
    resp = add(client, auth_headers, body["discovery_id"], ("i0", None)).json()
    assert resp["failed"][0]["code"] == "add_failed"


# price: null items ------------------------------------------------------------------------


def null_price_discovery(client, headers, mock_http, count):
    robots(mock_http)
    nodes = [{"@type": "Product", "name": f"N{n}", "url": f"/products/n{n}"} for n in range(count)]
    page(mock_http, f"{SHOP}/shop", "<html><head>" + ld(nodes) + "</head></html>")
    return run(client, headers, f"{SHOP}/shop").json()


def test_price_unknown_items_scrape_live_up_to_five(client, auth_headers, mock_http):
    body = null_price_discovery(client, auth_headers, mock_http, 7)
    for n in range(7):
        page(mock_http, f"{SHOP}/products/n{n}", product_page(f"Live {n}", f"{n + 1}.00"))
    keys = [(f"i{n}", None) for n in range(7)]
    resp = add(client, auth_headers, body["discovery_id"], *keys).json()
    assert [a["title"] for a in resp["added"]] == [f"Live {n}" for n in range(5)]
    assert [(f["key"], f["code"], f["message"]) for f in resp["failed"]] == [
        ("i5", "price_unknown", "Add this one from its product URL."),
        ("i6", "price_unknown", "Add this one from its product URL."),
    ]


def test_price_unknown_live_failure_and_existing_watch(client, auth_headers, mock_http, db_session):
    body = null_price_discovery(client, auth_headers, mock_http, 3)
    page(mock_http, f"{SHOP}/products/n0", "<html>no product data</html>")
    page(mock_http, f"{SHOP}/products/n1", product_page("Live", "3.00"))
    first = add(client, auth_headers, body["discovery_id"], ("i0", None), ("i1", None)).json()
    assert [f["code"] for f in first["failed"]] == ["no_product_data"]
    assert list(first["product_ids"]) == ["i1"]
    assert len(first["added"]) == 1
    again = add(client, auth_headers, body["discovery_id"], ("i1", None)).json()
    assert again["added"] == [] and len(again["already_watching"]) == 1
    existing = db_session.scalar(select(Product).where(Product.url == f"{SHOP}/products/n1"))
    assert existing.current_price == Decimal("3.00")
