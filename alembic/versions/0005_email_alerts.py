"""email alerts: verified email, per-watch opt-in, per-notification email status

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True)))
    op.add_column(
        "watches",
        sa.Column("notify_by_email", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column("notifications", sa.Column("email_status", sa.Text()))
    op.add_column("notifications", sa.Column("email_error", sa.Text()))
    op.create_check_constraint(
        op.f("ck_notifications_email_status"),
        "notifications",
        "email_status IN ('sent', 'failed', 'skipped')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_notifications_email_status"), "notifications", type_="check")
    op.drop_column("notifications", "email_error")
    op.drop_column("notifications", "email_status")
    op.drop_column("watches", "notify_by_email")
    op.drop_column("users", "email_verified_at")
