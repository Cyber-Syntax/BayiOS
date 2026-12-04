from __future__ import annotations

from urllib.parse import urlsplit

_ALLOWED_SCHEMES = frozenset({"http", "https"})


def normalize_http_url(value: str | None) -> str | None:
    """Return a trimmed absolute HTTP(S) URL with a hostname, or None."""
    if not value:
        return None
    url = value.strip()
    if not url:
        return None
    try:
        parts = urlsplit(url)
        hostname = parts.hostname
        port = parts.port
    except (TypeError, ValueError):
        return None
    if (
        parts.scheme.casefold() in _ALLOWED_SCHEMES
        and parts.netloc
        and hostname
        and (port is None or 0 <= port <= 65_535)
    ):
        return url
    return None
