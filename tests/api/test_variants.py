import json
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.models import PriceSnapshot, Product, Retailer, Watch
from app.services import variants as svc
from app.services.auth import create_access_token, create_user
from app.services.fetcher import FetchError, FetchResponse

HOST = "store.example"


def js(handle="tent", variants=None, options=None, title="Tent"):
    return json.dumps(
        {
            "title": title,
            "handle": handle,
            "featured_image": f"http://{HOST}/{handle}.png",
            "options": options
            if options is not None
            else [
                {"name": "Size", "position": 1, "values": ["S", "L"]},
                {"name": "Color", "position": 2, "values": ["Red", "Blue"]},
            ],
            "variants": variants
            if variants is not None
            else [
                {
                    "id": 1,
                    "title": "S / Red",
                    "option1": "S",
                    "option2": "Red",
                    "price": 1999,
                    "available": True,
                    "sku": "T-1",
                },
                {
                    "id": 2,
                    "title": "S / Blue",
                    "option1": "S",
                    "option2": "Blue",
                    "price": 2099,
                    "available": True,
                    "sku": "",
                    "featured_image": {"src": f"http://{HOST}/blue.png"},
                },
                {
                    "id": 3,
                    "title": "L / Red",
                    "option1": "L",
                    "option2": "Red",
                    "price": 2999,
                    "available": False,
                    "sku": "T-3",
                },
            ],
        }
    )


