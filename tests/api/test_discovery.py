import json
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import responses
from sqlalchemy import func, select

from app.config import get_settings
from app.models import PriceSnapshot, Product, Retailer, User, Watch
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
    page(mock_http, f"{SHOP}/products/2", "<html>no data</html>")  # stays unpriced
    page(mock_http, f"{SHOP}/products/3", product_page("Three", "30.00"))
    body = run(client, auth_headers, f"{SHOP}/shop").json()
    assert body["strategy"] == "structured_data"
    assert [(i["title"], i["price"]) for i in body["items"]] == [
        ("One", "10.00"),
        ("Three", "30.00"),
        ("2", None),  # priced first; the failed one keeps its URL-derived title
    ]
    assert body["total_found"] == 3 and body["truncated"] is False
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


SITEMAP_TWO = (
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    f"<url><loc>{SHOP}/products/lamp</loc></url>"
    f"<url><loc>{SHOP}/products/desk-chair</loc></url>"
    "</urlset>"
)


def test_shopify_homepage_reads_the_sitemap_before_the_feed(client, auth_headers, mock_http):
    # Big Shopify stores refuse /products.json and every fetch costs a rate-limit slot, so on
    # a homepage the sitemap goes first; the feed is only a fallback.
    robots(mock_http)
    page(mock_http, SHOP, shopify_home())
    page(mock_http, f"{SHOP}/sitemap.xml", SITEMAP_TWO, "application/xml")
    feed = mock_http.get(
        f"{SHOP}/products.json?limit=60",
        body=json.dumps(shopify_products()),
        content_type="application/json",
    )
    body = run(client, auth_headers).json()
    assert body["strategy"] == "sitemap"
    assert [i["title"] for i in body["items"]] == ["Lamp", "Desk Chair"]
    assert feed.call_count == 0


def test_shopify_collection_page_reads_the_feed_first(client, auth_headers, mock_http):
    setup_shopify(mock_http, "/collections/sale")
    sitemap = mock_http.get(f"{SHOP}/sitemap.xml", body=SITEMAP_TWO, content_type="application/xml")
    assert run(client, auth_headers, f"{SHOP}/collections/sale").json()["strategy"] == "shopify"
    assert sitemap.call_count == 0


def test_running_out_of_time_in_the_sitemap_layer_returns_empty(
    client, auth_headers, mock_http, monkeypatch
):
    monkeypatch.setenv("DISCOVERY_BUDGET_SECONDS", "1")  # < spacing + 1: no further fetches
    get_settings.cache_clear()
    robots(mock_http)
    page(mock_http, SHOP, "<html><body>No product data</body></html>")
    sitemap = mock_http.get(f"{SHOP}/sitemap.xml", body=SITEMAP_TWO, content_type="application/xml")
    try:
        body = run(client, auth_headers).json()
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert body["strategy"] is None and body["items"] == []
    assert sitemap.call_count == 0


def test_page_is_fetched_as_given_with_its_trailing_slash(client, auth_headers, mock_http):
    # Normalizing drops the slash; fetching that form would cost a redirect hop (a 5 s slot).
    robots(mock_http)
    offer = {"price": "9", "priceCurrency": "USD"}
    data = ld({"@type": "Product", "name": "Lamp", "url": "/p/lamp", "offers": offer})
    given = mock_http.get(f"{SHOP}/us/en/", body=f"<html>{data}</html>", content_type="text/html")
    body = run(client, auth_headers, f"{SHOP}/us/en/?utm_source=x#top").json()
    assert given.call_count == 1
    assert body["source_url"] == f"{SHOP}/us/en"  # the cache key stays normalized
    assert body["strategy"] == "structured_data"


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


def test_blocked_sitemap_fetch_never_sets_a_cooldown(
    client, auth_headers, seed_retailers, db_session, mock_http
):
    host = "http://betamart.mock:8080"
    robots(mock_http, host)
    page(mock_http, f"{host}/catalog", "<html></html>")
    page(mock_http, f"{host}/sitemap.xml", "denied", status=403)
    resp = run(client, auth_headers, f"{host}/catalog")
    assert resp.status_code == 200 and resp.json()["items"] == []
    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "betamart.mock"))
    assert retailer.blocked_until is None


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
    assert jacket["title"] == "Jacket \u2014 XL"  # SPEC 20.4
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

    def flaky(db, user, record, item, variant, probe=None):
        if item.key == "i0":
            raise service.AddProductError("blocked", "nope", 502)
        return real(db, user, record, item, variant, probe)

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


