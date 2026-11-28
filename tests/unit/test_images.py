import json
from dataclasses import replace
from decimal import Decimal

import jwt
import pytest
import responses
from bs4 import BeautifulSoup

from app.config import get_settings
from app.schemas.product import IMAGE_PROXY_PREFIX, ProductRead, image_proxy_path
from app.scrapers.base import ScrapeResult, normalize_image_url
from app.scrapers.betamart import BetaMartScraper
from app.scrapers.gammagoods import GammaGoodsScraper
from app.scrapers.generic import GenericScraper
from app.scrapers.registry import detect
from app.scrapers.shopalpha import ShopAlphaScraper
from app.scrapers.shopify import ShopifyScraper
from app.scrapers.structured_data import extract_product, og_image
from app.services import images, tokens
from app.services.auth import ALGORITHM, create_access_token
from tests.unit.fetch_support import polite_fixture  # noqa: F401
from tests.unit.scraper_support import json_fixture, ld, product_ld

OFFER = '{"price": "5.00", "priceCurrency": "USD"}'


# --- normalize_image_url -------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://cdn.example/a.png", "https://cdn.example/a.png"),
        ("/img/a.png", "http://shop.example/img/a.png"),
        ("img/a.png", "http://shop.example/p/img/a.png"),
        ("//cdn.shopify.com/a.png", "http://cdn.shopify.com/a.png"),
        ("  /img/a.png ", "http://shop.example/img/a.png"),
        ("data:image/png;base64,AAAA", None),
        ("javascript:alert(1)", None),
        ("ftp://x.example/a.png", None),
        ("http://[::1/a.png", None),
        ("", None),
        ("   ", None),
        (None, None),
        (5, None),
        ("https://cdn.example/" + "a" * 2100, None),
    ],
)
def test_normalize_image_url(raw, expected):
    assert normalize_image_url(raw, "http://shop.example/p/1") == expected


def test_normalize_image_url_length_limit_boundary():
    ok = "https://c.example/" + "a" * (2048 - len("https://c.example/"))
    assert normalize_image_url(ok, "http://shop.example/") == ok
    assert normalize_image_url(ok + "a", "http://shop.example/") is None


# --- extraction ---------------------------------------------------------------------


def image_of(image_json: str) -> str | None:
    html = product_ld(OFFER, f'"name": "T", "image": {image_json}')
    return extract_product(html).image_url


@pytest.mark.parametrize(
    ("image_json", "expected"),
    [
        ('"https://c.example/a.jpg"', "https://c.example/a.jpg"),
        ('["https://c.example/a.jpg", "https://c.example/b.jpg"]', "https://c.example/a.jpg"),
        ('["", "https://c.example/b.jpg"]', "https://c.example/b.jpg"),
        ('{"@type": "ImageObject", "url": "https://c.example/o.jpg"}', "https://c.example/o.jpg"),
        (
            '{"@type": "ImageObject", "contentUrl": "https://c.example/c.jpg"}',
            "https://c.example/c.jpg",
        ),
        ('[{"@type": "ImageObject", "url": "https://c.example/l.jpg"}]', "https://c.example/l.jpg"),
        ('""', None),
        ("42", None),
        ("{}", None),
    ],
)
def test_json_ld_image_shapes(image_json, expected):
    assert image_of(image_json) == expected


def test_json_ld_without_image():
    assert extract_product(product_ld(OFFER)).image_url is None


def test_microdata_image():
    html = """
    <div itemscope itemtype="https://schema.org/Product">
      <span itemprop="name">Thing</span>
      <img itemprop="image" src="/img/thing.png">
      <div itemprop="offers" itemscope itemtype="https://schema.org/Offer">
        <meta itemprop="price" content="5.00"><meta itemprop="priceCurrency" content="USD">
      </div>
    </div>"""
    assert extract_product(html).image_url == "/img/thing.png"


def test_microdata_image_object():
    html = """
    <div itemscope itemtype="https://schema.org/Product">
      <span itemprop="name">Thing</span>
      <div itemprop="image" itemscope itemtype="https://schema.org/ImageObject">
        <meta itemprop="contentUrl" content="https://c.example/m.png">
      </div>
      <div itemprop="offers" itemscope itemtype="https://schema.org/Offer">
        <meta itemprop="price" content="5.00"><meta itemprop="priceCurrency" content="USD">
      </div>
    </div>"""
    assert extract_product(html).image_url == "https://c.example/m.png"


