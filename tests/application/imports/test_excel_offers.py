from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from types import TracebackType
from typing import Self

from openpyxl import load_workbook

from bayios.adapters.db.models.products import Product
from bayios.application.imports.offers import (
    commit_offer_import,
    preview_offer_import,
)
from bayios.application.offers import (
    OfferInput,
    OfferItemInput,
    build_offer_profit_summary,
    create_offer,
    get_offer_detail,
)
from bayios.application.offers.io import export_offers_xlsx, offer_import_template
from bayios.domain.commissions import CardType, PaymentChannel
from bayios.domain.offers import PaymentType
from tests.fakes import FakeUnitOfWork


class NonReentrantFakeUnitOfWork(FakeUnitOfWork):
    def __init__(self) -> None:
        super().__init__()
        self._active = False

    def __enter__(self) -> Self:
        if self._active:
            raise RuntimeError("UnitOfWork is already active")
        self._active = True
        try:
            return super().__enter__()
        except BaseException:
            self._active = False
            raise

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        try:
            super().__exit__(exc_type, exc, tb)
        finally:
            self._active = False


def _card_offer_without_bank() -> tuple[FakeUnitOfWork, uuid.UUID]:
    from bayios.adapters.db.models.commissions import (
        CommissionPeriod,
        CommissionRate,
    )
    from bayios.domain.commissions import period_bounds

    uow = FakeUnitOfWork()
    now = datetime.now(UTC)
    start, end = period_bounds(now.year, now.month)
    period = CommissionPeriod(
        id=uuid.uuid4(),
        period_key=now.strftime("%Y-%m"),
        valid_from=start,
        valid_until=end,
        status="active",
    )
    uow.commissions.add_period(period)
    for installment in range(1, 4):
        uow.commissions.add_rate(
            CommissionRate(
                id=uuid.uuid4(),
                period_id=period.id,
                channel="chippin",
                bank_id=None,
                product_group=None,
                installment_count=installment,
                commission_percent=Decimal(3),
                scope_key=f"chippin|-|-|-|{installment}",
            )
        )
    product = Product(
        id=uuid.uuid4(),
        name="Buzdolabı",
        name_normalized="buzdolabı",
        regular_price=Decimal(10000),
        physical_stock=1,
    )
    uow.products.add(product)
    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Ayşe",
            customer_phone=None,
            payment_type=PaymentType.CARD,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1),),
            channel=PaymentChannel.CHIPPIN,
            installment_count=1,
            card_type=CardType.CONSUMER,
        ),
    )
    return uow, offer_id


def test_offer_import_can_create_missing_bank_when_enabled() -> None:
    from bayios.adapters.db.models.offers import Offer

    uow, offer_id = _card_offer_without_bank()
    data = export_offers_xlsx(uow)
    workbook = load_workbook(io.BytesIO(data))
    sheet = workbook["Teklifler"]
    headers = [sheet.cell(row=1, column=index).value for index in range(1, sheet.max_column + 1)]
    bank_column = headers.index("Banka") + 1
    sheet.cell(row=2, column=bank_column, value="AKBANK")
    stream = io.BytesIO()
    workbook.save(stream)
    modified = stream.getvalue()

    without = preview_offer_import(uow, modified)
    assert any("Banka bulunamadı" in error for error in without.rows[0].errors)

    preview = preview_offer_import(uow, modified, auto_create_banks=True)
    assert not preview.rows[0].errors
    assert any("Yeni banka" in warning for warning in preview.rows[0].warnings)

    commit_offer_import(
        uow,
        file_name="teklifler.xlsx",
        file_type="xlsx",
        source=modified,
        decisions={},
        commit_token="offers-new-bank",
        auto_create_banks=True,
    )
    bank = next(iter(uow.commissions.banks.values()))
    assert bank.name == "Akbank"
    offer = uow.offers.get(offer_id)
    assert isinstance(offer, Offer)
    assert offer.bank_id == bank.id



def _fixture() -> tuple[FakeUnitOfWork, uuid.UUID]:
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="Buzdolabı",
        name_normalized="buzdolabı",
        regular_price=Decimal(50000),
        website_discounted_price=Decimal(46000),
        cost_price=Decimal(36000),
        physical_stock=1,
    )
    uow.products.add(product)
    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Ayşe",
            customer_phone="555",
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1),),
        ),
    )
    return uow, offer_id