def test_unpriced_items_are_added_without_scraping_or_a_limit(
    client, auth_headers, mock_http, db_session
):
    body = null_price_discovery(client, auth_headers, mock_http, 8)
    assert all(i["price"] is None for i in body["items"])
    page(mock_http, f"{SHOP}/products/n0", product_page("N0", "7.00"))
    calls = len(mock_http.calls)
    keys = [(f"i{n}", None) for n in range(8)]
    resp = add(client, auth_headers, body["discovery_id"], *keys).json()
    assert resp["failed"] == [] and len(resp["added"]) == 8
    assert len(mock_http.calls) == calls + 1  # a single probe fetch, nothing else
    probed = resp["added"][0]
    assert probed["current_price"] == "7.00"
    first = resp["added"][1]
    assert first["title"] == "N1" and first["current_price"] is None
    assert first["in_stock"] is None and first["last_scraped_at"] is None
    assert first["currency"] == "USD" and first["scrape_status"] == "ok"
    products = db_session.scalars(select(Product).order_by(Product.id)).all()
    unpriced_products = [p for p in products if p.last_scraped_at is None]
    assert len(unpriced_products) == 7
    assert all(p.next_scrape_at <= datetime.now(UTC) for p in unpriced_products)  # due next tick
    assert db_session.scalar(select(func.count()).select_from(PriceSnapshot)) == 1
    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "shop.example"))
    assert retailer is not None and retailer.rate_limit_seconds == 5
    again = add(client, auth_headers, body["discovery_id"], ("i1", None)).json()
    assert again["added"] == [] and len(again["already_watching"]) == 1


def test_unpriced_product_is_readable_everywhere(client, auth_headers, mock_http):
    body = null_price_discovery(client, auth_headers, mock_http, 1)
    [added] = add(client, auth_headers, body["discovery_id"], ("i0", None)).json()["added"]
    pid = added["id"]

    summary = client.get("/api/v1/watches/summary", headers=auth_headers).json()
    [row] = summary["items"]
    assert row["last_scraped_at"] is None
    assert row["trend"]["points"] == [] and row["trend"]["pct_change"] is None
    assert row["product"]["current_price"] is None

    product = client.get(f"/api/v1/products/{pid}", headers=auth_headers).json()
    assert product["current_price"] is None and product["last_scraped_at"] is None

    history = client.get(f"/api/v1/products/{pid}/history", headers=auth_headers).json()
    assert history["items"] == [] and history["total"] == 0

    for query in ("", "?hours=24", "?days=7&include_outliers=true"):
        trends = client.get(f"/api/v1/products/{pid}/trends{query}", headers=auth_headers)
        assert trends.status_code == 200
        assert trends.json()["series"] == []
        assert trends.json()["stats"]["current"] is None

    for query in ("", "?normalized=true", "?days=30"):
        csv = client.get(f"/api/v1/products/{pid}/history.csv{query}", headers=auth_headers)
        assert csv.status_code == 200
        assert csv.text.splitlines()[0].startswith(("scraped_at", "date"))
        assert len(csv.text.splitlines()) == 1

    watches = client.get("/api/v1/watches", headers=auth_headers).json()
    assert watches["total"] == 1


# sitemap-first discovery on real-store shapes -------------------------------------------

SM_NS = (
    'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
    'xmlns:image="http://www.google.com/schemas/sitemap-image/1.1"'
)


def urlset(*entries):
    """entries: (url, image title or None, image url or None)."""
    body = ""
    for url, title, image in entries:
        img = ""
        if title or image:
            img = (
                f"<image:image><image:loc>{image or ''}</image:loc>"
                f"<image:title>{title or ''}</image:title></image:image>"
            )
        body += f"<url><loc>{url}</loc>{img}</url>"
    return f"<urlset {SM_NS}>{body}</urlset>"


def js_product(handle, prices, title=None):
    return json.dumps(
        {
            "title": title or handle.title(),
            "handle": handle,
            "featured_image": f"//cdn.shopify.com/{handle}.png",
            "variants": [
                {"id": 100 + n, "title": f"V{n}", "price": cents, "available": n % 2 == 0}
                for n, cents in enumerate(prices)
            ],
        }
    )


