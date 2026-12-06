from __future__ import annotations

import re
from decimal import Decimal

# Strict Turkish money input for HTML forms.
#
# Accepted: 4.914,98  4.914  4914,98  4914
# Rejected: 4 914,98  4914.98  4.914,98 TL  TRY-prefix  4.91  4.914,980
_MONEY_INPUT = re.compile(r"^([0-9]{1,3}(?:\.[0-9]{3})*|[0-9]+)(?:,([0-9]{1,2}))?$")


def parse_money_input(value: str | None, *, label: str = "Tutar") -> Decimal | None:
    """Parse a Turkish money field value into an exact Decimal.

    Spaces, currency symbols and dot decimals are intentionally rejected: the
    UI contract only accepts Turkish grouping (.) and kurus (,).
    """
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    match = _MONEY_INPUT.fullmatch(text)
    if match is None:
        raise ValueError(f"{label} geçersiz.")
    integer, fraction = match.groups()
    normalized = integer.replace(".", "")
    if len(normalized) > 10:
        raise ValueError(f"{label} çok büyük.")
    if fraction is not None:
        normalized = f"{normalized}.{fraction}"
    return Decimal(normalized)


def format_money_input(value: Decimal | None) -> str:
    """Format a Decimal for a Turkish money input; None becomes an empty field."""
    if value is None:
        return ""
    return f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