class Net:
    """Fake fetch: serves `.js` bodies by handle, or raises `error`."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.bodies: dict[str, str] = {}
        self.error: FetchError | None = None

    def __call__(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if self.error:
            raise self.error
        handle = url.rsplit("/", 1)[1].removesuffix(".js")
        return FetchResponse(
            url=url, status=200, headers={}, text=self.bodies.get(handle, js(handle))
        )


@pytest.fixture
def net(monkeypatch):
    fake = Net()
    monkeypatch.setattr(svc, "fetch", fake)
    return fake


@pytest.fixture
def retailer(db_session):
    r = Retailer(
        name="Store", domain=HOST, scraper_key="shopify", active=True, rate_limit_seconds=3
    )
    db_session.add(r)
    db_session.flush()
    return r


def make_product(db_session, retailer, url=f"http://{HOST}/products/tent", title="Tent", **kw):
    p = Product(
        retailer_id=retailer.id,
        url=url,
        title=title,
        current_price=Decimal("19.99"),
        in_stock=True,
        **kw,
    )
    db_session.add(p)
    db_session.flush()
    return p


def make_watch(db_session, user, product, **kw):
    w = Watch(user_id=user.id, product_id=product.id, **kw)
    db_session.add(w)
    db_session.flush()
    db_session.refresh(w)
    return w


def get_variants(client, headers, product):
    return client.get(f"/api/v1/products/{product.id}/variants", headers=headers)


def change(client, headers, watch, variant_id):
    return client.post(
        f"/api/v1/watches/{watch.id}/variant", json={"variant_id": variant_id}, headers=headers
    )


def code(resp):
    return resp.json()["detail"]["code"]


@pytest.fixture
def limit(monkeypatch):
    def set_limit(n):
        monkeypatch.setenv("VARIANTS_RATE_LIMIT_PER_HOUR", str(n))
        get_settings.cache_clear()

    yield set_limit
    monkeypatch.undo()
    get_settings.cache_clear()


# --- GET /products/{id}/variants -------------------------------------------------------


def test_requires_auth(client, db_session, retailer):
    p = make_product(db_session, retailer)
    assert client.get(f"/api/v1/products/{p.id}/variants").status_code == 401
    assert client.post("/api/v1/watches/1/variant", json={"variant_id": "1"}).status_code == 401


def test_unknown_product(client, auth_headers):
    assert client.get("/api/v1/products/999999/variants", headers=auth_headers).status_code == 404


def test_variants_payload(client, auth_headers, db_session, retailer, net):
    p = make_product(db_session, retailer, url=f"http://{HOST}/products/tent?variant=2")
    resp = get_variants(client, auth_headers, p)
    assert resp.status_code == 200
    body = resp.json()
    assert body["product_id"] == p.id
    assert body["title"] == "Tent"
    assert body["currency"] == "USD"
    assert body["current_variant_id"] == "2"
    assert body["options"] == [
        {"name": "Size", "values": ["S", "L"]},
        {"name": "Color", "values": ["Red", "Blue"]},
    ]
    assert [v["id"] for v in body["variants"]] == ["1", "2", "3"]
    blue = body["variants"][1]
    assert blue.pop("image_url").startswith("/api/v1/images/")  # proxied
    assert blue == {
        "id": "2",
        "title": "S / Blue",
        "options": ["S", "Blue"],
        "price": "20.99",
        "in_stock": True,
        "url": f"http://{HOST}/products/tent?variant=2",
    }
    assert body["variants"][2]["in_stock"] is False
    assert body["variants"][0]["image_url"].startswith("/api/v1/images/")
    ((url, kwargs),) = net.calls
    assert url == f"http://{HOST}/products/tent.js"
    assert kwargs == {"domain": HOST, "rate_limit_seconds": 3, "expect": "json"}


def test_current_variant_id_single_and_unknown(client, auth_headers, db_session, retailer, net):
    net.bodies["mug"] = js(
        "mug",
        options=[{"name": "Title", "values": ["Default Title"]}],
        variants=[{"id": 9, "title": "Default Title", "option1": "Default Title", "price": 500}],
    )
    single = make_product(db_session, retailer, url=f"http://{HOST}/products/mug")
    body = get_variants(client, auth_headers, single).json()
    assert body["current_variant_id"] == "9"
    assert body["options"] == []
    assert body["variants"][0]["options"] == []
    multi = make_product(db_session, retailer, url=f"http://{HOST}/products/tent")
    assert get_variants(client, auth_headers, multi).json()["current_variant_id"] is None


def test_cache_shared_across_variants_of_one_product(
    client, auth_headers, db_session, retailer, net
):
    a = make_product(db_session, retailer, url=f"http://{HOST}/products/tent?variant=1")
    b = make_product(db_session, retailer, url=f"http://{HOST}/products/tent?variant=3")
    assert get_variants(client, auth_headers, a).status_code == 200
    assert get_variants(client, auth_headers, b).json()["current_variant_id"] == "3"
    assert len(net.calls) == 1


def test_cache_ttl_and_lru(db_session, user, retailer, net, monkeypatch):
    now = [0.0]
    cache = svc.VariantsCache(max_entries=2, ttl_seconds=600, clock=lambda: now[0])
    monkeypatch.setattr(svc, "variants_cache", cache)
    products = [
        make_product(db_session, retailer, url=f"http://{HOST}/products/p{n}") for n in range(3)
    ]
    svc.get_variants(db_session, user, products[0])
    now[0] = 599
    svc.get_variants(db_session, user, products[0])
    assert len(net.calls) == 1
    now[0] = 601  # expired
    svc.get_variants(db_session, user, products[0])
    assert len(net.calls) == 2
    svc.get_variants(db_session, user, products[1])
    svc.get_variants(db_session, user, products[2])  # evicts p0 (least recently used)
    assert len(net.calls) == 4
    svc.get_variants(db_session, user, products[0])
    assert len(net.calls) == 5


def test_rate_limit_counts_only_misses(client, auth_headers, db_session, retailer, net, limit):
    limit(2)
    products = [
        make_product(db_session, retailer, url=f"http://{HOST}/products/p{n}") for n in range(3)
    ]
    for _ in range(3):  # hits are free
        assert get_variants(client, auth_headers, products[0]).status_code == 200
    assert get_variants(client, auth_headers, products[1]).status_code == 200
    resp = get_variants(client, auth_headers, products[2])
    assert resp.status_code == 429
    assert code(resp) == "rate_limited"
    assert int(resp.headers["Retry-After"]) > 0
    assert get_variants(client, auth_headers, products[0]).status_code == 200  # still cached
    assert len(net.calls) == 2


def test_rate_limit_is_per_user(client, auth_headers, db_session, retailer, net, limit):
    limit(1)
    p0 = make_product(db_session, retailer, url=f"http://{HOST}/products/p0")
    p1 = make_product(db_session, retailer, url=f"http://{HOST}/products/p1")
    assert get_variants(client, auth_headers, p0).status_code == 200
    assert get_variants(client, auth_headers, p1).status_code == 429
    other = create_user(db_session, "o@example.com", "other-password")
    headers = {"Authorization": f"Bearer {create_access_token(other)}"}
    assert get_variants(client, headers, p1).status_code == 200


def test_generic_store_unsupported(client, auth_headers, db_session, net):
    r = Retailer(
        name="G", domain="g.example", scraper_key="generic", active=True, rate_limit_seconds=1
    )
    db_session.add(r)
    db_session.flush()
    p = make_product(db_session, r, url="http://g.example/products/tent")
    resp = get_variants(client, auth_headers, p)
    assert (resp.status_code, code(resp)) == (409, "variants_unsupported")
    assert net.calls == []


def test_shopify_url_without_product_path_unsupported(
    client, auth_headers, db_session, retailer, net
):
    p = make_product(db_session, retailer, url=f"http://{HOST}/collections/all")
    resp = get_variants(client, auth_headers, p)
    assert (resp.status_code, code(resp)) == (409, "variants_unsupported")


def test_retailer_cooldown_and_inactive(client, auth_headers, db_session, retailer, net):
    p = make_product(db_session, retailer)
    retailer.active = False
    resp = get_variants(client, auth_headers, p)
    assert code(resp) == "unsupported_retailer"
    retailer.active = True
    from datetime import UTC, datetime, timedelta

    retailer.blocked_until = datetime.now(UTC) + timedelta(days=1)
    resp = get_variants(client, auth_headers, p)
    assert (resp.status_code, code(resp)) == (502, "blocked")
    assert net.calls == []


def test_blocked_response_sets_cooldown(client, auth_headers, db_session, retailer, net):
    p = make_product(db_session, retailer)
    net.error = FetchError("blocked", "captcha", block_reason="px")
    resp = get_variants(client, auth_headers, p)
    assert (resp.status_code, code(resp)) == (502, "blocked")
    db_session.refresh(retailer)
    assert retailer.blocked_until is not None and retailer.block_reason == "px"


def test_js_not_found_is_unavailable(client, auth_headers, db_session, retailer, net):
    p = make_product(db_session, retailer)
    net.error = FetchError("not_found", "404")
    resp = get_variants(client, auth_headers, p)
    assert (resp.status_code, code(resp)) == (409, "variants_unavailable")
    assert resp.json()["detail"]["message"] == "This store doesn't publish its variants."


def test_other_fetch_errors_map(client, auth_headers, db_session, retailer, net):
    p = make_product(db_session, retailer)
    net.error = FetchError("disallowed_by_robots", "no")
    resp = get_variants(client, auth_headers, p)
    assert (resp.status_code, code(resp)) == (400, "disallowed_by_robots")
    net.error = FetchError("fetch_failed", "boom")
    resp = get_variants(client, auth_headers, p)
    assert (resp.status_code, code(resp)) == (502, "fetch_failed")


def test_no_usable_variants_is_unavailable(client, auth_headers, db_session, retailer, net):
    net.bodies["tent"] = js(variants=[{"id": 1, "title": "x", "price": None}])
    p = make_product(db_session, retailer)
    resp = get_variants(client, auth_headers, p)
    assert (resp.status_code, code(resp)) == (409, "variants_unavailable")


def test_unreadable_body_maps(client, auth_headers, db_session, retailer, net):
    net.bodies["tent"] = "not json"
    p = make_product(db_session, retailer)
    resp = get_variants(client, auth_headers, p)
    assert (resp.status_code, code(resp)) == (400, "no_product_data")


# --- POST /watches/{id}/variant --------------------------------------------------------


def test_change_variant_moves_watch(client, auth_headers, db_session, user, retailer, net):
    old = make_product(db_session, retailer, url=f"http://{HOST}/products/tent?variant=1")
    old.currency = "CAD"
    watch = make_watch(
        db_session,
        user,
        old,
        target_price=Decimal("15.00"),
        notify_on_restock=True,
        notify_by_email=True,
        webhook_url="https://hooks.example.com/x",
        active=False,
        price_alert_active=True,
    )
    resp = change(client, auth_headers, watch, "2")
    assert resp.status_code == 200
    body = resp.json()
    new_url = f"http://{HOST}/products/tent?variant=2"
    assert body["url"] == new_url
    assert body["title"] == "Tent — S / Blue"
    assert body["current_price"] == "20.99"
    assert body["in_stock"] is True
    assert body["currency"] == "CAD"
    assert body["image_url"].startswith("/api/v1/images/")
    assert body["supports_variants"] is True
    w = body["watch"]
    assert w["id"] == watch.id
    assert w["target_price"] == "15.00"
    assert w["notify_on_restock"] is True
    assert w["active"] is False

    new = db_session.get(Product, body["id"])
    assert new.image_url == f"http://{HOST}/blue.png"
    assert new.external_id == "2"  # blank sku falls back to the variant id
    assert new.last_scraped_at is not None and new.next_scrape_at is not None
    snaps = db_session.scalars(
        select(PriceSnapshot).where(PriceSnapshot.product_id == new.id)
    ).all()
    assert [(s.price, s.in_stock) for s in snaps] == [(Decimal("20.99"), True)]
    db_session.refresh(watch)
    assert watch.product_id == new.id
    assert watch.notify_by_email is True and watch.price_alert_active is False
    assert watch.webhook_url == "https://hooks.example.com/x"
    assert db_session.get(Product, old.id) is not None  # the old product stays


def test_change_variant_uses_sku_and_drops_other_params(
    client, auth_headers, db_session, user, retailer, net
):
    old = make_product(
        db_session, retailer, url=f"http://{HOST}/products/tent?variant=1&utm_source=x"
    )
    watch = make_watch(db_session, user, old)
    body = change(client, auth_headers, watch, "3").json()
    assert body["url"] == f"http://{HOST}/products/tent?variant=3"
    assert body["in_stock"] is False
    assert db_session.get(Product, body["id"]).external_id == "T-3"


def test_change_variant_reuses_existing_product(
    client, auth_headers, db_session, user, retailer, net
):
    old = make_product(db_session, retailer, url=f"http://{HOST}/products/tent?variant=1")
    target = make_product(
        db_session, retailer, url=f"http://{HOST}/products/tent?variant=2", title="Seeded"
    )
    watch = make_watch(db_session, user, old)
    body = change(client, auth_headers, watch, "2").json()
    assert body["id"] == target.id and body["title"] == "Seeded"
    count = db_session.scalar(select(func.count()).select_from(Product))
    assert count == 2


def test_change_variant_already_watching(client, auth_headers, db_session, user, retailer, net):
    a = make_product(db_session, retailer, url=f"http://{HOST}/products/tent?variant=1")
    b = make_product(db_session, retailer, url=f"http://{HOST}/products/tent?variant=2")
    watch = make_watch(db_session, user, a, target_price=Decimal("5.00"))
    make_watch(db_session, user, b)
    resp = change(client, auth_headers, watch, "2")
    assert (resp.status_code, code(resp)) == (409, "already_watching")
    assert resp.json()["detail"]["message"] == "You're already watching this variant."
    db_session.refresh(watch)
    assert watch.product_id == a.id


def test_change_variant_same_variant_is_noop(client, auth_headers, db_session, user, retailer, net):
    old = make_product(db_session, retailer, url=f"http://{HOST}/products/tent?variant=1")
    watch = make_watch(db_session, user, old, price_alert_active=True)
    resp = change(client, auth_headers, watch, "1")
    assert resp.status_code == 200
    assert resp.json()["id"] == old.id
    db_session.refresh(watch)
    assert watch.price_alert_active is True  # untouched


def test_change_variant_invalid(client, auth_headers, db_session, user, retailer, net):
    old = make_product(db_session, retailer)
    watch = make_watch(db_session, user, old)
    resp = change(client, auth_headers, watch, "999")
    assert (resp.status_code, code(resp)) == (422, "invalid_variant")
    assert (
        client.post(
            f"/api/v1/watches/{watch.id}/variant", json={"variant_id": ""}, headers=auth_headers
        ).status_code
        == 422
    )


def test_change_variant_other_users_watch_is_404(client, auth_headers, db_session, retailer, net):
    other = create_user(db_session, "o@example.com", "other-password")
    watch = make_watch(db_session, other, make_product(db_session, retailer))
    assert change(client, auth_headers, watch, "1").status_code == 404
    assert change(client, auth_headers, type("W", (), {"id": 999999}), "1").status_code == 404
    assert net.calls == []


def test_change_variant_unsupported(client, auth_headers, db_session, user, net):
    r = Retailer(
        name="G", domain="g.example", scraper_key="generic", active=True, rate_limit_seconds=1
    )
    db_session.add(r)
    db_session.flush()
    watch = make_watch(
        db_session, user, make_product(db_session, r, url="http://g.example/products/tent")
    )
    resp = change(client, auth_headers, watch, "1")
    assert (resp.status_code, code(resp)) == (409, "variants_unsupported")


def test_change_variant_uses_cache_then_rate_limit(
    client, auth_headers, db_session, user, retailer, net, limit
):
    limit(1)
    old = make_product(db_session, retailer, url=f"http://{HOST}/products/tent?variant=1")
    watch = make_watch(db_session, user, old)
    assert get_variants(client, auth_headers, old).status_code == 200
    assert change(client, auth_headers, watch, "2").status_code == 200  # cache hit
    assert len(net.calls) == 1
    other = make_product(db_session, retailer, url=f"http://{HOST}/products/other")
    other_watch = make_watch(db_session, user, other)
    resp = change(client, auth_headers, other_watch, "1")
    assert (resp.status_code, code(resp)) == (429, "rate_limited")


def test_variant_required_product_moves_to_variant(
    client, auth_headers, db_session, user, retailer, net
):
    stuck = make_product(
        db_session,
        retailer,
        url=f"http://{HOST}/products/tent",
        scrape_status="parse_failed",
        scrape_error_code="variant_required",
        scrape_error="Pick one",
    )
    watch = make_watch(db_session, user, stuck)
    body = change(client, auth_headers, watch, "1").json()
    assert body["url"] == f"http://{HOST}/products/tent?variant=1"
    assert body["scrape_status"] == "ok" and body["scrape_error_code"] is None
    assert body["title"] == "Tent — S / Red"


def test_supports_variants_flag_on_watch_list(client, auth_headers, db_session, user, retailer):
    make_watch(db_session, user, make_product(db_session, retailer))
    item = client.get("/api/v1/watches", headers=auth_headers).json()["items"][0]
    assert item["product"]["supports_variants"] is True


def test_change_variant_concurrent_watch_is_conflict(db_session, user, retailer, net, monkeypatch):
    from sqlalchemy.exc import IntegrityError

    from app.services.products import AddProductError

    a = make_product(db_session, retailer, url=f"http://{HOST}/products/tent?variant=1")
    watch = make_watch(db_session, user, a)

    def commit():
        raise IntegrityError("insert", {}, Exception("uq_watches_user_id_product_id"))

    monkeypatch.setattr(db_session, "commit", commit)
    monkeypatch.setattr(db_session, "rollback", lambda: None)
    with pytest.raises(AddProductError) as exc:
        svc.change_variant(db_session, user, watch.id, "2")
    assert (exc.value.status, exc.value.code) == (409, "already_watching")