def test_shopify_with_forbidden_feed_falls_back_to_sitemap_and_enriches(
    client, auth_headers, mock_http, db_session
):
    """Gymshark shape: products.json 403 must not abort the run or set a cooldown."""
    robots(mock_http, body=f"User-agent: *\nSitemap: {SHOP}/sitemap.xml\n")
    page(mock_http, SHOP, shopify_home())
    page(mock_http, f"{SHOP}/products.json?limit=60", "denied", status=403)
    index = f"<sitemapindex {SM_NS}><sitemap><loc>{SHOP}/sitemap_pages_1.xml</loc></sitemap>"
    index += f"<sitemap><loc>{SHOP}/sitemap_products_1.xml</loc></sitemap></sitemapindex>"
    page(mock_http, f"{SHOP}/sitemap.xml", index, "application/xml")
    page(
        mock_http,
        f"{SHOP}/sitemap_products_1.xml",
        urlset(
            (f"{SHOP}/products/cedar-wool-beanie", "Cedar Wool Beanie", "https://cdn.x/a.png"),
            (f"{SHOP}/products/trail-jacket", None, None),
            (f"{SHOP}/products/broken-thing", None, None),
            (f"{SHOP}/products/plain-mug", "Plain Mug", None),
            (f"{SHOP}/products/00263850", None, None),  # id-only slug: dropped
        ),
        "application/xml",
    )
    page(
        mock_http,
        f"{SHOP}/products/cedar-wool-beanie.js",
        js_product("cedar-wool-beanie", [2400], "Cedar Wool Beanie (Real)"),
        "application/json",
    )
    page(
        mock_http,
        f"{SHOP}/products/trail-jacket.js",
        js_product("trail-jacket", [8900, 9400, 8900], "Trail Jacket"),
        "application/json",
    )
    page(mock_http, f"{SHOP}/products/broken-thing.js", "gone", status=404)
    page(mock_http, f"{SHOP}/products/plain-mug.js", "{not json", "application/json")
    resp = run(client, auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["strategy"] == "sitemap" and body["total_found"] == 4
    beanie, jacket, broken, mug = body["items"]
    assert (beanie["title"], beanie["price"], beanie["variants"]) == (
        "Cedar Wool Beanie (Real)",
        "24.00",
        None,
    )
    assert beanie["image_url"] is not None
    assert (jacket["title"], jacket["price"], jacket["price_max"]) == (
        "Trail Jacket",
        "89.00",
        "94.00",
    )
    assert [v["price"] for v in jacket["variants"]] == ["89.00", "94.00", "89.00"]
    # unenriched items keep their sitemap or URL-derived titles, without a price
    assert (broken["title"], broken["price"]) == ("Broken Thing", None)
    assert (mug["title"], mug["price"]) == ("Plain Mug", None)
    fetched = [c.request.url for c in mock_http.calls]
    assert f"{SHOP}/sitemap_pages_1.xml" not in fetched  # one child only
    assert len([u for u in fetched if "sitemap" in u]) == 2
    assert db_session.scalar(select(Retailer)) is None  # discovery never creates a retailer


def test_rate_limited_feed_and_known_retailer_keep_no_cooldown(
    client, auth_headers, mock_http, db_session
):
    retailer = Retailer(
        name="Shop", domain="shop.example", scraper_key="shopify", active=True, rate_limit_seconds=1
    )
    db_session.add(retailer)
    db_session.commit()
    robots(mock_http)
    page(mock_http, SHOP, shopify_home())
    page(mock_http, f"{SHOP}/products.json?limit=60", "slow down", status=429)
    page(
        mock_http,
        f"{SHOP}/sitemap.xml",
        urlset((f"{SHOP}/products/one-thing", "One Thing", None)),
        "application/xml",
    )
    one = js_product("one-thing", [500])
    page(mock_http, f"{SHOP}/products/one-thing.js", one, "application/json")
    body = run(client, auth_headers).json()
    assert [(i["title"], i["price"]) for i in body["items"]] == [("One-Thing", "5.00")]
    db_session.refresh(retailer)
    assert retailer.blocked_until is None


def test_blocked_product_fetch_sets_cooldown_and_keeps_the_rest_unpriced(
    client, auth_headers, mock_http, db_session
):
    retailer = Retailer(
        name="Shop", domain="shop.example", scraper_key="shopify", active=True, rate_limit_seconds=1
    )
    db_session.add(retailer)
    db_session.commit()
    robots(mock_http)
    page(mock_http, SHOP, shopify_home())
    page(mock_http, f"{SHOP}/products.json?limit=60", "no", status=404)
    page(
        mock_http,
        f"{SHOP}/sitemap.xml",
        urlset((f"{SHOP}/products/a-b", None, None), (f"{SHOP}/products/c-d", None, None)),
        "application/xml",
    )
    page(mock_http, f"{SHOP}/products/a-b.js", "captcha", status=403)
    body = run(client, auth_headers).json()
    assert [(i["title"], i["price"]) for i in body["items"]] == [("A B", None), ("C D", None)]
    db_session.refresh(retailer)
    assert retailer.blocked_until is not None
    assert not [c for c in mock_http.calls if c.request.url.endswith("c-d.js")]


def test_product_sitemap_root_and_locale_child_are_chosen(client, auth_headers, mock_http):
    robots(
        mock_http,
        body=(
            f"Sitemap: {SHOP}/sitemap.xml\nSitemap: {SHOP}/sitemap.xml\n"
            f"Sitemap: {SHOP}/sitemaps/products.xml.gz\n"
            f"Sitemap: {SHOP}/sitemaps/index-products.xml\n"
        ),
    )
    page(mock_http, f"{SHOP}/us/en/", "<html></html>")
    children = "".join(
        f"<sitemap><loc>{SHOP}/sitemaps/prod-{loc}_1.xml</loc></sitemap>"
        for loc in ("et-EE", "de-DE", "en-US")
    )
    page(
        mock_http,
        f"{SHOP}/sitemaps/index-products.xml",
        f"<sitemapindex {SM_NS}>{children}</sitemapindex>",
        "application/xml",
    )
    page(
        mock_http,
        f"{SHOP}/sitemaps/prod-en-US_1.xml",
        urlset((f"{SHOP}/us/en/p/billy-bookcase-white-00263850", None, None)),
        "application/xml",
    )
    for loc in ("et-EE", "de-DE"):
        page(mock_http, f"{SHOP}/sitemaps/prod-{loc}_1.xml", "<urlset/>", "application/xml")
    mock_http.get(re.compile(rf"{SHOP}/us/en/p/.*"), status=404)
    body = run(client, auth_headers, f"{SHOP}/us/en/").json()
    assert [i["title"] for i in body["items"]] == ["Billy Bookcase White"]
    fetched = [c.request.url for c in mock_http.calls]
    assert f"{SHOP}/sitemap.xml" not in fetched
    assert not [u for u in fetched if "et-EE" in u or "de-DE" in u]


def test_shopify_page_in_a_foreign_currency_is_reported(client, auth_headers, mock_http):
    robots(mock_http)
    page(
        mock_http,
        SHOP,
        '<html><head><link href="https://cdn.shopify.com/s.css">'
        '<meta property="og:price:currency" content="EUR"></head></html>',
    )
    page(mock_http, f"{SHOP}/products.json?limit=60", "no", status=404)
    page(
        mock_http,
        f"{SHOP}/sitemap.xml",
        urlset((f"{SHOP}/products/some-thing", None, None)),
        "application/xml",
    )
    resp = run(client, auth_headers)
    assert resp.status_code == 400 and error(resp) == "unsupported_currency"


# --- store probe at bulk add (SPEC 19.5) ---------------------------------------------------

OTHER = "https://other.example"
UNREADABLE = "store_unreadable"


def seeded_record(client, db_session, *items):
    """A cached discovery of (key, url, price) items, so tests can span several domains."""
    now = datetime.now(UTC)
    stored = tuple(
        service.StoredItem(
            key=key,
            url=url,
            title=key.upper(),
            image_url=None,
            price=price,
            price_max=None,
            currency="USD",
            in_stock=None,
            variants=None,
            scraper_key="generic",
        )
        for key, url, price in items
    )
    record = service.DiscoveryRecord(
        id="probe-test",
        user_id=db_session.scalar(select(User.id)),
        source_url=SHOP,
        domain="shop.example",
        strategy="sitemap",
        total_found=len(stored),
        created_at=now,
        expires_at=now + timedelta(minutes=15),
        items=stored,
    )
    service.discovery_cache.put(record)
    return record.id


def probe_calls(mock_http, host=SHOP):
    return [c for c in mock_http.calls if c.request.url.startswith(f"{host}/products/")]


def unpriced(*names, host=SHOP):
    return [(n, f"{host}/products/{n}", None) for n in names]


def test_probe_success_prices_the_probed_item_only(client, auth_headers, mock_http, db_session):
    robots(mock_http)
    page(mock_http, f"{SHOP}/products/a", product_page("Alpha", "42.50"))
    did = seeded_record(client, db_session, *unpriced("a", "b", "c"))
    resp = add(client, auth_headers, did, ("a", None), ("b", None), ("c", None)).json()
    assert resp["failed"] == [] and len(resp["added"]) == 3
    a, b, c = resp["added"]
    assert a["current_price"] == "42.50" and a["title"] == "Alpha"
    assert a["last_scraped_at"] is not None and a["in_stock"] is True
    assert b["current_price"] is None and c["current_price"] is None
    assert resp["product_ids"]["a"] == a["id"]
    assert len(probe_calls(mock_http)) == 1  # only the first item was fetched
    assert db_session.scalar(select(func.count()).select_from(PriceSnapshot)) == 1
    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "shop.example"))
    assert retailer.scraper_key == "generic"


