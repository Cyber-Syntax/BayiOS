from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO

from openpyxl import load_workbook

from bayios.adapters.db.models.products import Product
from bayios.application.offers import (
    OfferInput,
    OfferItemInput,
    create_offer,
    set_offer_status,
)
from bayios.application.offers.reporting import build_feasibility_report
from bayios.application.offers.reporting_io import export_feasibility_xlsx
from bayios.domain.offers import OfferStatus, PaymentType
from tests.fakes import FakeUnitOfWork


def _product(uow: FakeUnitOfWork, *, cost: Decimal | None = Decimal("600.00")) -> Product:
    product = Product(
        id=uuid.uuid4(),
        name="Fizibilite Ürünü",
        name_normalized="fizibilite ürünü",
        regular_price=Decimal("1000.00"),
        cost_price=cost,
        physical_stock=100,
    )
    uow.products.add(product)
    return product


def _offer(
    uow: FakeUnitOfWork,
    product: Product,
    *,
    created_at: datetime,
    quantity: int = 1,
    extra_share: Decimal = Decimal(0),
    accept: bool = True,
) -> uuid.UUID:
    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Fizibilite Müşterisi",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, quantity),),
            extra_share_amount=extra_share,
            created_at=created_at,
        ),
    )
    if accept:
        set_offer_status(uow, offer_id, OfferStatus.PRESENTED.value)
        set_offer_status(uow, offer_id, OfferStatus.ACCEPTED.value)
    return offer_id


def test_feasibility_report_groups_daily_and_uses_full_extra_share() -> None:
    uow = FakeUnitOfWork()
    product = _product(uow)
    _offer(
        uow,
        product,
        created_at=datetime(2026, 12, 1, 9, tzinfo=UTC),
        extra_share=Decimal("100.00"),
    )
    _offer(
        uow,
        product,
        created_at=datetime(2026, 12, 2, 9, tzinfo=UTC),
        quantity=2,
    )
    _offer(
        uow,
        product,
        created_at=datetime(2026, 11, 30, 9, tzinfo=UTC),
    )
    _offer(
        uow,
        product,
        created_at=datetime(2026, 12, 2, 10, tzinfo=UTC),
        accept=False,
    )

    report = build_feasibility_report(
        uow,
        status=OfferStatus.ACCEPTED.value,
        created_from=datetime(2026, 12, 1, tzinfo=UTC),
        created_to=datetime(2026, 12, 3, tzinfo=UTC),
        group_by="day",
    )

    assert [group.key for group in report.groups] == [
        "2026-12-01",
        "2026-12-02",
    ]
    assert report.totals.offer_count == 2
    assert report.totals.total_extra_share == Decimal("100.00")
    assert report.totals.total_sale == Decimal("2700.00")
    assert report.totals.total_cost == Decimal("1800.00")
    assert report.totals.total_revenue == Decimal("2800.00")
    assert report.totals.total_profit == Decimal("1000.00")
    assert report.totals.margin_percent == Decimal("35.71")
    assert report.totals.missing_cost_count == 0


def test_feasibility_report_groups_monthly() -> None:
    uow = FakeUnitOfWork()
    product = _product(uow)
    _offer(
        uow,
        product,
        created_at=datetime(2026, 11, 30, 9, tzinfo=UTC),
    )
    _offer(
        uow,
        product,
        created_at=datetime(2026, 12, 1, 9, tzinfo=UTC),
    )

    report = build_feasibility_report(uow, status=OfferStatus.ACCEPTED.value, group_by="month")

    assert [group.key for group in report.groups] == ["2026-11", "2026-12"]
    assert [group.label for group in report.groups] == ["11.2026", "12.2026"]
    assert report.totals.offer_count == 2


def test_feasibility_report_flags_missing_cost_and_hides_margin() -> None:
    uow = FakeUnitOfWork()
    product = _product(uow, cost=None)
    _offer(
        uow,
        product,
        created_at=datetime(2026, 12, 1, 9, tzinfo=UTC),
    )

    report = build_feasibility_report(
        uow,
        status=OfferStatus.ACCEPTED.value,
        group_by="day",
    )

    assert report.totals.missing_cost_count == 1
    assert report.totals.margin_percent is None
    assert report.rows[0].summary.has_missing_cost is True


def test_feasibility_export_has_summary_detail_and_extra_share_columns() -> None:
    uow = FakeUnitOfWork()
    product = _product(uow)
    _offer(
        uow,
        product,
        created_at=datetime(2026, 12, 1, 9, tzinfo=UTC),
        extra_share=Decimal("100.00"),
    )
    report = build_feasibility_report(
        uow,
        status=OfferStatus.ACCEPTED.value,
        group_by="day",
    )

    workbook = load_workbook(
        BytesIO(
            export_feasibility_xlsx(
                report,
                period_label="01.12.2026 - 01.12.2026",
                status_label="Kabul edildi",
            )
        )
    )

    assert workbook.sheetnames == ["Bilgi", "Özet", "Teklifler"]
    summary_headers = [cell.value for cell in workbook["Özet"][1]]
    detail_headers = [cell.value for cell in workbook["Teklifler"][1]]
    assert "Ek Hakediş" in summary_headers
    assert "Ek Hakediş" in detail_headers
    assert workbook["Özet"].max_row == 3
    assert workbook["Teklifler"].max_row == 2
