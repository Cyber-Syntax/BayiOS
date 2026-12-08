from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from bayios.adapters.db.models.products import Product
from bayios.application.imports.offers_json import (
    commit_offer_json,
    preview_offer_json,
)
from bayios.application.imports.reservations_json import (
    commit_reservation_json,
    preview_reservation_json,
)
from bayios.application.offers import (
    OfferInput,
    OfferItemInput,
    create_offer,
    set_offer_status,
)
from bayios.application.offers.json_io import export_offers_json
from bayios.application.reservations import (
    NewReservationItem,
    create_reservation,
    update_reservation_settings,
)
from bayios.application.reservations.json_io import export_reservations_json
from bayios.domain.offers import OfferStatus, PaymentType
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


def test_offer_json_export_and_import_round_trip() -> None:
    uow, product = _product_uow()
    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="JSON Müşteri",
            customer_phone="555",
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 2),),
            cash_total_override=Decimal("15000.00"),
            card_total_override=Decimal("16000.00"),
            note="JSON notu",
        ),
    )
    set_offer_status(
        uow, offer_id, OfferStatus.PRESENTED.value, note="sunuldu"
    )
    set_offer_status(
        uow, offer_id, OfferStatus.ACCEPTED.value, note="kabul"
    )

    exported = export_offers_json(uow)
    payload = json.loads(exported)
    assert payload["schema_version"] == "1.0"
    item = payload["offers"][0]
    assert item["status"] == "accepted"
    assert item["cash_total"] == "15000.00"
    assert item["items"][0]["product_id"] == "9000"
    assert item["items"][0]["quantity"] == 2

    new_uow, _product = _product_uow()
    preview = preview_offer_json(new_uow, exported)
    assert len(preview.rows) == 1
    assert not preview.rows[0].errors
    result = commit_offer_json(
        new_uow,
        file_name="teklifler.json",
        file_type="json",
        source=exported,
        decisions={},
    )
    assert result.created_count == 1
    imported = next(iter(new_uow.offers.offers.values()))
    assert imported.customer_name == "JSON Müşteri"
    assert imported.cash_total == Decimal("15000.00")
    assert imported.card_total == Decimal("16000.00")
    assert imported.status == "accepted"
    imported_items = new_uow.offers.get_items(imported.id)
    assert len(imported_items) == 1
    assert imported_items[0].quantity == 2


def test_offer_json_rejects_malformed_numeric_fields() -> None:
    uow, _product = _product_uow()
    payload = {
        "schema_version": "1.0",
        "offers": [
            {
                "customer_name": "Hatalı Teklif",
                "payment_type": "cash",
                "dealer_discount_percent": "not-a-number",
                "cash_total_override": "NaN",
                "items": [
                    {
                        "product_id": "9000",
                        "quantity": 0,
                    },
                    {
                        "product_id": "9000",
                        "quantity": 1,
                        "unit_price_cash": "invalid",
                    }
                ],
            }
        ],
    }

    preview = preview_offer_json(
        uow, json.dumps(payload, ensure_ascii=False).encode()
    )

    assert len(preview.rows) == 1
    assert preview.rows[0].errors
    assert any("miktarı" in error for error in preview.rows[0].errors)
    assert any("dealer_discount_percent" in error for error in preview.rows[0].errors)
    assert any("cash_total_override" in error for error in preview.rows[0].errors)
    assert any("unit_price_cash" in error for error in preview.rows[0].errors)


def test_offer_json_reimport_of_same_draft_is_unchanged() -> None:
    uow, product = _product_uow()
    create_offer(
        uow,
        OfferInput(
            customer_name="JSON Müşteri",
            customer_phone="555",
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 2),),
            note="JSON notu",
            extra_share_amount=Decimal("100.00"),
            extra_share_note="Harici hakediş",
        ),
    )
    exported = export_offers_json(uow)
    payload = json.loads(exported)
    assert payload["offers"][0]["extra_share_amount"] == "100.00"
    assert payload["offers"][0]["extra_share_note"] == "Harici hakediş"

    preview = preview_offer_json(uow, exported)

    assert preview.rows[0].decision == "skip"
    assert preview.rows[0].values["status"] == "Değişiklik yok"
    result = commit_offer_json(
        uow,
        file_name="teklifler.json",
        file_type="json",
        source=exported,
        decisions={},
    )
    assert result.created_count == 0
    assert result.updated_count == 0
    assert result.skipped_count == 1


def test_offer_json_changed_customer_updates_draft() -> None:
    uow, product = _product_uow()
    create_offer(
        uow,
        OfferInput(
            customer_name="Eski Müşteri",
            customer_phone="555",
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 2),),
        ),
    )
    payload = json.loads(export_offers_json(uow))
    payload["offers"][0]["customer_name"] = "Yeni Müşteri"
    source = json.dumps(payload, ensure_ascii=False).encode()

    preview = preview_offer_json(uow, source)

    assert preview.rows[0].decision == "update"
    result = commit_offer_json(
        uow,
        file_name="teklifler.json",
        file_type="json",
        source=source,
        decisions={},
    )
    assert result.updated_count == 1
    imported = next(iter(uow.offers.offers.values()))
    assert imported.customer_name == "Yeni Müşteri"
    assert imported.customer_phone == "555"