def test_duplicate_nodes_take_first_image():
    first = ld(
        '{"@type": "Product", "name": "T", "offers": {"price": "5.00", "priceCurrency": "USD"}}'
    )
    microdata = """
    <div itemscope itemtype="https://schema.org/Product">
      <span itemprop="name">T</span><img itemprop="image" src="https://c.example/x.png">
      <div itemprop="offers" itemscope itemtype="https://schema.org/Offer">
        <meta itemprop="price" content="5.00"><meta itemprop="priceCurrency" content="USD">
      </div>
    </div>"""
    assert extract_product(first + microdata).image_url == "https://c.example/x.png"


def test_og_image():
    soup = BeautifulSoup('<meta property="og:image" content=" /og.png ">', "html.parser")
    assert og_image(soup) == "/og.png"
    assert og_image(BeautifulSoup("<html></html>", "html.parser")) is None
    assert og_image(BeautifulSoup('<meta property="og:image" content=" ">', "html.parser")) is None


def test_generic_prefers_structured_data_then_og_image():
    og = '<meta property="og:image" content="/og.png">'
    with_img = product_ld(OFFER, '"name": "T", "image": "https://c.example/ld.png"')
    assert GenericScraper().parse(og + with_img).image_url == "https://c.example/ld.png"
    assert GenericScraper().parse(og + product_ld(OFFER)).image_url == "/og.png"
    assert GenericScraper().parse(product_ld(OFFER)).image_url is None


@responses.activate
def test_generic_scrape_resolves_relative_image():
    url = "http://shop.example/p/1"
    html = '<meta property="og:image" content="/og.png">' + product_ld(OFFER)
    responses.get("http://shop.example/robots.txt", status=404)
    responses.get(url, body=html, content_type="text/html")
    result = GenericScraper().scrape(url, domain="shop.example", rate_limit_seconds=1)
    assert result.image_url == "http://shop.example/og.png"


@responses.activate
def test_generic_scrape_drops_data_uri_image():
    url = "http://shop.example/p/1"
    html = product_ld(OFFER, '"name": "T", "image": "data:image/png;base64,AAAA"')
    responses.get("http://shop.example/robots.txt", status=404)
    responses.get(url, body=html, content_type="text/html")
    result = GenericScraper().scrape(url, domain="shop.example", rate_limit_seconds=1)
    assert result.image_url is None


@responses.activate
def test_detect_generic_path_resolves_image():
    url = "http://newshop.example/p/1"
    html = '<meta property="og:image" content="//img.example/o.png">' + product_ld(OFFER)
    responses.get("http://newshop.example/robots.txt", status=404)
    responses.get(url, body=html, content_type="text/html")
    detection = detect(url, domain="newshop.example", rate_limit_seconds=1)
    assert detection.result.image_url == "http://img.example/o.png"


def test_shopalpha_json_ld_image():
    html = ld(
        json.dumps(
            {
                "@type": "Product",
                "name": "T",
                "image": "http://shopalpha.mock:8080/images/1001.png",
                "offers": {
                    "price": "5.00",
                    "priceCurrency": "USD",
                    "availability": "https://schema.org/InStock",
                },
            }
        )
    )
    assert ShopAlphaScraper().parse(html).image_url == "http://shopalpha.mock:8080/images/1001.png"


BETAMART_HTML = """<html><head>{head}</head><body>
<div id="product" data-sku="BM-1" data-price="5.00" data-currency="USD" data-stock="in_stock">
<h1 data-title>T</h1></div></body></html>"""


def test_betamart_og_image():
    head = '<meta property="og:image" content="http://betamart.mock:8080/images/1.png">'
    result = BetaMartScraper().parse(BETAMART_HTML.format(head=head))
    assert result.image_url == "http://betamart.mock:8080/images/1.png"
    assert BetaMartScraper().parse(BETAMART_HTML.format(head="")).image_url is None


GAMMA_HTML = """<div class="product">{img}<h1 class="product-title">T</h1>
<span class="price">$5.00</span><p class="stock-status">In stock</p></div>"""


