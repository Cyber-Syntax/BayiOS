"""product import preview snapshot

Revision ID: 0027
Revises: 0026
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "product_import_batches",
        sa.Column("preview_snapshot", JSONB(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("product_import_batches", "preview_snapshot")
