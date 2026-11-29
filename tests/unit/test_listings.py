import json
from decimal import Decimal

import pytest

from app.scrapers.listings import (
    MAX_SITEMAP_BYTES,
    Candidate,
    ListingParseError,
    filter_product_urls,
    parse_shopify_products,
    parse_sitemap,
    parse_structured_candidates,
)

PAGE = "https://shop.example/collections/all"
ORIGIN = "https://shop.example"


def ld(data) -> str:
    return f'<script type="application/ld+json">{json.dumps(data)}</script>'


def page(*blocks: str) -> str:
    return "<html><head>" + "".join(blocks) + "</head><body></body></html>"


def product(name="Widget", url="/products/widget", price="19.99", **extra) -> dict:
    node = {
        "@type": "Product",
        "name": name,
        "url": url,
        "image": "/img/w.png",
        "offers": {
            "@type": "Offer",
            "price": price,
            "priceCurrency": "USD",
            "availability": "https://schema.org/InStock",
        },
    }
    node.update(extra)
    return node


# --- Shopify products.json -------------------------------------------------------------


def shopify_body(*products: dict) -> str:
    return json.dumps({"products": list(products)})


def sp(handle="mug", variants=None, **extra) -> dict:
    if variants is None:
        variants = [{"id": 1, "title": "Default", "price": "19.99", "available": True}]
    return {
        "id": 9,
        "title": handle.title(),
        "handle": handle,
        "variants": variants,
        "images": [{"src": "//cdn.shopify.com/a.png"}],
        **extra,
    }


def test_shopify_single_price_has_no_variants():
    [c] = parse_shopify_products(shopify_body(sp()), ORIGIN)
    assert c.url == "https://shop.example/products/mug"
    assert c.title == "Mug"
    assert c.price == Decimal("19.99")
    assert c.price_max is None
    assert c.variants is None
    assert c.in_stock is True
    assert c.image_url == "https://cdn.shopify.com/a.png"


def test_shopify_multi_price_variants_and_stock():
    variants = [
        {"id": 1, "title": "S", "price": "20.00", "available": False},
        {"id": 2, "title": "L", "price": "35.50", "available": True},
    ]
    [c] = parse_shopify_products(shopify_body(sp(variants=variants)), ORIGIN)
    assert (c.price, c.price_max) == (Decimal("20.00"), Decimal("35.50"))
    assert [(v.id, v.title, v.price, v.in_stock) for v in c.variants] == [
        ("1", "S", Decimal("20.00"), False),
        ("2", "L", Decimal("35.50"), True),
    ]
    assert c.in_stock is True


def test_shopify_all_unavailable_and_unknown_stock():
    gone = [{"id": 1, "title": "A", "price": "5", "available": False}]
    unknown = [{"id": 1, "title": "A", "price": "5"}]
    [a] = parse_shopify_products(shopify_body(sp(variants=gone)), ORIGIN)
    [b] = parse_shopify_products(shopify_body(sp(variants=unknown)), ORIGIN)
    assert a.in_stock is False
    assert b.in_stock is None


def test_shopify_image_fallbacks_and_junk():
    featured = sp(images=None, image={"src": "https://x.example/i.png"})
    no_image = sp(handle="bare", images=[])
    got = parse_shopify_products(shopify_body(featured, no_image), ORIGIN)
    assert [c.image_url for c in got] == ["https://x.example/i.png", None]


@pytest.mark.parametrize(
    "bad",
    [
        sp(variants=[]),
        sp(variants=[{"id": 1, "title": "A", "price": "free"}]),
        sp(variants=[{"id": 1, "title": "A", "price": "0.00"}]),
        sp(variants=[{"title": "A", "price": "5"}]),
        {"title": "No handle", "variants": [{"id": 1, "price": "5"}]},
        {"handle": "no-title", "variants": [{"id": 1, "price": "5"}]},
        {"title": "T", "handle": " ", "variants": [{"id": 1, "price": "5"}]},
        {"title": "T", "handle": "h", "variants": "nope"},
        "not a dict",
    ],
)
def test_shopify_skips_unusable_products(bad):
    got = parse_shopify_products(shopify_body(bad, sp()), ORIGIN)
    assert [c.url for c in got] == ["https://shop.example/products/mug"]


