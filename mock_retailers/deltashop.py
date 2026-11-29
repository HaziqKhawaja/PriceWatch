"""deltashop.mock: a Shopify-shaped store (products.json, collections, <handle>.js).

Not seeded as a retailer in the app, so it exercises discovery on a brand-new domain.
Prices are static; products.json uses decimal strings, the .js endpoint uses cents.
"""

import json
from dataclasses import dataclass
from decimal import Decimal
from html import escape

STORE_NAME = "DeltaShop"


@dataclass(frozen=True)
class Variant:
    variant_id: int
    title: str
    price: Decimal
    available: bool


@dataclass(frozen=True)
class Product:
    item_id: int
    handle: str
    title: str
    variants: tuple[Variant, ...]


def _product(item_id: int, handle: str, title: str, rows: list[tuple[str, str, bool]]) -> Product:
    variants = tuple(
        Variant(item_id * 100 + n, name, Decimal(price), available)
        for n, (name, price, available) in enumerate(rows, start=1)
    )
    return Product(item_id, handle, title, variants)


PRODUCTS: dict[str, Product] = {
    p.handle: p
    for p in (
        _product(
            2001, "ridge-trail-backpack", "Ridge Trail Backpack", [("Default", "59.00", True)]
        ),
        _product(
            2002,
            "cedar-wool-beanie",
            "Cedar Wool Beanie",
            [("Gray", "24.00", True), ("Navy", "24.00", True)],
        ),
        _product(
            2003,
            "summit-fleece-jacket",
            "Summit Fleece Jacket",
            [
                ("S", "89.00", True),
                ("M", "89.00", True),
                ("L", "94.00", True),
                ("XL", "99.00", False),
            ],
        ),
        _product(2004, "harbor-canvas-tote", "Harbor Canvas Tote", [("Default", "32.50", True)]),
        _product(
            2005,
            "alpine-trail-shoes",
            "Alpine Trail Shoes",
            [("8", "119.00", True), ("10", "119.00", False), ("12", "129.00", True)],
        ),
        _product(2006, "ember-camp-mug", "Ember Camp Mug", [("Default", "18.00", True)]),
    )
}

COLLECTIONS: dict[str, tuple[str, ...]] = {
    "all": tuple(PRODUCTS),
    "outerwear": ("summit-fleece-jacket", "alpine-trail-shoes"),
    "camp": ("ridge-trail-backpack", "ember-camp-mug"),
}


def _image(origin: str, product: Product) -> str:
    return f"{origin}/images/{product.item_id}.png"


def products_json(handles: tuple[str, ...], origin: str, limit: int) -> dict:
    products = [PRODUCTS[h] for h in handles][:limit]
    return {
        "products": [
            {
                "id": p.item_id,
                "title": p.title,
                "handle": p.handle,
                "variants": [
                    {
                        "id": v.variant_id,
                        "title": v.title,
                        "price": f"{v.price:.2f}",
                        "available": v.available,
                        "sku": f"DS-{v.variant_id}",
                    }
                    for v in p.variants
                ],
                "images": [{"src": _image(origin, p)}],
            }
            for p in products
        ]
    }


def product_js(product: Product, origin: str) -> dict:
    """The /products/<handle>.js shape ShopifyScraper reads: prices in cents."""
    image = _image(origin, product)
    return {
        "id": product.item_id,
        "title": product.title,
        "handle": product.handle,
        "featured_image": image,
        "images": [image],
        "variants": [
            {
                "id": v.variant_id,
                "title": v.title,
                "price": int(v.price * 100),
                "available": v.available,
                "sku": f"DS-{v.variant_id}",
                "featured_image": None,
            }
            for v in product.variants
        ],
    }


def sitemap_index_xml(origin: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"<sitemap><loc>{origin}/sitemap_products_1.xml</loc></sitemap></sitemapindex>"
    )


def sitemap_products_xml(origin: str) -> str:
    """Shopify-style product sitemap: each `<url>` carries `<image:image>` loc and title."""
    entries = "".join(
        f"<url><loc>{origin}/products/{p.handle}</loc>"
        f"<image:image><image:loc>{_image(origin, p)}</image:loc>"
        f"<image:title>{escape(p.title)}</image:title></image:image></url>"
        for p in PRODUCTS.values()
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        'xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">'
        f"{entries}</urlset>"
    )


def _page(title: str, body: str) -> str:
    # cdn.shopify.com and og:price:currency are the markers discovery looks for.
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f"<title>{escape(title)} | {STORE_NAME}</title>"
        '<link rel="preconnect" href="https://cdn.shopify.com">'
        '<meta property="og:price:currency" content="USD">'
        f"</head><body><header><a href='/'>{STORE_NAME}</a></header>{body}</body></html>"
    )


def _from(product: Product) -> str:
    return f"{min(v.price for v in product.variants):,.2f}"


def collection_html(handle: str, handles: tuple[str, ...]) -> str:
    cards = "".join(
        f'<li class="grid__item"><a href="/products/{p.handle}">{escape(p.title)}</a> '
        f"<span>From ${_from(p)}</span></li>"
        for p in (PRODUCTS[h] for h in handles)
    )
    return _page(handle.title(), f"<main><h1>{escape(handle.title())}</h1><ul>{cards}</ul></main>")


def storefront_html() -> str:
    return collection_html("all", COLLECTIONS["all"]).replace(
        "<h1>All</h1>", "<h1>Welcome to DeltaShop</h1>"
    )


def product_html(product: Product) -> str:
    options = "".join(
        f'<option value="{v.variant_id}">{escape(v.title)} - ${v.price:,.2f}</option>'
        for v in product.variants
    )
    ld = json.dumps({"@context": "https://schema.org", "@type": "Organization", "name": STORE_NAME})
    return _page(
        product.title,
        f"<main><h1>{escape(product.title)}</h1><select>{options}</select>"
        f'<script type="application/ld+json">{ld}</script></main>',
    )