def test_gammagoods_image():
    img = '<img class="product-image" src="http://gammagoods.mock:8080/images/1.png">'
    result = GammaGoodsScraper().parse(GAMMA_HTML.format(img=img))
    assert result.image_url == "http://gammagoods.mock:8080/images/1.png"
    assert GammaGoodsScraper().parse(GAMMA_HTML.format(img="")).image_url is None
    no_src = '<img class="product-image">'
    assert GammaGoodsScraper().parse(GAMMA_HTML.format(img=no_src)).image_url is None


def shopify(body: dict, variant: str | None = None) -> ScrapeResult:
    return ShopifyScraper().parse_product_json(json.dumps(body), variant=variant)


SHOPIFY = {
    "title": "Hat",
    "variants": [
        {"id": 1, "price": 1000, "available": True, "sku": "H1"},
        {"id": 2, "price": 1000, "available": True, "sku": "H2", "featured_image": None},
    ],
}


def test_shopify_variant_featured_image_wins():
    body = {
        **SHOPIFY,
        "featured_image": "//cdn.shopify.com/p.png",
        "variants": [
            {"id": 1, "price": 1000, "featured_image": {"src": "//cdn.shopify.com/v1.png"}},
            {"id": 2, "price": 1000},
        ],
    }
    assert shopify(body, variant="1").image_url == "//cdn.shopify.com/v1.png"
    assert shopify(body, variant="2").image_url == "//cdn.shopify.com/p.png"


def test_shopify_product_featured_and_images_shapes():
    assert shopify({**SHOPIFY, "featured_image": "//c.shopify.com/f.png"}).image_url == (
        "//c.shopify.com/f.png"
    )
    assert shopify({**SHOPIFY, "featured_image": {"src": "https://c/j.png"}}).image_url == (
        "https://c/j.png"
    )
    assert shopify({**SHOPIFY, "images": ["//c.shopify.com/i0.png", "//x/i1.png"]}).image_url == (
        "//c.shopify.com/i0.png"
    )
    assert shopify({**SHOPIFY, "images": [{"src": "https://c/js.png"}]}).image_url == (
        "https://c/js.png"
    )
    assert shopify({**SHOPIFY, "images": []}).image_url is None
    assert shopify(SHOPIFY).image_url is None


@responses.activate
def test_shopify_scrape_adds_scheme_to_protocol_relative_image():
    body = json.loads(json_fixture("shopify_single_variant.json"))
    body["featured_image"] = "//cdn.shopify.com/s/hat.png"
    responses.get("https://store.example/robots.txt", status=404)
    responses.get(
        "https://store.example/products/hat.js",
        body=json.dumps(body),
        content_type="text/javascript",
    )
    result = ShopifyScraper().scrape(
        "https://store.example/products/hat", domain="store.example", rate_limit_seconds=1
    )
    assert result.image_url == "https://cdn.shopify.com/s/hat.png"


# --- persistence --------------------------------------------------------------------


def test_add_product_sets_image_url(db_session, user, seed_retailers, monkeypatch):
    from app.services import products as svc

    monkeypatch.setattr(
        svc,
        "scrape",
        lambda u, s, **kw: ScrapeResult(
            Decimal("5"), True, "T", "X", image_url="http://i.example/a.png"
        ),
    )
    product, _, _ = svc.add_product_for_user(db_session, user, "http://shopalpha.mock:8080/items/9")
    assert product.image_url == "http://i.example/a.png"


def test_scrape_updates_image_but_never_clears(db_session, seed_retailers, monkeypatch):
    from sqlalchemy import select

    from app.models import Product, Retailer
    from app.services import scrape_runs

    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "shopalpha.mock"))
    product = Product(retailer=retailer, url="http://shopalpha.mock:8080/items/7", title="T")
    db_session.add(product)
    db_session.commit()
    monkeypatch.setattr(scrape_runs.alerts, "evaluate_watches", lambda *a: [])
    current = ScrapeResult(Decimal("5"), True, "T", "X", image_url="http://i.example/1.png")
    monkeypatch.setattr(scrape_runs, "scrape", lambda *a, **k: current)

    scrape_runs._scrape_product(db_session, product.id)
    assert product.image_url == "http://i.example/1.png"
    current = replace(current, image_url="http://i.example/2.png")
    scrape_runs._scrape_product(db_session, product.id)
    assert product.image_url == "http://i.example/2.png"
    current = replace(current, image_url=None)
    scrape_runs._scrape_product(db_session, product.id)
    assert product.image_url == "http://i.example/2.png"


