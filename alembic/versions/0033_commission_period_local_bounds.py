"""Use Istanbul local month boundaries for commission periods

Revision ID: 0033
Revises: 0032
Create Date: 2027-01-01
"""

from __future__ import annotations

import calendar
from collections.abc import Sequence
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import sqlalchemy as sa

from alembic import op

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None

ISTANBUL = ZoneInfo("Europe/Istanbul")


def _month_bounds(period_key: str, tz: ZoneInfo) -> tuple[datetime, datetime]:
    year_text, month_text = period_key.split("-")
    year, month = int(year_text), int(month_text)
    last_day = calendar.monthrange(year, month)[1]
    return (
        datetime(year, month, 1, tzinfo=tz),
        datetime(year, month, last_day, 23, 59, 59, 999999, tzinfo=tz),
    )


def _migrate(source_tz: ZoneInfo, target_tz: ZoneInfo) -> None:
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT id, period_key, valid_from, valid_until "
            "FROM commission_periods"
        )
    ).mappings()
    for row in rows:
        try:
            source_start, source_end = _month_bounds(row["period_key"], source_tz)
            target_start, target_end = _month_bounds(row["period_key"], target_tz)
        except (AttributeError, ValueError):
            continue
        if row["valid_from"] != source_start or row["valid_until"] != source_end:
            continue
        bind.execute(
            sa.text(
                "UPDATE commission_periods "
                "SET valid_from = :valid_from, valid_until = :valid_until "
                "WHERE id = :id"
            ),
            {
                "id": row["id"],
                "valid_from": target_start,
                "valid_until": target_end,
            },
        )


def upgrade() -> None:
    _migrate(UTC, ISTANBUL)


def downgrade() -> None:
    _migrate(ISTANBUL, UTC)
