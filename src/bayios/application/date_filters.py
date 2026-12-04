from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    ISTANBUL = ZoneInfo("Europe/Istanbul")
except ZoneInfoNotFoundError:  # pragma: no cover - Windows without tzdata
    from datetime import timezone

    ISTANBUL = timezone(timedelta(hours=3), "Europe/Istanbul")

DATE_FILTER_OPTIONS: tuple[tuple[str, str], ...] = (
    ("", "Tüm Tarihler"),
    ("today", "Bugün"),
    ("7d", "Son 7 Gün"),
    ("30d", "Son 30 Gün"),
    ("month", "Bu Ay"),
    ("custom", "Özel Aralık"),
)
DATE_FILTER_VALUES = frozenset(
    value for value, _label in DATE_FILTER_OPTIONS if value
)


@dataclass(frozen=True)
class DateFilter:
    """Half-open UTC bounds derived from a Europe/Istanbul date filter."""

    start_at: datetime | None = None
    end_at: datetime | None = None
    start_date: date | None = None
    end_date: date | None = None


def parse_local_date(value: str | None) -> date | None:
    if not value or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def resolve_date_filter(
    preset: str | None,
    start: str | None = None,
    end: str | None = None,
    *,
    now: datetime | None = None,
) -> DateFilter | None:
    """Resolve a preset or custom window in Europe/Istanbul local dates.

    Rows are filtered with start_at <= value < end_at so day boundaries are
    local midnights converted to UTC. None means "no date filter".
    """
    if not preset or preset not in DATE_FILTER_VALUES:
        return None

    local_today = (now or datetime.now(UTC)).astimezone(ISTANBUL).date()

    if preset == "custom":
        start_date = parse_local_date(start)
        end_date = parse_local_date(end)
        if start_date is None and end_date is None:
            return None
        if start_date is not None and end_date is not None and start_date > end_date:
            start_date, end_date = end_date, start_date
        return DateFilter(
            start_at=_local_midnight(start_date) if start_date else None,
            end_at=(
                _local_midnight(end_date + timedelta(days=1))
                if end_date
                else None
            ),
            start_date=start_date,
            end_date=end_date,
        )

    if preset == "today":
        start_date = local_today
        end_date = local_today
    elif preset == "7d":
        start_date = local_today - timedelta(days=6)
        end_date = local_today
    elif preset == "30d":
        start_date = local_today - timedelta(days=29)
        end_date = local_today
    else:  # month
        start_date = local_today.replace(day=1)
        end_date = _month_end(start_date)

    return DateFilter(
        start_at=_local_midnight(start_date),
        end_at=_local_midnight(end_date + timedelta(days=1)),
        start_date=start_date,
        end_date=end_date,
    )


def _local_midnight(value: date) -> datetime:
    return datetime.combine(value, time.min, tzinfo=ISTANBUL).astimezone(UTC)


def _month_end(start: date) -> date:
    if start.month == 12:
        return date(start.year, 12, 31)
    next_month = date(start.year, start.month + 1, 1)
    return next_month - timedelta(days=1)
