"""add offer extra share

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-08
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "offers",
        sa.Column(
            "extra_share_amount",
            sa.Numeric(12, 2),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.add_column(
        "offers",
        sa.Column("extra_share_note", sa.Text(), nullable=True),
    )
    op.create_check_constraint(
        "extra_share_amount_non_negative",
        "offers",
        "extra_share_amount >= 0",
    )


def downgrade() -> None:
    op.drop_constraint(
        "extra_share_amount_non_negative", "offers", type_="check"
    )
    op.drop_column("offers", "extra_share_note")
    op.drop_column("offers", "extra_share_amount")