def test_probe_success_keeps_the_scraper_key_that_ran(client, auth_headers, mock_http, db_session):
    robots(mock_http)
    page(mock_http, f"{SHOP}/products/a", shopify_home())  # looks like Shopify
    page(mock_http, f"{SHOP}/products/a.js", json.dumps(js_body()), "text/javascript")
    did = seeded_record(client, db_session, *unpriced("a", "b"))
    resp = add(client, auth_headers, did, ("a", None), ("b", None)).json()
    assert resp["failed"] == [] and resp["added"][0]["current_price"] == "9.00"
    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "shop.example"))
    assert retailer.scraper_key == "shopify"


def js_body():
    return {
        "title": "Sock",
        "handle": "a",
        "variants": [{"id": 1, "price": 900, "available": True}],
    }


def test_probe_structural_failure_fails_every_unpriced_item(
    client, auth_headers, mock_http, db_session
):
    robots(mock_http)
    robots(mock_http, OTHER)
    page(mock_http, f"{SHOP}/products/a", "<html>nothing here</html>")
    did = seeded_record(
        client,
        db_session,
        *unpriced("a", "b", "c"),
        ("p", f"{SHOP}/products/p", Decimal("5.00")),
    )
    resp = add(client, auth_headers, did, ("a", None), ("b", None), ("c", None), ("p", None)).json()
    assert [(f["key"], f["code"]) for f in resp["failed"]] == [
        ("a", UNREADABLE),
        ("b", UNREADABLE),
        ("c", UNREADABLE),
    ]
    assert "can't read prices" in resp["failed"][0]["message"]
    assert [p["title"] for p in resp["added"]] == ["P"]  # the priced item is unaffected
    assert db_session.scalar(select(func.count()).select_from(Product)) == 1
    assert db_session.scalar(select(func.count()).select_from(Watch)) == 1
    assert len(probe_calls(mock_http)) == 1


