"""polite fetch layer: cooldowns, scrape status, scheduling, skipped, nullable stock

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCRAPE_STATUSES = "('ok', 'blocked', 'disallowed', 'fetch_failed', 'parse_failed')"


def upgrade() -> None:
    op.add_column("retailers", sa.Column("blocked_until", sa.DateTime(timezone=True)))
    op.add_column("retailers", sa.Column("block_reason", sa.Text()))

    op.add_column(
        "products",
        sa.Column("scrape_status", sa.Text(), server_default="ok", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_products_scrape_status"),
        "products",
        f"scrape_status IN {SCRAPE_STATUSES}",
    )
    op.add_column("products", sa.Column("scrape_error_code", sa.Text()))
    op.add_column("products", sa.Column("scrape_error", sa.Text()))
    op.add_column(
        "products",
        sa.Column("consecutive_failures", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column("products", sa.Column("next_scrape_at", sa.DateTime(timezone=True)))
    op.execute("UPDATE products SET next_scrape_at = now()")
    op.create_index(op.f("ix_products_next_scrape_at"), "products", ["next_scrape_at"])

    op.add_column(
        "scrape_runs",
        sa.Column("skipped", sa.Integer(), server_default="0", nullable=False),
    )

    op.alter_column("price_snapshots", "in_stock", existing_type=sa.Boolean(), nullable=True)


def downgrade() -> None:
    op.execute("UPDATE price_snapshots SET in_stock = false WHERE in_stock IS NULL")
    op.alter_column("price_snapshots", "in_stock", existing_type=sa.Boolean(), nullable=False)

    op.drop_column("scrape_runs", "skipped")

    op.drop_index(op.f("ix_products_next_scrape_at"), table_name="products")
    op.drop_column("products", "next_scrape_at")
    op.drop_column("products", "consecutive_failures")
    op.drop_column("products", "scrape_error")
    op.drop_column("products", "scrape_error_code")
    op.drop_constraint(op.f("ck_products_scrape_status"), "products", type_="check")
    op.drop_column("products", "scrape_status")

    op.drop_column("retailers", "block_reason")
    op.drop_column("retailers", "blocked_until")
