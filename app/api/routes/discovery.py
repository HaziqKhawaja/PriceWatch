"""Website product discovery (SPEC 19.3)."""

import math

from fastapi import APIRouter, HTTPException

from app.api.deps import CurrentUser, DbSession
from app.models import Product, Watch
from app.schemas.discovery import (
    DiscoverRequest,
    DiscoveryAddFailure,
    DiscoveryAddRequest,
    DiscoveryAddResult,
    DiscoveryRead,
)
from app.schemas.product import ProductRead, ProductWithWatch
from app.services import discovery as service
from app.services.products import AddProductError

router = APIRouter(prefix="/discover", tags=["discovery"])


def _http_error(exc: AddProductError) -> HTTPException:
    """Coded errors keep the POST /products shape (spec 16.7); 429 adds Retry-After."""
    headers = None
    retry_after = getattr(exc, "retry_after", None)
    if retry_after is not None:
        headers = {"Retry-After": str(math.ceil(retry_after))}
    return HTTPException(
        status_code=exc.status,
        detail={"code": exc.code, "message": exc.message},
        headers=headers,
    )


def _with_watch(product: Product, watch: Watch) -> ProductWithWatch:
    return ProductWithWatch.model_validate(
        {**ProductRead.model_validate(product).model_dump(), "watch": watch}
    )


@router.post("", response_model=DiscoveryRead)
def discover(payload: DiscoverRequest, db: DbSession, user: CurrentUser):
    try:
        record = service.discover(db, user, payload.url)
    except AddProductError as exc:
        raise _http_error(exc) from None
    return service.build_read(db, user, record)


@router.post("/{discovery_id}/add", response_model=DiscoveryAddResult)
def add_discovered(
    discovery_id: str, payload: DiscoveryAddRequest, db: DbSession, user: CurrentUser
):
    selections = [(item.key, item.variant_id) for item in payload.items]
    try:
        outcome = service.add_discovered(db, user, discovery_id, selections)
    except AddProductError as exc:
        raise _http_error(exc) from None
    return DiscoveryAddResult(
        added=[_with_watch(p, w) for p, w in outcome.added],
        already_watching=[_with_watch(p, w) for p, w in outcome.already_watching],
        product_ids=outcome.product_ids,
        failed=[DiscoveryAddFailure(key=k, code=c, message=m) for k, c, m in outcome.failed],
    )