def test_probe_structural_failure_creates_no_retailer(client, auth_headers, mock_http, db_session):
    robots(mock_http)
    page(mock_http, f"{SHOP}/products/a", "x", status=404)
    did = seeded_record(client, db_session, *unpriced("a", "b"))
    resp = add(client, auth_headers, did, ("a", None), ("b", None)).json()
    assert {f["code"] for f in resp["failed"]} == {UNREADABLE} and resp["added"] == []
    assert db_session.scalar(select(func.count()).select_from(Retailer)) == 0
    assert db_session.scalar(select(func.count()).select_from(Product)) == 0


def test_probe_transient_failure_creates_everything_unpriced(
    client, auth_headers, mock_http, db_session
):
    robots(mock_http)
    page(mock_http, f"{SHOP}/products/a", "oops", status=500)
    did = seeded_record(client, db_session, *unpriced("a", "b"))
    resp = add(client, auth_headers, did, ("a", None), ("b", None)).json()
    assert resp["failed"] == [] and len(resp["added"]) == 2
    assert all(p["current_price"] is None for p in resp["added"])
    assert not [c for c in probe_calls(mock_http) if c.request.url.endswith("/b")]


def test_probe_blocked_marks_the_known_retailer_and_adds_unpriced(
    client, auth_headers, mock_http, db_session
):
    retailer = Retailer(
        name="Shop", domain="shop.example", scraper_key="generic", active=True, rate_limit_seconds=1
    )
    db_session.add(retailer)
    db_session.commit()
    robots(mock_http)
    page(mock_http, f"{SHOP}/products/a", "captcha", status=403)
    did = seeded_record(client, db_session, *unpriced("a", "b"))
    resp = add(client, auth_headers, did, ("a", None), ("b", None)).json()
    assert resp["failed"] == [] and len(resp["added"]) == 2
    db_session.refresh(retailer)
    assert retailer.blocked_until is not None


