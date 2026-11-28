"""Mock retailers: three stores with distinct markup, selected by Host header."""

import os
import time

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response

from mock_retailers.catalog import CATALOG
from mock_retailers.templates import NOT_FOUND_HTML, RENDERERS, product_png

app = FastAPI(title="mock-retailers")

PORT = 8080
ROBOTS_TXT = "User-agent: *\nDisallow: /private/\n"
HOSTS = {f"{key}.mock": key for key in CATALOG}


def _tick(override: int | None) -> int:
    if override is not None:
        return override
    seconds = max(1, int(os.environ.get("MOCK_TICK_SECONDS", "300")))
    return int(time.time() // seconds)


def _store_from_host(request: Request) -> str | None:
    host = request.headers.get("host", "").rsplit(":", 1)[0].lower()
    return HOSTS.get(host)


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
def robots() -> PlainTextResponse:
    return PlainTextResponse(ROBOTS_TXT)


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
    return _image(_store_from_host(request), name)


@app.get("/stores/{store_key}/images/{name}")
def store_image(store_key: str, name: str) -> Response:
    return _image(store_key if store_key in CATALOG else None, name)
