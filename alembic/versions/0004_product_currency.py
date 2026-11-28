"""product currency (USD or CAD)

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "products",
        sa.Column("currency", sa.Text(), server_default="USD", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_products_currency"),
        "products",
        "currency IN ('USD', 'CAD')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_products_currency"), "products", type_="check")
    op.drop_column("products", "currency")