def test_probe_variant_required_fails_that_item_only(client, auth_headers, mock_http, db_session):
    robots(mock_http)
    page(mock_http, f"{SHOP}/products/a", shopify_home())
    body = js_body()
    body["variants"] = [{"id": 1, "price": 900}, {"id": 2, "price": 1900}]
    page(mock_http, f"{SHOP}/products/a.js", json.dumps(body), "text/javascript")
    did = seeded_record(client, db_session, *unpriced("a", "b"))
    resp = add(client, auth_headers, did, ("a", None), ("b", None)).json()
    assert [(f["key"], f["code"]) for f in resp["failed"]] == [("a", "variant_required")]
    assert len(resp["added"]) == 1 and resp["added"][0]["current_price"] is None


def test_probe_foreign_currency_fails_that_item_only(client, auth_headers, mock_http, db_session):
    robots(mock_http)
    page(mock_http, f"{SHOP}/products/a", product_page("Alpha", "10.00", "EUR"))
    did = seeded_record(client, db_session, *unpriced("a", "b"))
    resp = add(client, auth_headers, did, ("a", None), ("b", None)).json()
    assert [(f["key"], f["code"]) for f in resp["failed"]] == [("a", "unsupported_currency")]
    assert len(resp["added"]) == 1


def test_verified_store_is_not_probed(client, auth_headers, mock_http, db_session):
    retailer = Retailer(
        name="Shop", domain="shop.example", scraper_key="generic", active=True, rate_limit_seconds=1
    )
    db_session.add(retailer)
    db_session.flush()
    db_session.add(
        Product(
            retailer_id=retailer.id,
            url=f"{SHOP}/products/seen",
            title="Seen",
            currency="USD",
            current_price=Decimal("1.00"),
            last_scraped_at=datetime.now(UTC),
            scrape_status="ok",
            next_scrape_at=datetime.now(UTC) + timedelta(hours=1),
        )
    )
    db_session.commit()
    did = seeded_record(client, db_session, *unpriced("a", "b"))
    resp = add(client, auth_headers, did, ("a", None), ("b", None)).json()
    assert resp["failed"] == [] and len(resp["added"]) == 2
    assert len(mock_http.calls) == 0


def test_known_but_never_scraped_store_is_probed(client, auth_headers, mock_http, db_session):
    retailer = Retailer(
        name="Shop", domain="shop.example", scraper_key="generic", active=True, rate_limit_seconds=1
    )
    db_session.add(retailer)
    db_session.commit()
    robots(mock_http)
    page(mock_http, f"{SHOP}/products/a", "<html></html>")
    did = seeded_record(client, db_session, *unpriced("a", "b"))
    resp = add(client, auth_headers, did, ("a", None), ("b", None)).json()
    assert {f["code"] for f in resp["failed"]} == {UNREADABLE}


def test_each_unverified_domain_is_probed_once(client, auth_headers, mock_http, db_session):
    robots(mock_http)
    robots(mock_http, OTHER)
    page(mock_http, f"{SHOP}/products/a", product_page("Alpha"))
    page(mock_http, f"{OTHER}/products/x", product_page("Ex"))
    did = seeded_record(
        client,
        db_session,
        *unpriced("a", "b"),
        *unpriced("x", "y", host=OTHER),
    )
    keys = [(k, None) for k in ("a", "b", "x", "y")]
    resp = add(client, auth_headers, did, *keys).json()
    assert resp["failed"] == [] and len(resp["added"]) == 4
    assert len(probe_calls(mock_http)) == 1 and len(probe_calls(mock_http, OTHER)) == 1
    prices = [p["current_price"] for p in resp["added"]]
    assert prices == ["19.99", None, "19.99", None]
