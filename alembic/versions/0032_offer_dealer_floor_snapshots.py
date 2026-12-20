"""snapshot dealer cash and card floor prices on offer items

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column(
        "offer_items",
        sa.Column("cash_floor_price_snapshot", sa.Numeric(12, 2), nullable=True),
    )
    op.add_column(
        "offer_items",
        sa.Column("card_floor_price_snapshot", sa.Numeric(12, 2), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("offer_items", "card_floor_price_snapshot")
    op.drop_column("offer_items", "cash_floor_price_snapshot")
