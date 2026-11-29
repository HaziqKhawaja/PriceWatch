"""Mock retailers: three stores with distinct markup plus a Shopify-shaped fourth
(deltashop.mock), selected by Host header."""

import os
import time

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response

from mock_retailers import deltashop
from mock_retailers.catalog import CATALOG
from mock_retailers.templates import (
    NOT_FOUND_HTML,
    RENDERERS,
    product_png,
    render_catalog,
    render_gammagoods_home,
    render_gammagoods_sitemap,
)

app = FastAPI(title="mock-retailers")

PORT = 8080
ROBOTS_TXT = "User-agent: *\nDisallow: /private/\n"
HOSTS = {f"{key}.mock": key for key in CATALOG}
DELTA_HOST = "deltashop.mock"
SHOPIFY_LIMIT = 250


def _tick(override: int | None) -> int:
    if override is not None:
        return override
    seconds = max(1, int(os.environ.get("MOCK_TICK_SECONDS", "300")))
    return int(time.time() // seconds)


def _host(request: Request) -> str:
    return request.headers.get("host", "").rsplit(":", 1)[0].lower()


def _store_from_host(request: Request) -> str | None:
    return HOSTS.get(_host(request))


def _is_delta(request: Request) -> bool:
    return _host(request) == DELTA_HOST


def _not_found() -> HTMLResponse:
    return HTMLResponse(NOT_FOUND_HTML, status_code=404)


def _render(
    store: str | None, item_id: str, tick: int | None, image_base: str = ""
) -> HTMLResponse:
    if store is None or not item_id.isdigit() or int(item_id) not in CATALOG[store]:
        return _not_found()
    return HTMLResponse(RENDERERS[store](int(item_id), _tick(tick), image_base))


def _origin(request: Request) -> str:
    """Absolute origin the client used, so image URLs are fetchable from other containers."""
    return f"{request.url.scheme}://{request.headers.get('host', request.url.netloc)}"


def _delta_image(name: str) -> Response:
    item_id = name.removesuffix(".png")
    if not item_id.isdigit() or int(item_id) not in {
        p.item_id for p in deltashop.PRODUCTS.values()
    }:
        return _not_found()
    return Response(product_png(DELTA_HOST, int(item_id)), media_type="image/png")


def _image(store: str | None, name: str) -> Response:
    item_id = name.removesuffix(".png")
    if store is None or not item_id.isdigit() or int(item_id) not in CATALOG[store]:
        return _not_found()
    return Response(product_png(store, int(item_id)), media_type="image/png")


def _listing(store: str | None) -> JSONResponse:
    if store is None:
        return JSONResponse({"detail": "unknown store"}, status_code=404)
    return JSONResponse(
        [
            {
                "item_id": item_id,
                "title": item.title,
                "url": f"http://{store}.mock:{PORT}/items/{item_id}",
            }
            for item_id, item in CATALOG[store].items()
        ]
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots(request: Request) -> PlainTextResponse:
    if _store_from_host(request) == "gammagoods" or _is_delta(request):  # these advertise one
        return PlainTextResponse(f"{ROBOTS_TXT}Sitemap: {_origin(request)}/sitemap.xml\n")
    return PlainTextResponse(ROBOTS_TXT)


@app.get("/", response_class=HTMLResponse)
def home(request: Request, tick: int | None = None) -> HTMLResponse:
    if _is_delta(request):
        return HTMLResponse(deltashop.storefront_html())
    store = _store_from_host(request)
    if store == "gammagoods":
        return HTMLResponse(render_gammagoods_home())
    if store in ("shopalpha", "betamart"):
        # Site suggestions point at the homepage (SPEC 19.11): it lists the catalog.
        return HTMLResponse(render_catalog(store, _tick(tick), _origin(request)))
    return _not_found()


@app.get("/catalog", response_class=HTMLResponse)
def catalog(request: Request, tick: int | None = None) -> HTMLResponse:
    store = _store_from_host(request)
    if store not in ("shopalpha", "betamart"):
        return _not_found()
    return HTMLResponse(render_catalog(store, _tick(tick), _origin(request)))


@app.get("/sitemap.xml")
def sitemap(request: Request) -> Response:
    if _is_delta(request):  # Shopify-style: an index pointing at the product sitemap
        return Response(deltashop.sitemap_index_xml(_origin(request)), media_type="application/xml")
    if _store_from_host(request) != "gammagoods":
        return _not_found()
    return Response(render_gammagoods_sitemap(_origin(request)), media_type="application/xml")


@app.get("/sitemap_products_1.xml")
def delta_sitemap_products(request: Request) -> Response:
    if not _is_delta(request):
        return _not_found()
    return Response(deltashop.sitemap_products_xml(_origin(request)), media_type="application/xml")


@app.get("/products.json")
def delta_products(request: Request, limit: int = SHOPIFY_LIMIT) -> JSONResponse:
    if not _is_delta(request):
        return JSONResponse({"detail": "not found"}, status_code=404)
    body = deltashop.products_json(deltashop.COLLECTIONS["all"], _origin(request), limit)
    return JSONResponse(body)


@app.get("/collections/{handle}", response_class=HTMLResponse)
def delta_collection(handle: str, request: Request) -> HTMLResponse:
    if not _is_delta(request) or handle not in deltashop.COLLECTIONS:
        return _not_found()
    return HTMLResponse(deltashop.collection_html(handle, deltashop.COLLECTIONS[handle]))


@app.get("/collections/{handle}/products.json")
def delta_collection_products(
    handle: str, request: Request, limit: int = SHOPIFY_LIMIT
) -> JSONResponse:
    if not _is_delta(request) or handle not in deltashop.COLLECTIONS:
        return JSONResponse({"detail": "not found"}, status_code=404)
    body = deltashop.products_json(deltashop.COLLECTIONS[handle], _origin(request), limit)
    return JSONResponse(body)


@app.get("/products/{handle}")
def delta_product(handle: str, request: Request) -> Response:
    as_js = handle.endswith(".js")
    product = deltashop.PRODUCTS.get(handle.removesuffix(".js"))
    if not _is_delta(request) or product is None:
        return _not_found()
    if as_js:
        return JSONResponse(deltashop.product_js(product, _origin(request)))
    return HTMLResponse(deltashop.product_html(product))


@app.get("/items")
def list_items(request: Request) -> JSONResponse:
    return _listing(_store_from_host(request))


@app.get("/items/{item_id}", response_class=HTMLResponse)
def item(item_id: str, request: Request, tick: int | None = None) -> HTMLResponse:
    return _render(_store_from_host(request), item_id, tick, _origin(request))


@app.get("/stores/{store_key}/items")
def store_items(store_key: str) -> JSONResponse:
    return _listing(store_key if store_key in CATALOG else None)


@app.get("/stores/{store_key}/items/{item_id}", response_class=HTMLResponse)
def store_item(
    store_key: str, item_id: str, request: Request, tick: int | None = None
) -> HTMLResponse:
    base = f"{_origin(request)}/stores/{store_key}"
    return _render(store_key if store_key in CATALOG else None, item_id, tick, base)


@app.get("/images/{name}")
def image(name: str, request: Request) -> Response:
    if _is_delta(request):
        return _delta_image(name)
    return _image(_store_from_host(request), name)


@app.get("/stores/{store_key}/images/{name}")
def store_image(store_key: str, name: str) -> Response:
    return _image(store_key if store_key in CATALOG else None, name)
