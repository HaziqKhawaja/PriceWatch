from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    Numeric,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

if TYPE_CHECKING:
    from app.models.price_snapshot import PriceSnapshot
    from app.models.retailer import Retailer
    from app.models.watch import Watch


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint(
            "scrape_status IN ('ok', 'blocked', 'disallowed', 'fetch_failed', 'parse_failed')",
            name="scrape_status",
        ),
        CheckConstraint("currency IN ('USD', 'CAD')", name="currency"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    retailer_id: Mapped[int] = mapped_column(ForeignKey("retailers.id"))
    url: Mapped[str] = mapped_column(Text, unique=True)
    title: Mapped[str] = mapped_column(Text)
    external_id: Mapped[str | None] = mapped_column(Text)
    current_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    in_stock: Mapped[bool | None] = mapped_column(Boolean)
    last_scraped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    currency: Mapped[str] = mapped_column(Text, default="USD", server_default="USD")
    scrape_status: Mapped[str] = mapped_column(Text, default="ok", server_default="ok")
    image_url: Mapped[str | None] = mapped_column(Text)
    scrape_error_code: Mapped[str | None] = mapped_column(Text)
    scrape_error: Mapped[str | None] = mapped_column(Text)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    next_scrape_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)

    retailer: Mapped["Retailer"] = relationship(back_populates="products")
    snapshots: Mapped[list["PriceSnapshot"]] = relationship(
        back_populates="product", cascade="all, delete-orphan", passive_deletes=True
    )
    watches: Mapped[list["Watch"]] = relationship(
        back_populates="product", cascade="all, delete-orphan", passive_deletes=True
    )

    @property
    def supports_variants(self) -> bool:
        """Shopify products can switch variants through the picker (SPEC 20.2)."""
        from app.scrapers.shopify import product_handle

        return self.retailer.scraper_key == "shopify" and product_handle(self.url) is not None