# --- tokens and schema ----------------------------------------------------------------


def test_image_token_round_trip_has_no_expiry():
    token = tokens.create_image_token("http://i.example/a.png")
    claims = jwt.decode(token, options={"verify_signature": False})
    assert claims["aud"] == "pricewatch:image"
    assert "exp" not in claims
    assert tokens.read_image_token(token) == "http://i.example/a.png"


def test_image_token_cross_rejection(user):
    token = tokens.create_image_token("http://i.example/a.png")
    from app.services.auth import decode_access_token

    with pytest.raises(Exception):  # noqa: B017
        decode_access_token(token)
    for other in (
        create_access_token(user),
        tokens.create_unsubscribe_token(1),
        tokens.create_verify_token(user),
        "garbage",
    ):
        with pytest.raises(tokens.InvalidToken):
            tokens.read_image_token(other)
    with pytest.raises(tokens.InvalidToken):
        tokens.read_verify_token(token)
    with pytest.raises(tokens.InvalidToken):
        tokens.read_unsubscribe_token(token)


def test_image_token_requires_string_url():
    for claim in (5, ""):
        forged = jwt.encode(
            {"u": claim, "aud": tokens.IMAGE_AUD}, get_settings().JWT_SECRET, algorithm=ALGORITHM
        )
        with pytest.raises(tokens.InvalidToken):
            tokens.read_image_token(forged)


def test_image_proxy_path_is_idempotent():
    assert image_proxy_path(None) is None
    path = image_proxy_path("http://i.example/a.png")
    assert path.startswith(IMAGE_PROXY_PREFIX)
    assert (
        tokens.read_image_token(path.removeprefix(IMAGE_PROXY_PREFIX)) == "http://i.example/a.png"
    )
    assert image_proxy_path(path) == path


def test_product_read_never_exposes_raw_url(db_session, seed_retailers):
    from sqlalchemy import select

    from app.models import Product, Retailer

    retailer = db_session.scalar(select(Retailer).where(Retailer.domain == "shopalpha.mock"))
    product = Product(
        retailer=retailer,
        url="http://shopalpha.mock:8080/items/5",
        title="T",
        image_url="http://i.example/a.png",
        scrape_status="ok",
    )
    db_session.add(product)
    db_session.flush()
    first = ProductRead.model_validate(product)
    assert first.image_url.startswith("/api/v1/images/")
    assert "i.example" not in first.image_url
    assert ProductRead.model_validate(first.model_dump()).image_url == first.image_url
    product.image_url = None
    assert ProductRead.model_validate(product).image_url is None


# --- proxy service --------------------------------------------------------------------

IMG = "http://img.example/a.png"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


@pytest.fixture(autouse=True)
def _clear_cache():
    images.image_cache.clear()
    yield
    images.image_cache.clear()


@responses.activate
def test_fetch_image_ok_sends_user_agent_and_strips_params():
    responses.get(IMG, body=PNG, content_type="image/PNG; charset=binary")
    image = images.fetch_image(IMG)
    assert (image.body, image.content_type) == (PNG, "image/png")
    assert responses.calls[0].request.headers["User-Agent"] == get_settings().SCRAPER_USER_AGENT
    assert len(responses.calls) == 1  # no robots.txt


@responses.activate
@pytest.mark.parametrize(
    "ctype", ["image/jpeg", "image/png", "image/webp", "image/gif", "image/avif"]
)
def test_allowed_types(ctype):
    responses.get(IMG, body=PNG, content_type=ctype)
    assert images.fetch_image(IMG).content_type == ctype


@responses.activate
@pytest.mark.parametrize(
    "ctype", ["image/svg+xml", "text/html", "application/octet-stream", "image/bmp", ""]
)
def test_disallowed_types(ctype):
    responses.get(IMG, body=b"<svg/>", headers={"Content-Type": ctype})
    with pytest.raises(images.ImageFetchError):
        images.fetch_image(IMG)


