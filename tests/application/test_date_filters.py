from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from bayios.application.date_filters import resolve_date_filter


def _utc(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


def test_today_uses_istanbul_local_midnight() -> None:
    # 2026-11-29 22:30 UTC is already 2026-11-30 01:30 in Istanbul.
    window = resolve_date_filter("today", now=_utc("2026-11-29T22:30:00+00:00"))

    assert window is not None
    assert window.start_at == _utc("2026-11-29T21:00:00+00:00")
    assert window.end_at == _utc("2026-11-30T21:00:00+00:00")
    assert window.start_date == date(2026, 11, 30)
    assert window.end_date == date(2026, 11, 30)


def test_recent_windows_include_today() -> None:
    now = _utc("2026-11-29T15:00:00+00:00")

    week = resolve_date_filter("7d", now=now)
    month_window = resolve_date_filter("30d", now=now)

    assert week is not None and month_window is not None
    assert week.start_date == date(2026, 11, 23)
    assert week.end_date == date(2026, 11, 29)
    assert week.start_at == _utc("2026-11-22T21:00:00+00:00")
    assert week.end_at == _utc("2026-11-29T21:00:00+00:00")
    assert month_window.start_date == date(2026, 10, 31)
    assert month_window.end_date == date(2026, 11, 29)


def test_month_covers_the_whole_calendar_month() -> None:
    window = resolve_date_filter("month", now=_utc("2026-11-29T15:00:00+00:00"))

    assert window is not None
    assert window.start_date == date(2026, 11, 1)
    assert window.end_date == date(2026, 11, 30)
    # Europe/Istanbul is UTC+3 in November: local midnight = 21:00Z previous day.
    assert window.start_at == _utc("2026-10-31T21:00:00+00:00")
    assert window.end_at == _utc("2026-11-30T21:00:00+00:00")


def test_month_boundary_in_december() -> None:
    window = resolve_date_filter("month", now=_utc("2026-12-15T10:00:00+00:00"))

    assert window is not None
    assert window.start_date == date(2026, 12, 1)
    assert window.end_date == date(2026, 12, 31)


def test_custom_range_is_inclusive_and_swaps_reversed_dates() -> None:
    window = resolve_date_filter(
        "custom",
        "2026-11-10",
        "2026-11-12",
        now=_utc("2026-11-29T15:00:00+00:00"),
    )

    assert window is not None
    assert window.start_at == _utc("2026-11-09T21:00:00+00:00")
    assert window.end_at == _utc("2026-11-12T21:00:00+00:00")
    assert window.start_date == date(2026, 11, 10)
    assert window.end_date == date(2026, 11, 12)

    swapped = resolve_date_filter(
        "custom",
        "2026-11-12",
        "2026-11-10",
        now=_utc("2026-11-29T15:00:00+00:00"),
    )
    assert swapped is not None
    assert swapped.start_date == date(2026, 11, 10)
    assert swapped.end_date == date(2026, 11, 12)


def test_custom_range_supports_open_ended_bounds() -> None:
    start_only = resolve_date_filter("custom", "2026-11-10", None)
    end_only = resolve_date_filter("custom", None, "2026-11-12")

    assert start_only is not None
    assert start_only.start_date == date(2026, 11, 10)
    assert start_only.end_at is None
    assert end_only is not None
    assert end_only.start_at is None
    assert end_only.end_date == date(2026, 11, 12)

    assert resolve_date_filter("custom", None, None) is None
    assert resolve_date_filter("custom", "gecersiz", None) is None


@pytest.mark.parametrize("preset", [None, "", "weekly", "todayy"])
def test_unknown_or_empty_preset_means_no_filter(preset: str | None) -> None:
    assert resolve_date_filter(preset) is None
