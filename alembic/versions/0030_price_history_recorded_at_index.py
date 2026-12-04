"""index price history product and import-batch queries

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-04
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_product_price_history_product_recorded_changed_at",
        "product_price_history",
        ["product_id", "recorded_at", "changed_at"],
    )
    op.create_index(
        "ix_product_price_history_import_batch_changed_at",
        "product_price_history",
        ["import_batch_id", "changed_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_product_price_history_product_recorded_changed_at",
        table_name="product_price_history",
    )
    op.drop_index(
        "ix_product_price_history_import_batch_changed_at",
        table_name="product_price_history",
    )
