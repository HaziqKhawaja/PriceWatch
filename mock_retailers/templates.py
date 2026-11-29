"""HTML rendering for each mock store (plain f-strings, everything escaped)."""

import hashlib
import json
import struct
import zlib
from decimal import Decimal
from functools import lru_cache
from html import escape

from mock_retailers.catalog import CATALOG, ITEM_IDS, SKU_PREFIX, STORE_NAMES, currency_of
from mock_retailers.pricing import quote

NOT_FOUND_HTML = (
    "<!doctype html><html><head><title>Not found</title></head>"
    "<body><h1>404 - Page not found</h1><p>The page you requested does not exist.</p></body></html>"
)


IMAGE_SIZE = 240


@lru_cache(maxsize=64)
def product_png(store_key: str, item_id: int) -> bytes:
    """A solid-colour PNG whose colour is derived from the store and item id."""
    r, g, b = hashlib.sha256(f"{store_key}:{item_id}".encode()).digest()[:3]

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", IMAGE_SIZE, IMAGE_SIZE, 8, 2, 0, 0, 0)
    row = b"\x00" + bytes((r, g, b)) * IMAGE_SIZE
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(row * IMAGE_SIZE))
        + chunk(b"IEND", b"")
    )


def sku(store_key: str, item_id: int) -> str:
    return f"{SKU_PREFIX[store_key]}-{item_id}"


def _money(value: Decimal) -> str:
    return f"${value:,.2f}"


def _was(price: Decimal) -> Decimal:
    return (price * Decimal("1.18")).quantize(Decimal("0.01"))


def _related(store_key: str, item_id: int, tick: int) -> list[tuple[int, str, Decimal]]:
    out = []
    for other in ITEM_IDS:
        if other != item_id and len(out) < 3:
            p, _ = quote(store_key, other, tick)
            out.append((other, CATALOG[store_key][other].title, p))
    return out


def _page(store_key: str, title: str, head_extra: str, body: str) -> str:
    name = STORE_NAMES[store_key]
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f"<title>{escape(title)} | {name}</title>{head_extra}</head><body>{body}</body></html>"
    )


def render_shopalpha(item_id: int, tick: int, image_base: str = "") -> str:
    item = CATALOG["shopalpha"][item_id]
    price, in_stock = quote("shopalpha", item_id, tick)
    ld = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": item.title,
        "sku": sku("shopalpha", item_id),
        "image": f"{image_base}/images/{item_id}.png",
        "offers": {
            "@type": "Offer",
            "price": f"{price:.2f}",
            "priceCurrency": currency_of("shopalpha", item_id),
            "availability": "https://schema.org/" + ("InStock" if in_stock else "OutOfStock"),
        },
    }
    # Escape "<" so a title can never terminate the script element.
    ld_json = json.dumps(ld, indent=1).replace("<", "\\u003c")
    related = "".join(
        f'<li><a href="/items/{i}">{escape(t)}</a> <em>{_money(p)}</em></li>'
        for i, t, p in _related("shopalpha", item_id, tick)
    )
    body = f"""
<header><a href="/">ShopAlpha</a> <nav><a href="#">Deals</a> <a href="#">New</a>
<a href="#">Support</a></nav><p>Free shipping on orders over $35!</p></header>
<p><a href="/">Home</a> &gt; <a href="#">Catalog</a> &gt; {escape(item.title)}</p>
<main>
<h1>{escape(item.title)}</h1>
<p>Was {_money(_was(price))} - limited time offer. Financing from $12.00/mo.</p>
<p>{"Available now." if in_stock else "Currently unavailable."}</p>
<h2>Customers also viewed</h2><ul>{related}</ul>
</main>
<footer>&copy; ShopAlpha. Gift cards from $10.00.</footer>
"""
    head = f'<script type="application/ld+json">\n{ld_json}\n</script>'
    return _page("shopalpha", item.title, head, body)


def render_betamart(item_id: int, tick: int, image_base: str = "") -> str:
    item = CATALOG["betamart"][item_id]
    price, in_stock = quote("betamart", item_id, tick)
    stock = "in_stock" if in_stock else "out_of_stock"
    related = "".join(
        f'<li data-related-price="{p:.2f}"><a href="/items/{i}">{escape(t)}</a> '
        f"<span>{_money(p)}</span></li>"
        for i, t, p in _related("betamart", item_id, tick)
    )
    body = f"""
<div class="topbar">Spend $75.00 and get free returns</div>
<nav><a href="/">BetaMart</a> | <a href="#">Departments</a> | <a href="#">Clearance</a></nav>
<p><a href="/">Home</a> / <a href="#">Shop</a> / {escape(item.title)}</p>
<div id="product" data-sku="{sku("betamart", item_id)}" data-price="{price:.2f}"
     data-currency="USD" data-stock="{stock}">
  <h1 data-title>{escape(item.title)}</h1>
  <p>List price <s>{_money(_was(price))}</s></p>
  <p>{"Ships in 1-2 days" if in_stock else "Notify me when back in stock"}</p>
</div>
<section><h2>You may also like</h2><ul>{related}</ul></section>
<footer>BetaMart Rewards: earn $5.00 per $100.00 spent.</footer>
"""
    head = f'<meta property="og:image" content="{escape(image_base)}/images/{item_id}.png">'
    return _page("betamart", item.title, head, body)


