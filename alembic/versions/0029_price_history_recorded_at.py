"""record price history application time

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-04

A later import can carry an older effective timestamp (the scraper time), so
ordering price history by changed_at showed a superseded manual entry above
the import that actually set the current price. recorded_at stores when the
row was written; history is shown by that order, while changed_at keeps the
effective date.

The same migration realigns products.last_price_changed_at with the changed_at
of the most recently recorded price change.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "product_price_history",
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        """
        UPDATE product_price_history AS history
        SET recorded_at = COALESCE(batch.completed_at, history.changed_at)
        FROM product_import_batches AS batch
        WHERE batch.id = history.import_batch_id
        """
    )
    op.execute(
        """
        UPDATE product_price_history
        SET recorded_at = changed_at
        WHERE recorded_at IS NULL
        """
    )
    op.alter_column(
        "product_price_history",
        "recorded_at",
        nullable=False,
        server_default=sa.text("now()"),
    )
    op.execute(
        """
        WITH latest AS (
            SELECT DISTINCT ON (product_id) product_id, changed_at
            FROM product_price_history
            ORDER BY product_id, recorded_at DESC, changed_at DESC, id
        )
        UPDATE products AS product
        SET last_price_changed_at = latest.changed_at
        FROM latest
        WHERE latest.product_id = product.id
          AND product.last_price_changed_at IS NOT NULL
        """
    )


def downgrade() -> None:
    # The previous last_price_changed_at values cannot be reconstructed.
    op.drop_column("product_price_history", "recorded_at")
