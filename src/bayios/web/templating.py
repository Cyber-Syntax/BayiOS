from __future__ import annotations

import hashlib
import re
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi.templating import Jinja2Templates
from starlette.requests import Request

from bayios.web.navigation import NAV_ITEMS

WEB_DIR = Path(__file__).parent
STATIC_DIR = WEB_DIR / "static"
TEMPLATES_DIR = WEB_DIR / "templates"


def _asset_context(_request: Request) -> dict[str, str]:
    # Computed per request (not once at import) so a CSS/JS edit changes the
    # ?v= URL and phones do not keep running a cached stylesheet.
    return {"asset_version": _asset_version()}


templates = Jinja2Templates(directory=TEMPLATES_DIR, context_processors=[_asset_context])

TURKISH_MONTHS = (
    "Ocak",
    "Şubat",
    "Mart",
    "Nisan",
    "Mayıs",
    "Haziran",
    "Temmuz",
    "Ağustos",
    "Eylül",
    "Ekim",
    "Kasım",
    "Aralık",
)

try:  # Turkey has used a fixed UTC+3 offset since 2016.
    _ISTANBUL = ZoneInfo("Europe/Istanbul")
except ZoneInfoNotFoundError:  # pragma: no cover - Windows without tzdata
    _ISTANBUL = timezone(timedelta(hours=3), "Europe/Istanbul")


def _istanbul(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(_ISTANBUL)


def tr_date(value: date | datetime | None) -> str:
    """Turkish short date: 10.11.2026 (UTC values shown in Europe/Istanbul)."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        value = _istanbul(value)
    return f"{value.day:02d}.{value.month:02d}.{value.year}"


def tr_date_long(value: date | datetime | None) -> str:
    """Turkish long date with month name: 10 Kasım 2026."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        value = _istanbul(value)
    return f"{value.day} {TURKISH_MONTHS[value.month - 1]} {value.year}"


def tr_datetime(value: datetime | None) -> str:
    """Turkish date and time: 10.11.2026 14:35."""
    if value is None:
        return ""
    if not isinstance(value, datetime):
        return tr_date(value)
    return f"{tr_date(value)} {_istanbul(value).strftime('%H:%M')}"


def iso_date(value: date | datetime | None) -> str:
    """ISO date for HTML date inputs: 2026-11-10."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        value = _istanbul(value)
    return value.strftime("%Y-%m-%d")


def tr_money(value: Decimal | float | None) -> str:
    """Turkish money display: 23.399,10 (no currency suffix)."""
    if value is None:
        return "—"
    return (
        f"{Decimal(value):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    )


def tr_percent(value: Decimal | float | None) -> str:
    """Turkish percentage display: 10,00 %."""
    if value is None:
        return "—"
    return f"{Decimal(value):.2f}".replace(".", ",") + " %"


PRICE_FIELD_LABELS = {
    "regular_price": "Normal Fiyat",
    "website_discounted_price": "Oliz / İndirimli Fiyat",
    "cost_price": "Alış Maliyeti",
}

PRICE_SOURCE_LABELS = {
    "manual": "Manuel",
    "csv_import": "CSV İçe Aktarma",
    "scraper_import": "Scraper İçe Aktarma",
    "other": "Diğer",
}


def tr_price_field(value: str | None) -> str:
    """Turkish label for a price-history field; unknown values pass through."""
    if value is None:
        return ""
    return PRICE_FIELD_LABELS.get(value, value)


def tr_price_source(value: str | None) -> str:
    """Turkish label for a price-history source; unknown values pass through."""
    if value is None:
        return ""
    return PRICE_SOURCE_LABELS.get(value, value)


# Legacy stock movement notes were written in English. They stay untouched in
# the append-only table and are translated only for display.
_LEGACY_MOVEMENT_NOTES = (
    (re.compile(r"^Stock update from (.+)$"), "Stok güncellemesi: {0}"),
    (re.compile(r"^Initial import from (.+)$"), "İlk içe aktarma: {0}"),
)


def tr_movement_note(value: str | None) -> str:
    """Turkish display for a stock movement note; other notes pass through."""
    if not value:
        return ""
    for pattern, template in _LEGACY_MOVEMENT_NOTES:
        match = pattern.match(value)
        if match is not None:
            return template.format(match.group(1).strip())
    return value


_ALLOWED_EXTERNAL_URL_SCHEMES = frozenset({"http", "https"})


def safe_external_url(value: str | None) -> str | None:
    """Return value only when it is an absolute http/https URL; else None."""
    if not value:
        return None
    url = value.strip()
    if not url:
        return None
    try:
        parts = urlsplit(url)
        hostname = parts.hostname
    except (TypeError, ValueError):
        return None
    if (
        parts.scheme.casefold() in _ALLOWED_EXTERNAL_URL_SCHEMES
        and parts.netloc
        and hostname
    ):
        return url
    return None


@lru_cache(maxsize=4)
def _static_digest(signature: tuple[tuple[str, int, int], ...]) -> str:
    digest = hashlib.sha256()
    for path, _mtime_ns, _size in signature:
        digest.update(Path(path).read_bytes())
    return digest.hexdigest()[:12]


def _asset_version() -> str:
    signature = tuple(
        (str(path), path.stat().st_mtime_ns, path.stat().st_size)
        for path in sorted(STATIC_DIR.rglob("*"))
        if path.is_file()
    )
    return f"{version('bayios')}-{_static_digest(signature)}"


templates.env.filters.update(
    tr_date=tr_date,
    tr_date_long=tr_date_long,
    tr_datetime=tr_datetime,
    iso_date=iso_date,
    tr_money=tr_money,
    tr_percent=tr_percent,
    tr_price_field=tr_price_field,
    tr_price_source=tr_price_source,
    tr_movement_note=tr_movement_note,
    safe_external_url=safe_external_url,
)
templates.env.globals.update(nav_items=NAV_ITEMS)
