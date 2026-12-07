from __future__ import annotations

import uuid

import pytest

from bayios.adapters.db.models.products import (
    Product,
    ProductExternalIdHistory,
)
from bayios.application.errors import ValidationError
from bayios.application.products.codes import (
    MAX_PRODUCT_CODE_LINES,
    parse_product_code_text,
    resolve_product_codes,
)
from tests.fakes import FakeUnitOfWork


def _product(
    *,
    name: str,
    external_id: str | None = None,
    is_archived: bool = False,
) -> Product:
    return Product(
        id=uuid.uuid4(),
        name=name,
        name_normalized=name.casefold(),
        external_id=external_id,
        is_archived=is_archived,
    )


def test_parse_keeps_inner_spaces_and_cleans_excel_decimal() -> None:
    parsed = parse_product_code_text(
        " 1001 KMX \n1001 KMX S\r\n12345.0\n\nÜrün ID\n1001 KMX"
    )

    assert [line.code for line in parsed.unique] == [
        "1001 KMX",
        "1001 KMX S",
        "12345",
    ]
    assert [(line.code, line.line_number) for line in parsed.duplicates] == [
        ("1001 KMX", 6)
    ]
    assert parsed.input_count == 4


def test_parse_rejects_empty_text() -> None:
    with pytest.raises(ValidationError, match="En az bir ürün ID"):
        parse_product_code_text(" \n\nÜrün ID\n")


def test_parse_rejects_more_than_the_limit() -> None:
    text = "\n".join(f"ID-{index}" for index in range(MAX_PRODUCT_CODE_LINES + 1))

    with pytest.raises(ValidationError, match="2\\.000"):
        parse_product_code_text(text)


def test_resolve_matches_current_history_alias_and_archived() -> None:
    uow = FakeUnitOfWork()
    current = _product(name="Televizyon", external_id="1001 KMX")
    archived = _product(
        name="Bulaşık Makinesi",
        external_id="1002 KMP HA",
        is_archived=True,
    )
    renamed = _product(name="Buzdolabı", external_id="2000 YENI")
    uow.products.add(current)
    uow.products.add(archived)
    uow.products.add(renamed)
    uow.products.add_external_id_history(
        ProductExternalIdHistory(
            product_id=renamed.id,
            external_id="1999 ESKI",
        )
    )

    resolution = resolve_product_codes(
        uow,
        "1001 KMX\n1999 ESKI\n1002 KMP HA\nYOK-123",
    )

    assert [item.input_code for item in resolution.items] == [
        "1001 KMX",
        "1999 ESKI",
        "1002 KMP HA",
    ]
    assert [item.matched_via for item in resolution.items] == [
        "external_id",
        "history",
        "external_id",
    ]
    assert resolution.items[1].product_id == renamed.id
    assert resolution.items[2].is_archived is True
    assert [(line.code, line.line_number) for line in resolution.missing] == [
        ("YOK-123", 4)
    ]
    assert resolution.input_count == 4


def test_resolve_does_not_fall_back_to_name() -> None:
    uow = FakeUnitOfWork()
    uow.products.add(_product(name="Buzdolabı", external_id=None))

    resolution = resolve_product_codes(uow, "Buzdolabı")

    assert resolution.items == ()
    assert [line.code for line in resolution.missing] == ["Buzdolabı"]


def test_resolve_prefers_current_external_id_over_history_alias() -> None:
    uow = FakeUnitOfWork()
    current = _product(name="Güncel Ürün", external_id="1001 KMX")
    renamed = _product(name="Eski Ürün", external_id="2000 YENI")
    uow.products.add(current)
    uow.products.add(renamed)
    uow.products.add_external_id_history(
        ProductExternalIdHistory(
            product_id=renamed.id,
            external_id="1001 KMX",
        )
    )

    resolution = resolve_product_codes(uow, "1001 KMX")

    assert len(resolution.items) == 1
    assert resolution.items[0].product_id == current.id
    assert resolution.items[0].matched_via == "external_id"


def test_resolve_preserves_paste_order() -> None:
    uow = FakeUnitOfWork()
    first = _product(name="Bir", external_id="B-1")
    second = _product(name="İki", external_id="A-2")
    third = _product(name="Üç", external_id="C-3")
    for product in (first, second, third):
        uow.products.add(product)

    resolution = resolve_product_codes(uow, "B-1\nA-2\nC-3")

    assert [item.product_id for item in resolution.items] == [
        first.id,
        second.id,
        third.id,
    ]