@pytest.mark.parametrize("body", ["not json", "[]", '{"products": "x"}', "{}"])
def test_shopify_bad_bodies(body):
    assert parse_shopify_products(body, ORIGIN) == []


# --- structured data -------------------------------------------------------------------


def test_json_ld_products_with_urls_resolve_relative():
    html = page(ld(product()), ld(product("Gadget", "https://shop.example/products/gadget", "5")))
    got = parse_structured_candidates(html, PAGE)
    assert [c.url for c in got] == [
        "https://shop.example/products/widget",
        "https://shop.example/products/gadget",
    ]
    assert got[0].title == "Widget"
    assert got[0].price == Decimal("19.99")
    assert got[0].in_stock is True
    assert got[0].image_url == "https://shop.example/img/w.png"
    assert got[0].currency == "USD"


def test_item_list_with_full_products_and_url_only_entries():
    data = {
        "@type": "ItemList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "item": product("A", "/products/a")},
            {"@type": "ListItem", "position": 2, "url": "/products/b"},
            {"@type": "ListItem", "position": 3, "item": "https://shop.example/products/c"},
            {"@type": "ListItem", "position": 4, "item": {"@id": "/products/d"}},
            {
                "@type": "ListItem",
                "position": 5,
                "item": {"@type": "Product", "name": "E"},
                "url": "/products/e",
            },
            {
                "@type": "ListItem",
                "position": 6,
                "item": {"@type": "Product", "url": "/products/f"},
            },
            "/products/g",
            product("H", "/products/h"),
            {"@type": "ListItem", "position": 9},
            {"@type": "ListItem", "item": "javascript:alert(1)"},
            42,
        ],
    }
    got = parse_structured_candidates(page(ld(data)), PAGE)
    by_url = {c.url.rsplit("/", 1)[-1]: c for c in got}
    assert list(by_url) == ["a", "b", "c", "d", "e", "f", "g", "h"]
    assert not by_url["a"].url_only and by_url["a"].price == Decimal("19.99")
    assert by_url["b"].url_only and by_url["c"].url_only and by_url["d"].url_only
    assert by_url["e"].title == "E" and by_url["e"].price is None
    assert by_url["f"].url_only and by_url["g"].url_only
    assert by_url["h"].title == "H"


def test_item_list_nested_in_collection_page_and_graph():
    data = {
        "@type": "CollectionPage",
        "mainEntity": {"@type": "ItemList", "itemListElement": {"url": "/products/solo"}},
    }
    got = parse_structured_candidates(page(ld({"@graph": [data]})), PAGE)
    assert [c.url for c in got] == ["https://shop.example/products/solo"]


def test_products_without_url_are_skipped_when_there_are_others():
    nameless = {"@type": "Product", "url": "/products/x"}
    urlless = product("NoUrl")
    del urlless["url"]
    got = parse_structured_candidates(page(ld([urlless, nameless, product()])), PAGE)
    assert [c.url_only for c in got] == [True, False]


def test_single_product_page_without_url_is_its_own_item():
    node = product()
    del node["url"]
    [c] = parse_structured_candidates(page(ld(node)), "https://shop.example/products/widget")
    assert c.url == "https://shop.example/products/widget"
    assert c.title == "Widget"


def test_two_urlless_products_are_not_a_listing():
    a, b = product("A"), product("B")
    del a["url"], b["url"]
    assert parse_structured_candidates(page(ld([a, b])), PAGE) == []


def test_microdata_products():
    html = """
    <div itemscope itemtype="https://schema.org/Product">
      <a itemprop="url" href="/products/micro"><span itemprop="name">Micro</span></a>
      <div itemprop="offers" itemscope itemtype="https://schema.org/Offer">
        <meta itemprop="price" content="7.50"><meta itemprop="priceCurrency" content="CAD">
      </div>
    </div>"""
    [c] = parse_structured_candidates(html, PAGE)
    assert (c.url, c.title, c.price, c.currency) == (
        "https://shop.example/products/micro",
        "Micro",
        Decimal("7.50"),
        "CAD",
    )


