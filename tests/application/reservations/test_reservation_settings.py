from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from bayios.adapters.db.models.products import Product
from bayios.application.errors import ValidationError
from bayios.application.reservations import (
    NewReservationItem,
    create_reservation,
    get_reservation_detail,
    get_reservation_settings,
    update_reservation,
    update_reservation_settings,
)
from tests.fakes import FakeUnitOfWork

NOW = datetime(2026, 11, 10, 9, 0, tzinfo=UTC)


def _uow_with_product() -> tuple[FakeUnitOfWork, Product]:
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="07325 A",
        name_normalized="07325 a",
        regular_price=Decimal("100.00"),
        physical_stock=5,
    )
    uow.products.add(product)
    return uow, product


def test_settings_default_to_thirteen_months() -> None:
    uow, _product = _uow_with_product()

    settings = get_reservation_settings(uow)

    assert settings.reminder_months == 13
    assert settings.updated_at is None
    assert settings.updated_by_name is None


def test_new_reservation_uses_configured_reminder_months() -> None:
    uow, product = _uow_with_product()
    update_reservation_settings(uow, 12)

    reservation_id = create_reservation(
        uow,
        "Ayşe",
        (NewReservationItem(product.id, 1),),
        reservation_date=NOW,
    ).id

    detail = get_reservation_detail(uow, reservation_id, now=NOW)
    assert detail is not None
    assert detail.reminder_due_at == datetime(2027, 11, 10, 9, 0, tzinfo=UTC)


def test_existing_reservation_keeps_its_reminder_date_after_setting_change() -> None:
    uow, product = _uow_with_product()
    reservation_id = create_reservation(
        uow,
        "Ayşe",
        (NewReservationItem(product.id, 1),),
        reservation_date=NOW,
    ).id

    update_reservation_settings(uow, 6)

    detail = get_reservation_detail(uow, reservation_id, now=NOW)
    assert detail is not None
    assert detail.reminder_due_at == datetime(2027, 12, 10, 9, 0, tzinfo=UTC)


def test_date_edit_recalculates_pending_reminder_with_new_setting() -> None:
    uow, product = _uow_with_product()
    update_reservation_settings(uow, 12)
    reservation_id = create_reservation(
        uow,
        "Ayşe",
        (NewReservationItem(product.id, 1),),
        reservation_date=NOW,
    ).id

    update_reservation(
        uow,
        reservation_id,
        "Ayşe",
        reservation_date=datetime(2027, 1, 10, 9, 0, tzinfo=UTC),
    )

    detail = get_reservation_detail(uow, reservation_id, now=NOW)
    assert detail is not None
    assert detail.reminder_due_at == datetime(2028, 1, 10, 9, 0, tzinfo=UTC)


@pytest.mark.parametrize("months", [0, 61, -1])
def test_invalid_reminder_months_are_rejected(months: int) -> None:
    uow, _product = _uow_with_product()

    with pytest.raises(ValidationError, match="1 ile 60"):
        update_reservation_settings(uow, months)

    assert get_reservation_settings(uow).reminder_months == 13


def test_non_integer_reminder_months_are_rejected() -> None:
    uow, _product = _uow_with_product()

    with pytest.raises(ValidationError, match="tam sayı"):
        update_reservation_settings(uow, None)  # type: ignore[arg-type]
