from __future__ import annotations

from decimal import Decimal

import pytest

from bayios.application.money_input import format_money_input, parse_money_input


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("4.914,98", Decimal("4914.98")),
        ("4.914", Decimal("4914.00")),
        ("4914,98", Decimal("4914.98")),
        ("4914", Decimal("4914.00")),
        ("1.234.567,89", Decimal("1234567.89")),
        ("0,5", Decimal("0.5")),
        ("12.345", Decimal("12345.00")),
    ],
)
def test_parse_money_input_accepts_turkish_formats(
    raw: str, expected: Decimal
) -> None:
    assert parse_money_input(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "4 914,98",
        "4914.98",
        "4.914,98 TL",
        "₺4.914,98",
        "4.91",
        "4.914.98",
        "4.914,980",
        "4,91,4",
        "abc",
        ",98",
        "4.914,",
        "-4.914,98",
        "+4.914,98",
    ],
)
def test_parse_money_input_rejects_non_turkish_formats(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_money_input(raw)


def test_parse_money_input_blank_values_are_none() -> None:
    assert parse_money_input(None) is None
    assert parse_money_input("") is None
    assert parse_money_input("   ") is None


def test_format_money_input_uses_turkish_separators() -> None:
    assert format_money_input(Decimal("4914.98")) == "4.914,98"
    assert format_money_input(Decimal("4914.00")) == "4.914,00"
    assert format_money_input(None) == ""


@pytest.mark.parametrize(
    "raw",
    [
        "12345678901",
        "12345678901,00",
        "9.999.999.999.999",
    ],
)
def test_parse_money_input_rejects_oversized_integer(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_money_input(raw)


def test_parse_money_input_accepts_max_storage_amount() -> None:
    assert parse_money_input("9.999.999.999,99") == Decimal("9999999999.99")
    assert parse_money_input("9999999999") == Decimal("9999999999.00")