def test_unusable_prices_keep_the_product_without_a_price():
    aggregate = product("Range", "/products/range")
    aggregate["offers"] = {"@type": "AggregateOffer", "lowPrice": "1", "highPrice": "2"}
    no_offer = product("Free", "/products/free")
    del no_offer["offers"]
    got = parse_structured_candidates(page(ld([aggregate, no_offer])), PAGE)
    assert [(c.title, c.price, c.currency) for c in got] == [
        ("Range", None, None),
        ("Free", None, None),
    ]


def test_foreign_currency_is_reported_as_such():
    euro = product("Euro", "/products/euro")
    euro["offers"]["priceCurrency"] = "EUR"
    unknown = product("Odd", "/products/odd")
    unknown["offers"] = {"@type": "Offer", "price": "5"}
    got = parse_structured_candidates(page(ld([euro, unknown])), PAGE)
    assert [c.currency for c in got] == ["EUR", "UNKNOWN"]
    assert all(c.price is None for c in got)


def test_no_structured_data():
    assert parse_structured_candidates("<html><body>hi</body></html>", PAGE) == []
    assert (
        parse_structured_candidates(page('<script type="application/ld+json">{</script>'), PAGE)
        == []
    )


def test_candidate_url_only_flag():
    assert Candidate(url="u").url_only
    assert not Candidate(url="u", title="t").url_only


# --- sitemaps --------------------------------------------------------------------------

NS = "http://www.sitemaps.org/schemas/sitemap/0.9"


def test_parse_urlset_and_index():
    urlset = f'<?xml version="1.0"?><urlset xmlns="{NS}"><url><loc> https://a.example/p/1 </loc></url><url><lastmod>x</lastmod></url><url><loc>https://a.example/p/2</loc></url></urlset>'
    index = f'<sitemapindex xmlns="{NS}"><sitemap><loc>https://a.example/s1.xml</loc></sitemap></sitemapindex>'
    assert parse_sitemap(urlset) == ("urlset", ["https://a.example/p/1", "https://a.example/p/2"])
    assert parse_sitemap(index) == ("index", ["https://a.example/s1.xml"])
    assert parse_sitemap("<urlset><url><loc>http://a.example/p/1</loc></url><other/></urlset>")[
        1
    ] == ["http://a.example/p/1"]


@pytest.mark.parametrize(
    "text",
    [
        "not xml",
        "<html></html>",
        '<!DOCTYPE x [<!ENTITY a "b">]><urlset>&a;</urlset>',
        '<!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;">]><urlset>&lol2;</urlset>',
    ],
)
def test_parse_sitemap_rejects_bad_or_hostile_xml(text):
    with pytest.raises(ListingParseError):
        parse_sitemap(text)


def test_parse_sitemap_size_cap():
    filler = "<url><loc>https://a.example/p/1</loc></url>" * (MAX_SITEMAP_BYTES // 40)
    with pytest.raises(ListingParseError, match="5 MB"):
        parse_sitemap(f"<urlset>{filler}</urlset>")


def test_filter_product_urls():
    urls = [
        "https://shop.example/products/a",
        "https://www.shop.example/product/b",
        "https://shop.example/p/c",
        "https://shop.example/dp/d",
        "https://shop.example/ip/e",
        "https://shop.example/items/f",
        "https://shop.example/about",
        "https://shop.example/products",
        "https://other.example/products/z",
        "ftp://shop.example/products/y",
        "https://shop.example/products/g",
    ]
    got = filter_product_urls(urls, "https://shop.example/", 100)
    assert [u.rsplit("/", 1)[-1] for u in got] == ["a", "b", "c", "d", "e", "f", "g"]
    assert len(filter_product_urls(urls, "https://shop.example/", 2)) == 2
