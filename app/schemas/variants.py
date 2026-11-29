"""Variant picker (SPEC 20.3)."""

from typing import Annotated

from pydantic import BaseModel, Field

from app.schemas.product import Currency, ImageURL, Money


class VariantOption(BaseModel):
    name: str
    values: list[str]


class ProductVariant(BaseModel):
    id: str
    title: str
    # option1..option3 values, in the same order as ProductVariantsRead.options.
    options: list[str]
    price: Money
    in_stock: bool | None
    image_url: ImageURL = None
    # The variant's product URL: <origin>/products/<handle>?variant=<id> (POST /products takes it).
    url: str


class VariantChoices(BaseModel):
    """The variants of a product that couldn't be added without picking one (SPEC 20.9)."""

    title: str
    currency: Currency
    options: list[VariantOption]
    variants: list[ProductVariant]


class AddProductErrorDetail(BaseModel):
    code: str
    message: str
    # Set only for code "variant_required" on Shopify stores (SPEC 20.9).
    variants: VariantChoices | None = None


class AddProductErrorBody(BaseModel):
    detail: AddProductErrorDetail


class ProductVariantsRead(BaseModel):
    product_id: int
    title: str
    currency: Currency
    current_variant_id: str | None
    options: list[VariantOption]
    variants: list[ProductVariant]


class ChangeVariantRequest(BaseModel):
    variant_id: Annotated[str, Field(min_length=1, max_length=64)]
