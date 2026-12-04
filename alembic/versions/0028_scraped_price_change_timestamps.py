"""align scraper price-change timestamps with scraped_at

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-04

Product imports used to stamp price history and
products.last_price_changed_at with the upload time. A catalog scraped on
01.12 therefore showed price changes on 04.12, the day it was imported.

This one-time correction rewrites only the rows produced by that bug: scraper
price changes whose timestamp is later than the product's last known scrape
time. Those rows are re-stamped with the scrape time, and each affected
product's last price change is recomputed from its history. Manual price
changes and older imports keep their timestamps.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Two statements on purpose: a data-modifying CTE is not visible to the
    # main statement's snapshot, so the product recomputation below must run
    # after the history rows have been re-stamped.
    op.execute(
        """
        UPDATE product_price_history AS history
        SET changed_at = product.scraped_at
        FROM products AS product
        WHERE product.id = history.product_id
          AND history.source = 'scraper_import'
          AND product.scraped_at IS NOT NULL
          AND history.changed_at > product.scraped_at
        """
    )
    op.execute(
        """
        UPDATE products AS product
        SET last_price_changed_at = (
            SELECT max(history.changed_at)
            FROM product_price_history AS history
            WHERE history.product_id = product.id
        )
        WHERE product.scraped_at IS NOT NULL
          AND product.last_price_changed_at > product.scraped_at
          AND EXISTS (
              SELECT 1
              FROM product_price_history AS history
              WHERE history.product_id = product.id
                AND history.source = 'scraper_import'
                AND history.changed_at = product.scraped_at
          )
        """
    )


def downgrade() -> None:
    # The original upload timestamps cannot be reconstructed; this is a
    # forward-only data correction.
    pass