def render_gammagoods(item_id: int, tick: int, image_base: str = "") -> str:
    item = CATALOG["gammagoods"][item_id]
    price, in_stock = quote("gammagoods", item_id, tick)
    related = "".join(
        f'<li><a href="/items/{i}">{escape(t)}</a> '
        f'<span class="price-small">{_money(p)}</span></li>'
        for i, t, p in _related("gammagoods", item_id, tick)
    )
    body = f"""
<div class="banner">Free shipping over $50.00 &bull; Extended warranty from $9.99</div>
<ul class="breadcrumbs"><li><a href="/">Home</a></li><li><a href="#">Products</a></li></ul>
<div class="product">
  <img class="product-image" src="{escape(image_base)}/images/{item_id}.png" alt="">
  <h1 class="product-title">{escape(item.title)}</h1>
  <span class="sku">{sku("gammagoods", item_id)}</span>
  <span class="was-price">{_money(_was(price))}</span>
  <span class="price">{_money(price)}</span>
  <p class="stock-status">{"In stock" if in_stock else "Out of stock"}</p>
</div>
<div class="related"><h2>Related products</h2><ul>{related}</ul></div>
<footer>GammaGoods &copy; all rights reserved.</footer>
"""
    return _page("gammagoods", item.title, "", body)


def _ld_script(data: dict) -> str:
    # Escape "<" so a title can never terminate the script element.
    payload = json.dumps(data, indent=1).replace("<", "\\u003c")
    return f'<script type="application/ld+json">\n{payload}\n</script>'


def render_catalog(store_key: str, tick: int, origin: str) -> str:
    """A listing page for discovery. shopalpha publishes full Products in a JSON-LD ItemList;
    betamart lists only URLs (discovery then scrapes each product page)."""
    elements = []
    for position, item_id in enumerate(ITEM_IDS, start=1):
        url = f"{origin}/items/{item_id}"
        if store_key == "shopalpha":
            item = CATALOG[store_key][item_id]
            price, in_stock = quote(store_key, item_id, tick)
            product = {
                "@type": "Product",
                "name": item.title,
                "url": url,
                "image": f"{origin}/images/{item_id}.png",
                "offers": {
                    "@type": "Offer",
                    "price": f"{price:.2f}",
                    "priceCurrency": currency_of(store_key, item_id),
                    "availability": "https://schema.org/"
                    + ("InStock" if in_stock else "OutOfStock"),
                },
            }
            elements.append({"@type": "ListItem", "position": position, "item": product})
        else:
            elements.append({"@type": "ListItem", "position": position, "url": url})
    ld = {"@context": "https://schema.org", "@type": "ItemList", "itemListElement": elements}
    links = "".join(
        f'<li><a href="/items/{i}">{escape(CATALOG[store_key][i].title)}</a></li>' for i in ITEM_IDS
    )
    body = f"<main><h1>Catalog</h1><ul>{links}</ul></main>"
    return _page(store_key, "Catalog", _ld_script(ld), body)


def render_gammagoods_home() -> str:
    """A plain homepage with no structured data (discovery falls back to the sitemap)."""
    links = "".join(
        f'<li><a href="/items/{i}">{escape(CATALOG["gammagoods"][i].title)}</a></li>'
        for i in ITEM_IDS
    )
    body = f"<main><h1>GammaGoods</h1><p>Welcome. Browse our range.</p><ul>{links}</ul></main>"
    return _page("gammagoods", "Home", "", body)


SITEMAP_IMAGE_NS = "http://www.google.com/schemas/sitemap-image/1.1"


def render_gammagoods_sitemap(origin: str) -> str:
    """Every other item carries an image title and image, so live discovery shows both
    sitemap titles and titles derived from the URL slug."""
    entries = f"<url><loc>{escape(origin)}/about</loc></url>"
    for n, item_id in enumerate(ITEM_IDS):
        image = ""
        if n % 2 == 0:
            title = escape(CATALOG["gammagoods"][item_id].title)
            image = (
                f"<image:image><image:loc>{escape(origin)}/images/{item_id}.png</image:loc>"
                f"<image:title>{title}</image:title></image:image>"
            )
        entries += f"<url><loc>{escape(origin)}/items/{item_id}</loc>{image}</url>"
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        f'xmlns:image="{SITEMAP_IMAGE_NS}">{entries}</urlset>'
    )


RENDERERS = {
    "shopalpha": render_shopalpha,
    "betamart": render_betamart,
    "gammagoods": render_gammagoods,
}