def test_offer_json_export_omits_customer_phone() -> None:
    uow, product = _product_uow()
    create_offer(
        uow,
        OfferInput(
            customer_name="Telefon Gizli",
            customer_phone="555",
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1),),
        ),
    )

    payload = json.loads(export_offers_json(uow))

    assert "customer_phone" not in payload["offers"][0]
    assert "555" not in json.dumps(payload, ensure_ascii=False)


def test_reservation_json_export_and_import_round_trip() -> None:
    uow, product = _product_uow()
    created = create_reservation(
        uow,
        "JSON Rezervasyon",
        (NewReservationItem(product.id, 2),),
        reservation_date=datetime(2026, 11, 10, tzinfo=UTC),
        note="not",
    )
    line = uow.reservations.get_items(created.id)[0]
    line.delivered_quantity = 1
    line.status = "delivery_requested"

    exported = export_reservations_json(uow)
    payload = json.loads(exported)
    assert payload["schema_version"] == "1.0"
    item = payload["reservations"][0]
    assert item["items"][0]["product_id"] == "9000"
    assert item["items"][0]["delivered_quantity"] == 1
    assert item["items"][0]["status"] == "delivery_requested"

    new_uow, _product = _product_uow()
    preview = preview_reservation_json(new_uow, exported)
    assert len(preview.rows) == 1
    assert not preview.rows[0].errors
    result = commit_reservation_json(
        new_uow,
        file_name="rezervasyonlar.json",
        file_type="json",
        source=exported,
        decisions={},
    )
    assert result.created_count == 1
    imported = next(iter(new_uow.reservations.reservations.values()))
    assert imported.customer_name == "JSON Rezervasyon"
    imported_items = new_uow.reservations.get_items(imported.id)
    assert len(imported_items) == 1
    assert imported_items[0].delivered_quantity == 1
    assert imported_items[0].status == "delivery_requested"


def test_reservation_json_missing_reminder_uses_configured_months() -> None:
    uow, _product = _product_uow()
    update_reservation_settings(uow, 6)
    source = json.dumps(
        {
            "schema_version": "1.0",
            "reservations": [
                {
                    "reservation_number": 50,
                    "customer_name": "JSON Müşteri",
                    "reservation_date": "2026-11-10T09:00:00+00:00",
                    "items": [
                        {
                            "product_id": "9000",
                            "product_name": "Buzdolabı",
                            "quantity": 1,
                        }
                    ],
                }
            ],
        }
    ).encode()

    result = commit_reservation_json(
        uow,
        file_name="rezervasyonlar.json",
        file_type="json",
        source=source,
        decisions={},
    )

    assert result.created_count == 1
    imported = next(
        reservation
        for reservation in uow.reservations.reservations.values()
        if reservation.customer_name == "JSON Müşteri"
    )
    assert imported.reminder_due_at == datetime(2027, 5, 10, 9, 0, tzinfo=UTC)


def test_offer_json_import_rejects_unknown_product() -> None:
    uow, _product = _product_uow()
    source = json.dumps(
        {
            "schema_version": "1.0",
            "offers": [
                {
                    "offer_number": 1,
                    "customer_name": "Eksik Ürün",
                    "payment_type": "cash",
                    "items": [
                        {
                            "product_name": "Yok",
                            "product_id": "999999",
                            "quantity": 1,
                        }
                    ],
                }
            ],
        }
    ).encode()

    preview = preview_offer_json(uow, source)

    assert preview.rows[0].errors
    result = commit_offer_json(
        uow,
        file_name="teklifler.json",
        file_type="json",
        source=source,
        decisions={},
    )
    assert result.error_count == 1
    assert not uow.offers.offers


def test_offer_json_preview_orders_problematic_update_create_skip() -> None:
    uow, product = _product_uow()
    skip_id = create_offer(
        uow,
        OfferInput(
            customer_name="Skip Müşteri",
            customer_phone="555",
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1),),
        ),
    )
    update_id = create_offer(
        uow,
        OfferInput(
            customer_name="Update Müşteri",
            customer_phone="555",
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1),),
        ),
    )
    skip_no = uow.offers.get(skip_id).offer_number
    update_no = uow.offers.get(update_id).offer_number

    # Scrambled order: create, error, skip, update.
    payload = {
        "schema_version": "1.0",
        "offers": [
            {
                "customer_name": "Yeni Teklif",
                "payment_type": "cash",
                "items": [{"product_id": "9000", "quantity": 1}],
            },
            {
                "customer_name": "Hatalı Teklif",
                "payment_type": "cash",
                "items": [{"product_id": "999999", "quantity": 1}],
            },
            {
                "offer_number": skip_no,
                "customer_name": "Skip Müşteri",
                "customer_phone": "555",
                "payment_type": "cash",
                "items": [{"product_id": "9000", "quantity": 1}],
            },
            {
                "offer_number": update_no,
                "customer_name": "Update Müşteri Yeni",
                "customer_phone": "555",
                "payment_type": "cash",
                "items": [{"product_id": "9000", "quantity": 1}],
            },
        ],
    }
    source = json.dumps(payload, ensure_ascii=False).encode()

    preview = preview_offer_json(uow, source)

    assert [row.decision for row in preview.rows] == [
        "error",
        "update",
        "create",
        "skip",
    ]
