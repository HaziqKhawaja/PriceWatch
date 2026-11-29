from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession
from app.api.errors import http_error
from app.models import Product, Retailer
from app.schemas.common import Page
from app.schemas.product import ProductCreate, ProductRead, ProductWithWatch
from app.schemas.variants import AddProductErrorBody, ProductVariantsRead
from app.services import variants
from app.services.products import AddProductError, add_product_for_user

router = APIRouter(prefix="/products", tags=["products"])


@router.post(
    "",
    response_model=ProductWithWatch,
    status_code=status.HTTP_201_CREATED,
    responses={400: {"model": AddProductErrorBody}, 502: {"model": AddProductErrorBody}},
)
def create_product(payload: ProductCreate, db: DbSession, user: CurrentUser, response: Response):
    try:
        product, watch, created = add_product_for_user(db, user, payload.url)
    except AddProductError as exc:
        # Intentional exception to string details: clients get a stable code (spec 16.7).
        raise HTTPException(status_code=exc.status, detail=exc.detail()) from None
    if not created:
        response.status_code = status.HTTP_200_OK
    return ProductWithWatch.model_validate(
        {**ProductRead.model_validate(product).model_dump(), "watch": watch}
    )


@router.get("", response_model=Page[ProductRead])
def list_products(
    db: DbSession,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    retailer: str | None = None,
    in_stock: bool | None = None,
):
    query = select(Product)
    if retailer is not None:
        if retailer.isdigit():
            query = query.where(Product.retailer_id == int(retailer))
        else:
            query = query.join(Retailer).where(func.lower(Retailer.name) == retailer.lower())
    if in_stock is not None:
        query = query.where(Product.in_stock.is_(in_stock))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(query.order_by(Product.id).limit(limit).offset(offset)).all()
    return Page[ProductRead](items=items, total=total, limit=limit, offset=offset)


@router.get("/{product_id}", response_model=ProductRead)
def get_product(product_id: int, db: DbSession, user: CurrentUser):
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    return product


@router.get("/{product_id}/variants", response_model=ProductVariantsRead)
def get_product_variants(product_id: int, db: DbSession, user: CurrentUser):
    """The Shopify variant list for the picker (SPEC 20.3). Errors use the 16.7 shape:
    409 variants_unsupported / variants_unavailable, 429 rate_limited, 502 fetch errors."""
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    try:
        return variants.get_variants(db, user, product)
    except AddProductError as exc:
        raise http_error(exc) from None