@responses.activate
def test_size_cap_on_stream_and_content_length(monkeypatch):
    monkeypatch.setenv("IMAGE_PROXY_MAX_BYTES", "100")
    get_settings.cache_clear()
    try:
        responses.get(IMG, body=b"x" * 101, content_type="image/png")
        with pytest.raises(images.ImageFetchError, match="too large"):
            images.fetch_image(IMG)
        responses.replace(
            responses.GET,
            IMG,
            body=b"x" * 50,
            content_type="image/png",
            headers={"Content-Length": "5000"},
        )
        with pytest.raises(images.ImageFetchError, match="too large"):
            images.fetch_image(IMG)
        responses.replace(responses.GET, IMG, body=b"x" * 100, content_type="image/png")
        assert len(images.fetch_image(IMG).body) == 100
    finally:
        get_settings.cache_clear()


@responses.activate
def test_empty_body_and_bad_status():
    responses.get(IMG, body=b"", content_type="image/png")
    with pytest.raises(images.ImageFetchError):
        images.fetch_image(IMG)
    responses.replace(responses.GET, IMG, body=PNG, content_type="image/png", status=404)
    with pytest.raises(images.ImageFetchError, match="404"):
        images.fetch_image(IMG)


@responses.activate
def test_network_error_is_wrapped():
    import requests

    responses.get(IMG, body=requests.ConnectionError("boom"))
    with pytest.raises(images.ImageFetchError):
        images.fetch_image(IMG)


@responses.activate
def test_read_error_is_wrapped(monkeypatch):
    import requests

    def boom(self, *a, **k):
        raise requests.ConnectionError("dropped")
        yield b""  # pragma: no cover

    responses.get(IMG, body=PNG, content_type="image/png")
    monkeypatch.setattr(requests.Response, "iter_content", boom)
    with pytest.raises(images.ImageFetchError):
        images.fetch_image(IMG)


@responses.activate
def test_redirects_followed_and_limited():
    responses.get(IMG, status=302, headers={"Location": "/b.png"})
    responses.get("http://img.example/b.png", body=PNG, content_type="image/png")
    assert images.fetch_image(IMG).body == PNG

    for i in range(5):
        responses.get(
            f"http://loop.example/{i}.png", status=302, headers={"Location": f"/{i + 1}.png"}
        )
    with pytest.raises(images.ImageFetchError, match="redirects"):
        images.fetch_image("http://loop.example/0.png")
    assert len([c for c in responses.calls if "loop.example" in c.request.url]) == 4


@responses.activate
def test_redirect_to_private_ip_rejected(fake_dns):
    fake_dns["internal.example"] = ["10.0.0.5"]
    responses.get(IMG, status=302, headers={"Location": "http://internal.example/x.png"})
    responses.get("http://internal.example/x.png", body=PNG, content_type="image/png")
    with pytest.raises(images.ImageFetchError, match="private"):
        images.fetch_image(IMG)
    assert all("internal.example" not in c.request.url for c in responses.calls)


def test_private_and_invalid_urls_rejected_before_request():
    for url in ("http://127.0.0.1/a.png", "http://localhost/a.png", "ftp://x.example/a.png"):
        with pytest.raises(images.ImageFetchError):
            images.fetch_image(url)


@responses.activate
def test_cache_hit_skips_upstream():
    responses.get(IMG, body=PNG, content_type="image/png")
    images.fetch_image(IMG)
    images.fetch_image(IMG)
    assert len(responses.calls) == 1


def test_lru_evicts_least_recently_used_and_respects_budget():
    cache = images.ImageCache(budget=10)
    img = lambda n: images.Image(b"x" * n, "image/png")  # noqa: E731
    cache.put("a", img(4))
    cache.put("b", img(4))
    assert cache.get("a") is not None  # a is now most recent
    cache.put("c", img(4))  # 12 > 10: evict b
    assert cache.get("b") is None
    assert cache.get("a") is not None
    assert cache.get("c") is not None
    cache.put("a", img(2))  # replace shrinks the total
    cache.put("huge", img(11))  # larger than the whole budget: not cached
    assert cache.get("huge") is None
    assert cache.get("a").body == b"xx"
    cache.clear()
    assert cache.get("a") is None
