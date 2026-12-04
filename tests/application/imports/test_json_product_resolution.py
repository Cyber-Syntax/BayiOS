from __future__ import annotations

import json
import uuid
from decimal import Decimal

from bayios.adapters.db.models.products import Product
from bayios.application.imports.campaigns_json import (
    _resolve_product as campaigns_resolve,
)
from bayios.application.imports.common import ProductLookup
from bayios.application.imports.offers_json import (
    _resolve_product as offers_resolve,
)
from bayios.application.imports.offers_json import (
    preview_offer_json,
)
from bayios.application.imports.reservations_json import (
    _resolve_product as reservations_resolve,
)
from bayios.application.imports.reservations_json import (
    preview_reservation_json,
)
from bayios.application.offers import OfferInput, OfferItemInput, create_offer
from bayios.application.offers.json_io import export_offers_json
from bayios.domain.offers import PaymentType
from tests.fakes import FakeUnitOfWork


def _product_uow() -> tuple[FakeUnitOfWork, Product]:
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        external_id="9000",
        name="Buzdolabı",
        name_normalized="buzdolabı",
        regular_price=Decimal("10000.00"),
        cost_price=Decimal("8000.00"),
        physical_stock=5,
    )
    uow.products.add(product)
    return uow, product


def _lookup(product: Product) -> ProductLookup:
    return ProductLookup(
        by_external_id={product.external_id: product},
        by_alias={},
        by_name={product.name_normalized: [product]},
        by_id={product.id: product},
    )


# --- Unit: a non-empty but unknown product_id must NOT fall back to name ---


def test_offers_resolve_unknown_id_no_name_fallback() -> None:
    _, product = _product_uow()
    assert offers_resolve(_lookup(product), "9999", product.name) is None


def test_reservations_resolve_unknown_id_no_name_fallback() -> None:
    _, product = _product_uow()
    assert reservations_resolve(_lookup(product), "9999", product.name) is None


def test_campaigns_resolve_unknown_id_no_name_fallback() -> None:
    _, product = _product_uow()
    assert campaigns_resolve(_lookup(product), "9999", product.name) is None


# --- Unit: empty/absent product_id still falls back to name matching ---


def test_offers_resolve_empty_id_falls_back_to_name() -> None:
    _, product = _product_uow()
    lookup = _lookup(product)
    assert offers_resolve(lookup, None, product.name) is product
    assert offers_resolve(lookup, "", product.name) is product


def test_reservations_resolve_empty_id_falls_back_to_name() -> None:
    _, product = _product_uow()
    lookup = _lookup(product)
    assert reservations_resolve(lookup, None, product.name) is product
    assert reservations_resolve(lookup, "", product.name) is product


def test_campaigns_resolve_empty_id_falls_back_to_name() -> None:
    _, product = _product_uow()
    lookup = _lookup(product)
    assert campaigns_resolve(lookup, None, product.name) is product
    assert campaigns_resolve(lookup, "", product.name) is product


# --- Observable behavior through the public preview API (Turkish row error) ---


def test_offer_json_unknown_id_is_row_error() -> None:
    uow, product = _product_uow()
    create_offer(
        uow,
        OfferInput(
            customer_name="Test",
            customer_phone="555",
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(0),
            items=(OfferItemInput(product.id, 1),),
        ),
    )
    payload = json.loads(export_offers_json(uow))
    payload["offers"][0]["items"][0]["product_id"] = "9999"
    new_uow, _ = _product_uow()
    preview = preview_offer_json(
        new_uow, json.dumps(payload, ensure_ascii=False).encode()
    )
    row = preview.rows[0]
    assert any("Ürün bulunamadı" in error for error in row.errors)


def test_offer_json_empty_id_matches_by_name() -> None:
    uow, product = _product_uow()
    create_offer(
        uow,
        OfferInput(
            customer_name="Test",
            customer_phone="555",
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(0),
            items=(OfferItemInput(product.id, 1),),
        ),
    )
    payload = json.loads(export_offers_json(uow))
    payload["offers"][0]["items"][0]["product_id"] = ""
    new_uow, _ = _product_uow()
    preview = preview_offer_json(
        new_uow, json.dumps(payload, ensure_ascii=False).encode()
    )
    row = preview.rows[0]
    assert not any("Ürün bulunamadı" in error for error in row.errors)


def test_reservation_json_unknown_id_is_row_error() -> None:
    source = json.dumps(
        {
            "schema_version": "1.0",
            "reservations": [
                {
                    "reservation_number": 50,
                    "customer_name": "Test",
                    "reservation_date": "2026-11-10T09:00:00+00:00",
                    "items": [
                        {
                            "product_id": "9999",
                            "product_name": "Buzdolabı",
                            "quantity": 1,
                        }
                    ],
                }
            ],
        },
        ensure_ascii=False,
    ).encode()
    uow, _ = _product_uow()
    preview = preview_reservation_json(uow, source)
    row = preview.rows[0]
    assert any("Ürün bulunamadı" in error for error in row.errors)


def test_reservation_json_empty_id_matches_by_name() -> None:
    source = json.dumps(
        {
            "schema_version": "1.0",
            "reservations": [
                {
                    "reservation_number": 50,
                    "customer_name": "Test",
                    "reservation_date": "2026-11-10T09:00:00+00:00",
                    "items": [
                        {
                            "product_id": "",
                            "product_name": "Buzdolabı",
                            "quantity": 1,
                        }
                    ],
                }
            ],
        },
        ensure_ascii=False,
    ).encode()
    uow, _ = _product_uow()
    preview = preview_reservation_json(uow, source)
    row = preview.rows[0]
    assert not any("Ürün bulunamadı" in error for error in row.errors)
