"""End-to-end smoke tests for the external scraper -> BayiOS import pipeline.

The scraper (arcelikPriceScrapper) emits out/catalog.json plus Excel/CSV files;
see docs/scrapper/scrapper.md. These tests exercise the whole path the app
uses — parse -> preview -> commit -> catalog state — against a FakeUnitOfWork,
so they need no PostgreSQL and run in milliseconds.

They are deliberately few and focused on what a real scraper run cares about:
Turkish/English price formats, JSON details, empty prices, and the
NUMERIC(12, 2) ceiling that caps stored money at 9,999,999,999.99.
"""

from __future__ import annotations

import csv
import io
import json
from decimal import Decimal

import pytest

from bayios.application.imports import (
    commit_product_import,
    preview_product_import,
)
from tests.fakes import FakeUnitOfWork

# NUMERIC(12, 2) stores 10 integer digits: max 9,999,999,999.99 (10^10 - 0.01).
MAX_MONEY = Decimal("9999999999.99")


def _csv(headers: list[str], rows: list[list[object]]) -> bytes:
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(headers)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def _catalog_bytes(products: list[dict[str, object]]) -> bytes:
    return json.dumps(
        {
            "schema_version": "1.0",
            "scraped_at": "2026-11-22T11:53:05Z",
            "products": products,
        },
        ensure_ascii=False,
    ).encode("utf-8")


def test_smoke_catalog_json_round_trip() -> None:
    uow = FakeUnitOfWork()
    source = _catalog_bytes(
        [
            {
                "id": "0457100070000",
                "product_name": "10122 SuperWash",
                "category": "Çamaşır Makinesi",
                "price": 42999.0,
                "discounted_price": 41999.0,
                "currency": "TRY",
                "source_url": "https://example.test/10122",
                "features": [
                    {"title": "SuperWash", "text": "Açıklama", "note": ""}
                ],
                "specifications": [
                    {"group": "Genel", "name": "Kapasite", "value": "10 kg"}
                ],
                "kind": "explicit",
                "scraped_at": "2026-11-22T11:53:05Z",
            }
        ]
    )

    result = commit_product_import(
        uow=uow, file_name="catalog.json", file_type="json", source=source
    )

    assert result.created_count == 1
    assert result.error_count == 0

    product = uow.products.get_by_external_id("0457100070000")
    assert product is not None
    assert product.external_id == "0457100070000"  # leading zero preserved
    assert product.regular_price == Decimal("42999.00")
    assert product.website_discounted_price == Decimal("41999.00")
    assert product.kind == "explicit"
    assert product.source_url == "https://example.test/10122"
    assert product.details == {
        "features": [{"title": "SuperWash", "text": "Açıklama", "note": ""}],
        "specifications": [
            {"group": "Genel", "name": "Kapasite", "value": "10 kg"}
        ],
    }


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("42999", "42999"),
        ("42999.00", "42999.00"),
        ("38.099 TL", "38099"),  # Arçelik CSV: dot grouping + TL suffix
        ("42.999", "42999"),  # Turkish dot grouping, no decimals
        ("42.999,00", "42999.00"),  # Turkish comma decimal (quoted CSV cell)
        ("4.914,98", "4914.98"),
        ("1.234.567,89", "1234567.89"),
    ],
)
def test_smoke_scraper_price_formats_normalize(raw: str, expected: str) -> None:
    source = _csv(["product_name", "regular_price"], [["X", raw]])
    row = preview_product_import(source).rows[0]

    assert row.errors == ()
    assert row.regular_price == expected


def test_smoke_empty_and_zero_prices_are_not_stored_as_zero() -> None:
    uow = FakeUnitOfWork()
    source = _csv(
        ["product_name", "regular_price", "website_discounted_price"],
        [["Urun A", "", ""], ["Urun B", "0", "0"]],
    )

    result = commit_product_import(
        uow=uow, file_name="bos.csv", file_type="csv", source=source
    )

    assert result.created_count == 2
    empty = uow.products.get_by_normalized_name("urun a")
    zero = uow.products.get_by_normalized_name("urun b")
    assert empty.regular_price is None
    assert empty.website_discounted_price is None
    assert zero.regular_price is None
    assert zero.website_discounted_price is None


def test_smoke_excel_11_column_with_json_details() -> None:
    from openpyxl import Workbook

    headers = [
        "Ürün ID",
        "Ürün Adı",
        "Kategori",
        "Perakende Fiyat",
        "Oliz İndirimli Fiyat",
        "Fiziksel Stok",
        "Alış Fiyatı",
        "Kredi Kartı Taban Fiyatı",
        "Nakit Taban Fiyatı",
        "Aktif Kampanya",
        "Ürün Özellikleri (JSON)",
    ]
    details = {
        "features": [{"title": "SuperWash", "text": "Açıklama", "note": ""}],
        "specifications": [
            {"group": "Genel", "name": "Kapasite", "value": "10 kg"}
        ],
    }
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(headers)
    sheet.append(
        [
            "0457100070000",
            "10122 SuperWash",
            "Çamaşır Makinesi",
            42999,
            41999,
            None,
            None,
            None,
            None,
            None,
            json.dumps(details, ensure_ascii=False),
        ]
    )
    stream = io.BytesIO()
    workbook.save(stream)

    uow = FakeUnitOfWork()
    result = commit_product_import(
        uow=uow,
        file_name="urunler.xlsx",
        file_type="xlsx",
        source=stream.getvalue(),
    )

    assert result.created_count == 1
    product = uow.products.get_by_external_id("0457100070000")
    assert product is not None
    assert product.regular_price == Decimal("42999.00")
    assert product.website_discounted_price == Decimal("41999.00")
    assert product.details == details


def test_smoke_price_above_numeric_ceiling_is_not_rejected_at_parse() -> None:
    # NUMERIC(12, 2) caps money at MAX_MONEY. The parser currently accepts a
    # larger price, so it reaches PostgreSQL and fails there with a raw
    # "numeric field overflow" (DataError) instead of a friendly row error.
    # This pins the gap so a future range guard can turn it into a clean error.
    source = _csv(
        ["product_name", "regular_price"], [["Dev Fiyat", "11111113099"]]
    )
    row = preview_product_import(source).rows[0]

    assert row.errors == ()
    assert Decimal(row.regular_price) > MAX_MONEY
