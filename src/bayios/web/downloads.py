from __future__ import annotations

from datetime import UTC, datetime

from bayios.application.date_filters import ISTANBUL

_TIMESTAMP_FORMAT = "%d%m%Y-%H%M%S"


def export_filename(
    stem: str,
    extension: str,
    *,
    now: datetime | None = None,
) -> str:
    """Build `stem-DDMMYYYY-HHMMSS.ext` with Europe/Istanbul wall time.

    Download names are stamped in Turkish local time so files saved from the
    same day remain distinguishable by eye; exported payload values stay UTC.
    """
    moment = now or datetime.now(UTC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    moment = moment.astimezone(ISTANBUL)
    return f"{stem}-{moment.strftime(_TIMESTAMP_FORMAT)}.{extension}"


def attachment_headers(
    stem: str,
    extension: str,
    *,
    now: datetime | None = None,
) -> dict[str, str]:
    """Content-Disposition headers for a timestamped download."""
    name = export_filename(stem, extension, now=now)
    return {"Content-Disposition": f"attachment; filename={name}"}
