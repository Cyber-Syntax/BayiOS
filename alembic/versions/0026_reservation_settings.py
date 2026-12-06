"""reservation settings (configurable reminder months)

Revision ID: 0026
Revises: 0025
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "reservation_settings",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "setting_key", sa.Text(), server_default=sa.text("'default'"), nullable=False
        ),
        sa.Column(
            "reminder_months", sa.Integer(), server_default=sa.text("13"), nullable=False
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("updated_by_name", sa.Text(), nullable=True),
        sa.Column("updated_by_device", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reservation_settings")),
        sa.UniqueConstraint(
            "setting_key", name=op.f("uq_reservation_settings_setting_key")
        ),
        sa.CheckConstraint(
            "reminder_months BETWEEN 1 AND 60",
            name=op.f("ck_reservation_settings_reminder_months_range"),
        ),
    )


def downgrade() -> None:
    op.drop_table("reservation_settings")
