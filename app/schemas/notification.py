from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.product import Currency, Money


class NotificationRead(BaseModel):
    id: int
    watch_id: int
    product_id: int
    product_title: str
    type: str
    message: str
    price: Money | None
    currency: Currency
    created_at: datetime
    delivered: bool
    delivery_error: str | None
    email_status: Literal["sent", "failed", "skipped"] | None
    email_error: str | None
    read_at: datetime | None