def test_offer_profit_summary_has_commission_and_profit() -> None:
    uow, offer_id = _fixture()
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    summary = build_offer_profit_summary(detail)
    assert len(summary.lines) == 1
    line = summary.lines[0]
    assert line.sale_price == Decimal("41400.00")
    assert line.cost == Decimal(36000)
    assert line.total_revenue == Decimal("44800.00")
    assert line.profit == Decimal("8800.00")
    assert summary.total_profit == Decimal("8800.00")


def test_offer_export_has_three_sheets_and_profit_rows() -> None:
    uow, _offer_id = _fixture()
    data = export_offers_xlsx(uow)
    workbook = load_workbook(io.BytesIO(data))
    assert workbook.sheetnames == ["Teklifler", "Teklif Satırları", "Kâr Detayı", "Kullanım"]
    assert workbook["Teklifler"]["A1"].value == "Teklif No"
    main_sheet = workbook["Teklifler"]
    assert main_sheet.cell(row=1, column=main_sheet.max_column).value == "Ürünler"
    assert "Buzdolabı" in str(main_sheet.cell(row=2, column=main_sheet.max_column).value)
    assert workbook["Kâr Detayı"]["J1"].value == "Maliyet"
    assert workbook["Kâr Detayı"].max_row == 2
    item_headers = [
        cell.value for cell in workbook["Teklif Satırları"][1]
    ]
    assert "Nakit Birim Fiyat" in item_headers
    assert "Kart Birim Fiyat" in item_headers


def test_offer_export_and_template_omit_customer_phone() -> None:
    uow, _offer_id = _fixture()
    workbook = load_workbook(io.BytesIO(export_offers_xlsx(uow)))
    sheet = workbook["Teklifler"]
    headers = [
        sheet.cell(row=1, column=index).value
        for index in range(1, sheet.max_column + 1)
    ]
    assert "Telefon" not in headers
    assert all(
        "555" not in str(cell.value or "")
        for row in sheet.iter_rows()
        for cell in row
    )

    template = load_workbook(io.BytesIO(offer_import_template()))
    template_headers = [
        cell.value for cell in template["Teklifler"][1]
    ]
    assert "Telefon" not in template_headers


def test_offer_extra_share_round_trip() -> None:
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="Ek Hakedişli Ürün",
        name_normalized="ek hakedişli ürün",
        regular_price=Decimal(10000),
        physical_stock=1,
    )
    uow.products.add(product)
    create_offer(
        uow,
        OfferInput(
            customer_name="Ek Hakediş Müşterisi",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1),),
            extra_share_amount=Decimal("100.00"),
            extra_share_note="Harici hakediş",
        ),
    )

    data = export_offers_xlsx(uow)
    workbook = load_workbook(io.BytesIO(data))
    sheet = workbook["Teklifler"]
    headers = [
        sheet.cell(row=1, column=index).value
        for index in range(1, sheet.max_column + 1)
    ]
    extra_column = headers.index("Ek Hakediş") + 1
    assert float(sheet.cell(row=2, column=extra_column).value) == 100.0

    preview = preview_offer_import(uow, data)
    assert preview.rows[0].decision == "skip"


def test_offer_round_trip_skips_unchanged_draft() -> None:
    uow, offer_id = _fixture()
    data = export_offers_xlsx(uow)
    preview = preview_offer_import(uow, data)
    assert len(preview.rows) == 1
    assert preview.rows[0].decision == "skip"
    assert preview.rows[0].values["status"] == "Değişiklik yok"
    result = commit_offer_import(
        uow,
        file_name="teklif.xlsx",
        file_type="xlsx",
        source=data,
        decisions={},
        commit_token="offer-roundtrip",
    )
    assert result.updated_count == 0
    assert result.skipped_count == 1
    assert len(uow.offers.offers) == 1
    assert offer_id in uow.offers.offers
    assert uow.offers.get(offer_id).customer_phone == "555"


def test_offer_import_replay_does_not_parse_retried_upload() -> None:
    uow, _offer_id = _fixture()
    source = export_offers_xlsx(uow)
    first = commit_offer_import(
        uow,
        file_name="teklif.xlsx",
        file_type="xlsx",
        source=source,
        decisions={},
        commit_token="offers-replay",
    )

    replay = commit_offer_import(
        uow,
        file_name="teklif.xlsx",
        file_type="xlsx",
        source=b"invalid workbook",
        decisions={},
        commit_token="offers-replay",
    )

    assert replay == first


def test_offer_import_does_not_nest_unit_of_work() -> None:
    uow = NonReentrantFakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="Buzdolabı",
        name_normalized="buzdolabı",
        regular_price=Decimal("10000.00"),
        physical_stock=1,
    )
    uow.products.add(product)
    create_offer(
        uow,
        OfferInput(
            customer_name="Ayşe",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1),),
        ),
    )

    result = commit_offer_import(
        uow,
        file_name="teklif.xlsx",
        file_type="xlsx",
        source=export_offers_xlsx(uow),
        decisions={},
    )

    assert result.skipped_count == 1


def test_offer_import_template_round_trip_reads_gift_column() -> None:
    uow, _offer_id = _fixture()
    workbook = load_workbook(io.BytesIO(offer_import_template()))
    sheet = workbook["Teklifler"]
    headers = [
        sheet.cell(row=1, column=index).value
        for index in range(1, sheet.max_column + 1)
    ]
    values = {
        "Teklif Anahtarı": "T1",
        "Müşteri Adı": "Yeni Müşteri",
        "Ödeme Türü": "Nakit",
        "Kart Bayi İndirimi %": 10,
        "Nakit Bayi İndirimi %": 10,
        "Ürün Adı": "Buzdolabı",
        "Adet": 1,
        "Hediye Durumu": "Hayır",
        "Hediye Ürün": "Hayır",
        "Nakit Birim Fiyat": 40000,
        "Kart Birim Fiyat": 40000,
    }
    sheet.append([values.get(header) for header in headers])
    stream = io.BytesIO()
    workbook.save(stream)

    preview = preview_offer_import(uow, stream.getvalue())

    assert len(preview.rows) == 1
    assert not preview.rows[0].errors, preview.rows[0].errors
    assert preview.rows[0].decision == "create"
    assert "Tanınmayan kolon: Hediye Ürün" not in preview.rows[0].warnings


def test_offer_import_resolves_product_by_external_id_before_name() -> None:
    uow, _offer_id = _card_offer_without_bank()
    product = next(iter(uow.products.get_all()))
    product.external_id = "9000"
    data = export_offers_xlsx(uow)
    workbook = load_workbook(io.BytesIO(data))
    sheet = workbook["Teklif Satırları"]
    headers = [
        sheet.cell(row=1, column=index).value
        for index in range(1, sheet.max_column + 1)
    ]
    name_column = headers.index("Ürün Adı") + 1
    id_column = headers.index("Ürün ID") + 1
    sheet.cell(row=2, column=name_column, value="Tamamen Farkli Ad")
    stream = io.BytesIO()
    workbook.save(stream)
    modified = stream.getvalue()

    preview = preview_offer_import(uow, modified)
    assert not preview.rows[0].errors, preview.rows[0].errors

    sheet.cell(row=2, column=id_column, value="9999")
    stream = io.BytesIO()
    workbook.save(stream)
    missing = preview_offer_import(uow, stream.getvalue())
    assert any("Ürün ID bulunamadı" in error for error in missing.rows[0].errors)


def test_offer_import_preview_orders_problematic_update_create_skip() -> None:
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="Buzdolabı",
        name_normalized="buzdolabı",
        regular_price=Decimal(50000),
        website_discounted_price=Decimal(46000),
        cost_price=Decimal(36000),
        physical_stock=1,
    )
    uow.products.add(product)

    skip_id = create_offer(
        uow,
        OfferInput(
            customer_name="Skip Müşteri",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1),),
        ),
    )
    update_id = create_offer(
        uow,
        OfferInput(
            customer_name="Update Müşteri",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1),),
        ),
    )
    skip_no = uow.offers.get(skip_id).offer_number
    update_no = uow.offers.get(update_id).offer_number

    # Scrambled source order: create, error, skip, update.
    csv_bytes = (
        "Teklif No,Teklif Anahtarı,Müşteri Adı,Ödeme Türü,Ürün Adı,Adet,"
        "Kart Bayi İndirimi %,Nakit Bayi İndirimi %\n"
        ",CK-1,Yeni Teklif,Nakit,Buzdolabı,1,10,10\n"
        "888,,Hatalı Teklif,Nakit,Buzdolabı,1,10,10\n"
        f"{skip_no},,Skip Müşteri,Nakit,Buzdolabı,1,10,10\n"
        f"{update_no},,Update Müşteri Yeni,Nakit,Buzdolabı,1,10,10\n"
    ).encode()

    preview = preview_offer_import(uow, csv_bytes)

    assert [row.decision for row in preview.rows] == [
        "error",
        "update",
        "create",
        "skip",
    ]
