from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from bayios.adapters.db.models.offers import Offer, OfferItem
from bayios.adapters.db.models.products import Product
from bayios.application.campaigns import (
    CampaignInput,
    CampaignProductInput,
    create_campaign,
)
from bayios.application.errors import ValidationError
from bayios.application.offers import (
    OfferDetail,
    OfferInput,
    OfferItemInput,
    build_offer_line_analyses,
    build_offer_profit_summary,
    convert_offer_to_reservation,
    create_offer,
    get_offer_detail,
    preview_offer_basket,
    preview_offer_comparison,
    preview_offer_line,
    preview_offer_sale,
    refresh_offer_missing_costs,
    set_offer_status,
    sync_offer_costs,
    update_offer,
    update_offer_date,
)
from bayios.domain.campaigns import (
    BasePriceType,
    CampaignType,
    DiscountType,
    ProductRelationType,
)
from bayios.domain.commissions import CardType, PaymentChannel
from bayios.domain.offers import OfferStatus, PaymentType
from tests.fakes import FakeUnitOfWork


def test_odero_commission_uses_card_total_not_base_total() -> None:
    from bayios.adapters.db.models.commissions import (
        CommissionPeriod,
        CommissionRate,
    )
    from bayios.domain.commissions import period_bounds

    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="Buzdolabı",
        name_normalized="buzdolabi",
        regular_price=Decimal("21000.00"),
        website_discounted_price=Decimal("21000.00"),
        cost_price=Decimal("15000.00"),
        physical_stock=1,
    )
    uow.products.add(product)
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
    for tier, percent in (("under_20000", "4.00"), ("over_20000", "5.00")):
        uow.commissions.add_rate(
            CommissionRate(
                id=uuid.uuid4(),
                period_id=period.id,
                channel="odero",
                bank_id=None,
                product_group="other",
                amount_tier=tier,
                installment_count=1,
                commission_percent=Decimal(percent),
                scope_key=f"odero||other|{tier}|1",
            )
        )

    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Kart Müşteri",
            customer_phone=None,
            payment_type=PaymentType.CARD,
            dealer_discount_percent=Decimal(10),
            dealer_discount_cash_percent=Decimal(15),
            channel=PaymentChannel.ODERO,
            installment_count=1,
            card_type=CardType.CONSUMER,
            items=(OfferItemInput(product.id, 1),),
        ),
    )
    detail = get_offer_detail(uow, offer_id)

    assert detail is not None
    assert detail.offer.card_total == Decimal("18900.00")
    assert detail.offer.commission_percent_snapshot == Decimal("4.00")



def test_zero_website_price_does_not_create_phantom_oliz_share() -> None:
    from bayios.application.offers import build_offer_profit_summary

    uow, product_id = _active_card_uow()
    product = uow.products.products[product_id]
    product.website_discounted_price = Decimal("0.00")

    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Olizsiz",
            customer_phone=None,
            payment_type=PaymentType.CARD,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product_id, 1),),
            channel=PaymentChannel.POS,
            installment_count=2,
            card_type=CardType.CONSUMER,
        ),
    )
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    assert detail.items[0].base_price_used == Decimal("10000.00")
    assert detail.items[0].website_price_snapshot is None
    assert detail.items[0].unit_price_card == Decimal("9000.00")

    summary = build_offer_profit_summary(detail)
    line = summary.lines[0]
    assert line.oliz_share == Decimal("0.00")
    assert line.campaign_share == Decimal("0.00")
    assert line.net_after_commission == Decimal("8550.00")
    assert line.profit == Decimal("550.00")


def test_refresh_missing_cost_updates_only_missing_snapshots() -> None:
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="Maliyetsiz Ürün",
        name_normalized="maliyetsiz ürün",
        regular_price=Decimal("1000.00"),
        physical_stock=5,
    )
    uow.products.add(product)
    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Maliyet Sonradan",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(
                OfferItemInput(
                    product.id, 1, unit_price_cash=Decimal("900.00")
                ),
            ),
        ),
    )
    set_offer_status(uow, offer_id, OfferStatus.PRESENTED.value)
    set_offer_status(uow, offer_id, OfferStatus.ACCEPTED.value)
    product.cost_price = Decimal("600.00")

    detail_before = get_offer_detail(uow, offer_id)
    assert detail_before is not None
    assert detail_before.items[0].cost_price_snapshot is None
    price_before = detail_before.items[0].unit_price_cash

    count = refresh_offer_missing_costs(uow, offer_id)

    assert count == 1
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    assert detail.items[0].cost_price_snapshot == Decimal("600.00")
    assert detail.items[0].unit_price_cash == price_before
    assert detail.offer.cost_total == Decimal("600.00")
    summary = build_offer_profit_summary(detail)
    assert summary.total_profit == Decimal("300.00")
    history = uow.offers.get_history(offer_id)
    assert any("Eksik maliyet güncellendi" in row.note for row in history)


def test_refresh_missing_cost_rejects_when_still_missing() -> None:
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="Hâlâ Maliyetsiz",
        name_normalized="hâlâ maliyetsiz",
        regular_price=Decimal("1000.00"),
        physical_stock=5,
    )
    uow.products.add(product)
    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Maliyet Bekliyor",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1),),
        ),
    )
    set_offer_status(uow, offer_id, OfferStatus.PRESENTED.value)
    set_offer_status(uow, offer_id, OfferStatus.ACCEPTED.value)
    before_history = len(uow.offers.get_history(offer_id))

    with pytest.raises(ValidationError, match="hâlâ maliyet yok"):
        refresh_offer_missing_costs(uow, offer_id)

    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    assert detail.items[0].cost_price_snapshot is None
    assert len(uow.offers.get_history(offer_id)) == before_history


def test_sync_offer_costs_changes_snapshot_only_when_explicitly_requested() -> None:
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="Maliyet Snapshot Test Ürünü",
        name_normalized="maliyet snapshot test ürünü",
        # Fictional values for this unit test, independent of database records.
        regular_price=Decimal("1200.00"),
        cost_price=Decimal("800.00"),
        physical_stock=2,
    )
    uow.products.add(product)
    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Snapshot Kontrolü",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(0),
            items=(OfferItemInput(product.id, 1, unit_price_cash=Decimal("1000.00")),),
        ),
    )

    product.cost_price = Decimal("900.00")
    before = get_offer_detail(uow, offer_id)
    assert before is not None
    assert before.items[0].cost_price_snapshot == Decimal("800.00")

    count = sync_offer_costs(uow, offer_id)

    after = get_offer_detail(uow, offer_id)
    assert count == 1
    assert after is not None
    assert after.items[0].cost_price_snapshot == Decimal("900.00")


def test_update_offer_date_preserves_snapshots_and_writes_history() -> None:
    uow, _product, offer_id = _quick_offer_fixture(stock=5, quantity=1)
    before = get_offer_detail(uow, offer_id)
    assert before is not None
    before_item = before.items[0]
    before_prices = (
        before_item.unit_price_cash,
        before_item.unit_price_card,
        before_item.cost_price_snapshot,
        before_item.regular_price_snapshot,
    )

    update_offer_date(uow, offer_id, date(2026, 1, 2))

    after = get_offer_detail(uow, offer_id)
    assert after is not None
    assert after.offer.created_at.date() == date(2026, 1, 2)
    after_item = after.items[0]
    assert (
        after_item.unit_price_cash,
        after_item.unit_price_card,
        after_item.cost_price_snapshot,
        after_item.regular_price_snapshot,
    ) == before_prices
    history = uow.offers.get_history(offer_id)
    assert any("Teklif tarihi değiştirildi" in row.note for row in history)


def test_update_offer_can_change_date_with_flag() -> None:
    uow, product, offer_id = _quick_offer_fixture(stock=5, quantity=1)
    update_offer(
        uow,
        offer_id,
        OfferInput(
            customer_name="Ayşe",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1),),
            created_at=datetime(2026, 2, 3, 12, tzinfo=UTC),
        ),
        update_created_at=True,
    )

    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    assert detail.offer.created_at.date() == date(2026, 2, 3)


def test_extra_share_is_added_at_full_value() -> None:
    uow, product, offer_id = _quick_offer_fixture(stock=5, quantity=1)
    baseline_detail = get_offer_detail(uow, offer_id)
    assert baseline_detail is not None
    baseline = build_offer_profit_summary(baseline_detail)

    update_offer(
        uow,
        offer_id,
        OfferInput(
            customer_name="Ayşe",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1),),
            extra_share_amount=Decimal("100.00"),
            extra_share_note="Harici kampanya hakedişi",
        ),
    )

    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    assert detail.offer.extra_share_amount == Decimal("100.00")
    assert detail.offer.extra_share_note == "Harici kampanya hakedişi"
    summary = build_offer_profit_summary(detail)
    assert summary.extra_share == Decimal("100.00")
    assert summary.total_revenue == baseline.total_revenue + Decimal("100.00")
    assert summary.total_profit == baseline.total_profit + Decimal("100.00")


def test_negative_extra_share_is_rejected() -> None:
    uow, product, offer_id = _quick_offer_fixture(stock=5, quantity=1)

    with pytest.raises(ValidationError, match="Ek hakediş negatif olamaz"):
        update_offer(
            uow,
            offer_id,
            OfferInput(
                customer_name="Ayşe",
                customer_phone=None,
                payment_type=PaymentType.CASH,
                dealer_discount_percent=Decimal(10),
                items=(OfferItemInput(product.id, 1),),
                extra_share_amount=Decimal("-0.01"),
            ),
        )


def test_category_cap_applies_to_card_offer() -> None:
    from bayios.adapters.db.models.commissions import CommissionLimit
    from bayios.adapters.db.models.products import ProductCategory

    uow, product_id = _active_card_uow()
    category = ProductCategory(
        id=uuid.uuid4(), name="TV", name_normalized="tv", commission_group="other"
    )
    uow.products.add_category(category)
    product = uow.products.products[product_id]
    product.category_id = category.id
    period = next(iter(uow.commissions.periods.values()))
    uow.commissions.add_limit(
        CommissionLimit(
            id=uuid.uuid4(),
            period_id=period.id,
            channel=None,
            bank_id=None,
            product_group=None,
            category_id=category.id,
            card_type=None,
            max_installments=2,
            scope_key=f"-|-|-|{category.id}|-",
        )
    )

    with pytest.raises(ValidationError, match="en fazla 2"):
        create_offer(
            uow,
            OfferInput(
                customer_name="Ayşe",
                customer_phone=None,
                payment_type=PaymentType.CARD,
                dealer_discount_percent=Decimal(10),
                items=(OfferItemInput(product_id, 1),),
                channel=PaymentChannel.POS,
                installment_count=3,
                card_type=CardType.CONSUMER,
            ),
        )



def _active_card_uow(
    *,
    bank_id: uuid.UUID | None = None,
) -> tuple[FakeUnitOfWork, uuid.UUID]:
    from bayios.adapters.db.models.commissions import (
        Bank,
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
    if bank_id is not None:
        uow.commissions.add_bank(
            Bank(
                id=bank_id,
                name="Akbank",
                name_normalized="akbank",
                is_active=True,
            )
        )
    for installment in range(1, 4):
        uow.commissions.add_rate(
            CommissionRate(
                id=uuid.uuid4(),
                period_id=period.id,
                channel="pos",
                bank_id=None,
                product_group="other",
                amount_tier=None,
                installment_count=installment,
                commission_percent=Decimal(5),
                scope_key=f"pos|-|other|-|{installment}",
            )
        )
    product = Product(
        id=uuid.uuid4(),
        name="Buzdolabı",
        name_normalized="buzdolabı",
        regular_price=Decimal("10000.00"),
        cost_price=Decimal("8000.00"),
        physical_stock=1,
    )
    uow.products.add(product)
    return uow, product.id


def test_card_offer_stores_card_network() -> None:
    uow, product_id = _active_card_uow()
    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Kart Ağı",
            customer_phone=None,
            payment_type=PaymentType.CARD,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product_id, 1),),
            channel=PaymentChannel.POS,
            card_network="World",
            installment_count=2,
            card_type=CardType.CONSUMER,
        ),
    )
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    assert detail.offer.card_network == "World"


def test_card_offer_can_be_saved_without_bank() -> None:
    uow, product_id = _active_card_uow()
    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Ayşe",
            customer_phone=None,
            payment_type=PaymentType.CARD,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product_id, 1),),
            channel=PaymentChannel.POS,
            installment_count=2,
            card_type=CardType.CONSUMER,
        ),
    )
    offer = uow.offers.get(offer_id)

    assert offer is not None
    assert offer.bank_id is None
    assert offer.bank_name_snapshot is None
    assert offer.commission_source == "general"
    assert offer.commission_percent_snapshot == Decimal(5)


def test_card_offer_snapshots_bank_name() -> None:
    bank_id = uuid.uuid4()
    uow, product_id = _active_card_uow(bank_id=bank_id)
    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Ayşe",
            customer_phone=None,
            payment_type=PaymentType.CARD,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product_id, 1),),
            channel=PaymentChannel.POS,
            bank_id=bank_id,
            installment_count=2,
            card_type=CardType.CONSUMER,
        ),
    )
    offer = uow.offers.get(offer_id)

    assert offer is not None
    assert offer.bank_name_snapshot == "Akbank"
    assert offer.commission_source == "general"



def test_create_cash_offer_and_status_history() -> None:
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="Buzdolabı",
        name_normalized="buzdolabı",
        regular_price=Decimal("50000.00"),
        website_discounted_price=Decimal("46000.00"),
        cost_price=Decimal("36000.00"),
        physical_stock=1,
    )
    uow.products.add(product)

    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Ayşe Yılmaz",
            customer_phone="555",
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1),),
        ),
    )
    detail = get_offer_detail(uow, offer_id)

    assert detail is not None
    assert detail.offer.status == OfferStatus.DRAFT.value
    assert detail.items[0].unit_price_cash == Decimal("41400.00")
    assert detail.offer.selected_total == Decimal("41400.00")

    set_offer_status(uow, offer_id, OfferStatus.PRESENTED.value)
    set_offer_status(uow, offer_id, OfferStatus.ACCEPTED.value)
    reservation_id = convert_offer_to_reservation(uow, offer_id)
    retry_id = convert_offer_to_reservation(uow, offer_id)

    assert retry_id == reservation_id
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    assert detail.offer.converted_reservation_id == reservation_id


def test_presented_offer_cannot_be_updated() -> None:
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="Fırın",
        name_normalized="fırın",
        regular_price=Decimal("10000.00"),
        physical_stock=1,
    )
    uow.products.add(product)
    data = OfferInput(
        customer_name="Ayşe",
        customer_phone=None,
        payment_type=PaymentType.CASH,
        dealer_discount_percent=Decimal(10),
        items=(OfferItemInput(product.id, 1),),
    )
    offer_id = create_offer(uow, data)
    set_offer_status(uow, offer_id, OfferStatus.PRESENTED.value)

    with pytest.raises(ValidationError, match="taslak"):
        update_offer(uow, offer_id, data)


def test_line_analysis_shows_commission_and_campaign_share() -> None:
    offer = Offer(
        id=uuid.uuid4(),
        payment_type="card",
        installment_count=10,
        commission_percent_snapshot=Decimal(10),
        commission_options_snapshot=[{"installment": 10, "percent": "10"}],
        dealer_share_percent_snapshot=Decimal(85),
    )
    item = OfferItem(
        id=uuid.uuid4(),
        offer_id=offer.id,
        product_name_snapshot="Klima",
        quantity=1,
        regular_price_snapshot=Decimal(49000),
        cost_price_snapshot=Decimal(52000),
        unit_price_card=Decimal(49000),
        dealer_discount_percent=Decimal(10),
        campaign_name_snapshot="Düğün",
        campaign_snapshot={"discount_type": "percent", "discount_value": "10"},
        position=0,
    )

    analysis = build_offer_line_analyses(
        OfferDetail(offer=offer, items=(item,), history=())
    )
    row = analysis[0].installments[0]

    assert row.commission_percent == Decimal(10)
    assert row.net_after_commission == Decimal("44100.00")
    assert row.campaign_share == Decimal("4165.00")
    assert row.total_revenue == Decimal("48265.00")
    assert row.profit == Decimal("-3735.00")


def test_campaign_discount_is_not_dealer_discount_applied_twice() -> None:
    from bayios.application.offers import build_offer_profit_summary

    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="Klima",
        name_normalized="klima",
        regular_price=Decimal("10000.00"),
        cost_price=Decimal("8000.00"),
        physical_stock=1,
    )
    uow.products.add(product)
    now = datetime.now(UTC)
    create_campaign(
        uow,
        CampaignInput(
            name="Yüzde 20",
            campaign_type=CampaignType.PRODUCT_DISCOUNT,
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=30),
            base_price_type=BasePriceType.REGULAR,
            discount_type=DiscountType.PERCENT,
            discount_value=Decimal(20),
            products=(
                CampaignProductInput(product.id, ProductRelationType.BENEFIT),
            ),
        ),
    )

    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Kampanya",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1, auto_campaign=True),),
        ),
    )
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    assert detail.offer.pricing_version == "v2"
    assert detail.offer.regular_total == Decimal("10000.00")
    assert detail.offer.company_discount_total == Decimal("2000.00")
    assert detail.offer.cost_total == Decimal("8000.00")
    item = detail.items[0]
    assert item.company_discount_source == "campaign"
    assert item.company_discount_amount == Decimal("2000.00")
    assert item.company_share_amount == Decimal("2000.00")
    assert item.base_price_used == Decimal("8000.00")
    assert item.unit_price_cash == Decimal("7200.00")
    assert item.campaign_snapshot["campaign_discount_amount"] == "2000.00"

    summary = build_offer_profit_summary(detail)
    line = summary.lines[0]
    assert line.campaign_share == Decimal("1700.00")
    assert line.total_revenue == Decimal("8900.00")
    assert line.profit == Decimal("900.00")


def test_offer_auto_assigns_active_campaign() -> None:
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="Klima",
        name_normalized="klima",
        regular_price=Decimal("10000.00"),
        cost_price=Decimal("8000.00"),
        physical_stock=1,
    )
    uow.products.add(product)
    now = datetime.now(UTC)
    create_campaign(
        uow,
        CampaignInput(
            name="Düğün",
            campaign_type=CampaignType.PRODUCT_DISCOUNT,
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=30),
            base_price_type=BasePriceType.REGULAR,
            discount_type=DiscountType.PERCENT,
            discount_value=Decimal(10),
            products=(
                CampaignProductInput(
                    product.id, ProductRelationType.BENEFIT
                ),
            ),
        ),
    )

    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Ayşe",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(
                OfferItemInput(
                    product.id, 1, auto_campaign=True
                ),
            ),
        ),
    )
    detail = get_offer_detail(uow, offer_id)

    assert detail is not None
    assert detail.items[0].campaign_snapshot is not None
    assert detail.items[0].campaign_name_snapshot == "Düğün"


def _quick_offer_fixture(stock: int = 5, quantity: int = 2):
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="Buzdolabı",
        name_normalized="buzdolabı",
        regular_price=Decimal("50000.00"),
        cost_price=Decimal("36000.00"),
        physical_stock=stock,
    )
    uow.products.add(product)
    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Ayşe",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, quantity),),
        ),
    )
    return uow, product, offer_id


def test_reserve_offer_is_quick_and_idempotent() -> None:
    from bayios.application.offers import reserve_offer

    uow, product, offer_id = _quick_offer_fixture()
    reservation_id = reserve_offer(uow, offer_id)
    retry_id = reserve_offer(uow, offer_id)

    assert retry_id == reservation_id
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    assert detail.offer.status == OfferStatus.ACCEPTED.value
    assert detail.offer.converted_reservation_id == reservation_id
    reservation = uow.reservations.get(reservation_id)
    assert reservation is not None
    assert len(uow.reservations.get_items(reservation_id)) == 1
    assert product.physical_stock == 5


def test_sell_offer_delivers_all_lines_and_reduces_stock() -> None:
    from bayios.application.offers import sell_offer

    uow, product, offer_id = _quick_offer_fixture(stock=5, quantity=2)
    reservation_id = sell_offer(uow, offer_id)

    with pytest.raises(ValidationError, match="zaten satılmış"):
        sell_offer(uow, offer_id)
    assert product.physical_stock == 3
    lines = uow.reservations.get_items(reservation_id)
    assert len(lines) == 1
    assert lines[0].delivered_quantity == 2
    assert lines[0].status == "delivered"
    assert len(uow.products.get_stock_movements(product.id)) == 1


def test_delete_sold_offer_returns_stock_and_preserves_reservation_history() -> None:
    from bayios.application.errors import NotFoundError
    from bayios.application.offers import delete_offer, sell_offer

    uow, product, offer_id = _quick_offer_fixture(stock=5, quantity=2)
    reservation_id = sell_offer(uow, offer_id)
    original_movement = uow.products.get_stock_movements(product.id)[0]
    original_event_count = len(uow.reservations.events)

    delete_offer(uow, offer_id)

    assert product.physical_stock == 5
    movements = uow.products.get_stock_movements(product.id)
    assert len(movements) == 2
    assert movements[0] is original_movement
    assert movements[1].movement_type == "return_in"
    assert movements[1].quantity_delta == 2
    lines = uow.reservations.get_items(reservation_id)
    assert len(lines) == 1
    assert lines[0].delivered_quantity == 0
    assert lines[0].cancelled_quantity == 2
    assert lines[0].status == "cancelled"
    assert uow.reservations.get(reservation_id) is not None
    assert len(uow.reservations.events) == original_event_count + 2

    with pytest.raises(NotFoundError):
        delete_offer(uow, offer_id)
    assert len(uow.products.get_stock_movements(product.id)) == 2
    assert len(uow.reservations.events) == original_event_count + 2

    replacement_id = create_offer(
        uow,
        OfferInput(
            customer_name="Ayşe",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 2),),
        ),
    )
    sell_offer(uow, replacement_id)
    assert product.physical_stock == 3
    assert [
        movement.movement_type
        for movement in uow.products.get_stock_movements(product.id)
    ] == ["delivery_out", "return_in", "delivery_out"]


def test_delete_reserved_offer_cancels_open_reservation() -> None:
    from bayios.application.offers import delete_offer, reserve_offer

    uow, product, offer_id = _quick_offer_fixture(stock=5, quantity=2)
    reservation_id = reserve_offer(uow, offer_id)

    delete_offer(uow, offer_id)

    lines = uow.reservations.get_items(reservation_id)
    assert len(lines) == 1
    assert lines[0].delivered_quantity == 0
    assert lines[0].cancelled_quantity == 2
    assert lines[0].status == "cancelled"
    assert product.physical_stock == 5
    assert uow.reservations.get(reservation_id) is not None


def test_delete_sold_offer_locks_products_in_uuid_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from bayios.application.offers import delete_offer, sell_offer

    uow = FakeUnitOfWork()
    later_id = uuid.UUID(int=2)
    earlier_id = uuid.UUID(int=1)
    uow.products.add(
        Product(
            id=later_id,
            name="A",
            name_normalized="a",
            regular_price=Decimal("100.00"),
            physical_stock=2,
        )
    )
    uow.products.add(
        Product(
            id=earlier_id,
            name="Z",
            name_normalized="z",
            regular_price=Decimal("100.00"),
            physical_stock=2,
        )
    )
    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Ayşe",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(
                OfferItemInput(later_id, 1),
                OfferItemInput(earlier_id, 1),
            ),
        ),
    )
    sell_offer(uow, offer_id)

    lock_order: list[uuid.UUID] = []
    lock_product = uow.reservations.lock_product

    def record_product_lock(product_id: uuid.UUID) -> Product | None:
        lock_order.append(product_id)
        return lock_product(product_id)

    monkeypatch.setattr(uow.reservations, "lock_product", record_product_lock)
    delete_offer(uow, offer_id)

    assert lock_order == [earlier_id, later_id]


def test_sell_offer_requires_reason_when_stock_is_insufficient() -> None:
    from bayios.application.offers import sell_offer

    uow, product, offer_id = _quick_offer_fixture(stock=1, quantity=2)
    with pytest.raises(ValidationError, match="gerekçe"):
        sell_offer(uow, offer_id)

    reservation_id = sell_offer(
        uow, offer_id, low_stock_reason="Müşteriye özel sipariş"
    )
    assert product.physical_stock == -1
    lines = uow.reservations.get_items(reservation_id)
    assert lines[0].delivered_quantity == 2


def test_preview_offer_sale_reports_shortage_and_uses_open_quantities() -> None:
    uow, product, offer_id = _quick_offer_fixture(stock=1, quantity=2)

    preview = preview_offer_sale(uow, offer_id)

    assert preview.blocked_reason is None
    assert len(preview.lines) == 1
    assert preview.lines[0].product_name == product.name
    assert preview.lines[0].quantity == 2
    assert preview.lines[0].physical_stock == 1
    assert preview.shortages == (preview.lines[0],)

    product.physical_stock = 5
    preview = preview_offer_sale(uow, offer_id)

    assert preview.shortages == ()
    assert preview.lines[0].physical_stock == 5


def _campaign_fixture(regular: Decimal, oliz: Decimal, percent: Decimal):
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="Klima",
        name_normalized="klima",
        regular_price=regular,
        website_discounted_price=oliz,
        cost_price=Decimal("30000.00"),
        physical_stock=1,
    )
    uow.products.add(product)
    now = datetime.now(UTC)
    create_campaign(
        uow,
        CampaignInput(
            name="Düğün",
            campaign_type=CampaignType.PRODUCT_DISCOUNT,
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=30),
            base_price_type=BasePriceType.REGULAR,
            discount_type=DiscountType.PERCENT,
            discount_value=percent,
            products=(
                CampaignProductInput(product.id, ProductRelationType.BENEFIT),
            ),
        ),
    )
    return uow, product


def test_auto_campaign_chooses_campaign_when_it_beats_oliz() -> None:
    uow, product = _campaign_fixture(
        Decimal("50000.00"), Decimal("46000.00"), Decimal(10)
    )
    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Otomatik",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1, auto_campaign=True),),
        ),
    )
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    item = detail.items[0]
    assert item.company_discount_source == "campaign"
    assert item.base_price_used == Decimal("45000.00")
    assert item.unit_price_cash == Decimal("40500.00")
    assert item.company_share_amount == Decimal("5000.00")


def test_auto_campaign_chooses_oliz_when_it_beats_campaign() -> None:
    uow, product = _campaign_fixture(
        Decimal("50000.00"), Decimal("40000.00"), Decimal(10)
    )
    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Otomatik",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1, auto_campaign=True),),
        ),
    )
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    item = detail.items[0]
    assert item.company_discount_source == "oliz"
    assert item.base_price_used == Decimal("40000.00")
    assert item.unit_price_cash == Decimal("36000.00")
    assert item.website_price_snapshot == Decimal("40000.00")
    assert item.campaign_snapshot is None


def test_explicit_campaign_excludes_oliz_share() -> None:
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="Klima",
        name_normalized="klima",
        regular_price=Decimal("50000.00"),
        website_discounted_price=Decimal("40000.00"),
        cost_price=Decimal("30000.00"),
        physical_stock=1,
    )
    uow.products.add(product)
    now = datetime.now(UTC)
    campaign_id = create_campaign(
        uow,
        CampaignInput(
            name="Düğün",
            campaign_type=CampaignType.PRODUCT_DISCOUNT,
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=30),
            base_price_type=BasePriceType.REGULAR,
            discount_type=DiscountType.PERCENT,
            discount_value=Decimal(10),
            products=(
                CampaignProductInput(product.id, ProductRelationType.BENEFIT),
            ),
        ),
    )
    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Kampanya Seçili",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(
                OfferItemInput(
                    product.id,
                    1,
                    campaign_id=campaign_id,
                        unit_price_cash=Decimal("40500.00"),
                ),
            ),
        ),
    )

    detail = get_offer_detail(uow, offer_id)

    assert detail is not None
    item = detail.items[0]
    assert item.company_discount_source == "campaign"
    assert item.campaign_name_snapshot == "Düğün"
    assert item.campaign_price == Decimal("45000.00")
    assert item.base_price_used == Decimal("45000.00")
    assert item.unit_price_cash == Decimal("40500.00")
    line = build_offer_profit_summary(detail).lines[0]
    assert line.oliz_share == Decimal("0.00")
    assert line.campaign_share > Decimal("0.00")


def test_preview_offer_line_shows_campaign_when_oliz_wins() -> None:
    uow, product_id = _active_card_uow()
    product = uow.products.get_by_id(product_id)
    assert product is not None
    product.website_discounted_price = Decimal("8000.00")
    now = datetime.now(UTC)
    campaign_id = create_campaign(
        uow,
        CampaignInput(
            name="Düğün",
            campaign_type=CampaignType.PRODUCT_DISCOUNT,
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=30),
            base_price_type=BasePriceType.REGULAR,
            discount_type=DiscountType.PERCENT,
            discount_value=Decimal(10),
            products=(
                CampaignProductInput(product.id, ProductRelationType.BENEFIT),
            ),
        ),
    )

    preview = preview_offer_line(
        uow,
        product_id,
        dealer_discount_percent=Decimal(10),
        dealer_discount_cash_percent=Decimal(10),
    )

    assert preview is not None
    assert preview.previews["auto"].source == "oliz"
    assert preview.previews["auto"].price == Decimal("8000.00")
    assert preview.previews[str(campaign_id)].source == "campaign"
    assert preview.previews[str(campaign_id)].price == Decimal("9000.00")


def test_comparison_includes_campaign_scenario_when_oliz_wins() -> None:
    uow, product_id = _active_card_uow()
    product = uow.products.get_by_id(product_id)
    assert product is not None
    product.website_discounted_price = Decimal("8000.00")
    now = datetime.now(UTC)
    create_campaign(
        uow,
        CampaignInput(
            name="Düğün",
            campaign_type=CampaignType.PRODUCT_DISCOUNT,
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=30),
            base_price_type=BasePriceType.REGULAR,
            discount_type=DiscountType.PERCENT,
            discount_value=Decimal(10),
            products=(
                CampaignProductInput(product.id, ProductRelationType.BENEFIT),
            ),
        ),
    )

    comparison = preview_offer_comparison(
        uow,
        OfferInput(
            customer_name="Senaryo",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            dealer_discount_cash_percent=Decimal(10),
            items=(OfferItemInput(product_id, 1, auto_campaign=True),),
        ),
    )

    scenario = next(
        item for item in comparison.scenarios if item.key == "campaign"
    )
    assert comparison.cash_total == Decimal("7200.00")
    assert scenario.sale_cash == Decimal("9000.00")
    assert scenario.campaign_names == ("Düğün",)


def test_explicit_campaign_uses_link_discount_in_offer() -> None:
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="Klima",
        name_normalized="klima",
        regular_price=Decimal("50000.00"),
        website_discounted_price=Decimal("40000.00"),
        cost_price=Decimal("30000.00"),
        physical_stock=1,
    )
    uow.products.add(product)
    now = datetime.now(UTC)
    campaign_id = create_campaign(
        uow,
        CampaignInput(
            name="Düğün",
            campaign_type=CampaignType.PRODUCT_DISCOUNT,
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=30),
            base_price_type=BasePriceType.REGULAR,
            discount_type=DiscountType.PERCENT,
            discount_value=Decimal(10),
            products=(
                CampaignProductInput(
                    product.id,
                    ProductRelationType.RELATED,
                    discount_type=DiscountType.PERCENT,
                    discount_value=Decimal(25),
                ),
            ),
        ),
    )
    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Satır İndirimi",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1, campaign_id=campaign_id),),
        ),
    )

    detail = get_offer_detail(uow, offer_id)

    assert detail is not None
    item = detail.items[0]
    assert item.company_discount_source == "campaign"
    assert item.base_price_used == Decimal("37500.00")
    assert item.campaign_price == Decimal("37500.00")
    assert item.unit_price_cash == Decimal("33750.00")


def test_preview_offer_line_exposes_auto_campaign_preview() -> None:
    uow, product = _campaign_fixture(
        Decimal("50000.00"), Decimal("46000.00"), Decimal(10)
    )
    preview = preview_offer_line(
        uow,
        product.id,
        dealer_discount_percent=Decimal(10),
        dealer_discount_cash_percent=Decimal(10),
    )

    assert preview is not None
    assert preview.previews["auto"].campaign_name == "Düğün"
    assert preview.previews["auto"].price == Decimal("45000.00")
    assert preview.previews["auto"].discount_amount == Decimal("5000.00")


def test_preview_offer_basket_exposes_campaign_base_price() -> None:
    uow, product = _campaign_fixture(
        Decimal("50000.00"), Decimal("46000.00"), Decimal(10)
    )
    preview = preview_offer_basket(
        uow,
        OfferInput(
            customer_name="Önizleme",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 2, auto_campaign=True),),
        ),
    )

    line = preview.lines[0]
    assert line.base_price == Decimal("45000.00")
    assert line.discount_amount == Decimal("5000.00")
    assert preview.total_regular == Decimal("100000.00")
    assert preview.total_base == Decimal("90000.00")


def test_manual_totals_override_selected_total_and_profit() -> None:
    uow, product_id = _active_card_uow()
    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Manuel Toplam",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product_id, 2),),
            cash_total_override=Decimal("15000.00"),
            card_total_override=Decimal("16000.00"),
        ),
    )
    offer = uow.offers.get(offer_id)
    assert offer is not None
    assert offer.cash_total == Decimal("15000.00")
    assert offer.card_total == Decimal("16000.00")
    assert offer.selected_total == Decimal("15000.00")
    assert offer.cash_total_override == Decimal("15000.00")
    assert offer.card_total_override == Decimal("16000.00")

    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    summary = build_offer_profit_summary(detail)
    assert summary.manual_adjustment == Decimal("0.00")
    assert summary.total_revenue == Decimal("15000.00")
    assert summary.total_profit == Decimal("-1000.00")
    item = uow.offers.get_items(offer_id)[0]
    assert item.unit_price_cash == Decimal("7500.00")
    assert item.unit_price_card == Decimal("8000.00")
    assert item.line_total_cash == Decimal("15000.00")
    assert item.line_total_card == Decimal("16000.00")

    update_offer(
        uow,
        offer_id,
        OfferInput(
            customer_name="Manuel Toplam",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product_id, 2),),
        ),
    )
    refreshed = uow.offers.get(offer_id)
    assert refreshed is not None
    assert refreshed.cash_total_override is None
    assert refreshed.card_total_override is None
    assert refreshed.cash_total == Decimal("18000.00")
    assert refreshed.selected_total == Decimal("18000.00")


def test_manual_totals_reject_negative_values() -> None:
    uow, product_id = _active_card_uow()
    with pytest.raises(ValidationError):
        create_offer(
            uow,
            OfferInput(
                customer_name="Negatif",
                customer_phone=None,
                payment_type=PaymentType.CASH,
                dealer_discount_percent=Decimal(10),
                items=(OfferItemInput(product_id, 1),),
                cash_total_override=Decimal(-1),
            ),
        )


def test_comparison_uses_manual_card_total_for_monthly_payment() -> None:
    uow, product_id = _active_card_uow()
    comparison = preview_offer_comparison(
        uow,
        OfferInput(
            customer_name="Kart",
            customer_phone=None,
            payment_type=PaymentType.CARD,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product_id, 1),),
            channel=PaymentChannel.POS,
            installment_count=2,
            card_type=CardType.CONSUMER,
            card_total_override=Decimal("12000.00"),
        ),
    )

    assert comparison.card_total == Decimal("12000.00")
    option = next(
        row for row in comparison.options if row.installment_count == 2
    )
    assert option.card_total == Decimal("12000.00")
    assert option.monthly_payment == Decimal("6000.00")


def test_manual_totals_are_split_across_multiple_lines() -> None:
    uow = FakeUnitOfWork()
    first = Product(
        id=uuid.uuid4(),
        name="07325 A",
        name_normalized="07325 a",
        regular_price=Decimal("38099.00"),
        cost_price=Decimal("30000.00"),
        physical_stock=1,
    )
    second = Product(
        id=uuid.uuid4(),
        name="09325 A",
        name_normalized="09325 a",
        regular_price=Decimal("42199.00"),
        cost_price=Decimal("34000.00"),
        physical_stock=1,
    )
    uow.products.add(first)
    uow.products.add(second)
    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Paket",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(
                OfferItemInput(first.id, 1),
                OfferItemInput(second.id, 1),
            ),
            cash_total_override=Decimal("59000.00"),
            card_total_override=Decimal("61000.00"),
        ),
    )
    items = uow.offers.get_items(offer_id)
    assert [item.unit_price_cash for item in items] == [
        Decimal("27993.74"),
        Decimal("31006.26"),
    ]
    assert [item.unit_price_card for item in items] == [
        Decimal("28942.68"),
        Decimal("32057.32"),
    ]
    assert sum((item.line_total_cash for item in items), Decimal(0)) == Decimal(
        "59000.00"
    )
    assert sum((item.line_total_card for item in items), Decimal(0)) == Decimal(
        "61000.00"
    )
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    assert build_offer_profit_summary(detail).manual_adjustment == Decimal("0.00")


def test_profit_summary_exposes_offer_totals() -> None:
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="Buzdolabı",
        name_normalized="buzdolabi",
        regular_price=Decimal("10000.00"),
        cost_price=Decimal("8000.00"),
        physical_stock=1,
    )
    uow.products.add(product)

    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Toplam Müşterisi",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 2),),
        ),
    )
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None

    summary = build_offer_profit_summary(detail)

    assert summary.total_sale_price == Decimal("18000.00")
    assert summary.total_net_after_commission == Decimal("18000.00")
    assert summary.total_campaign_share == Decimal("0.00")
    assert summary.total_oliz_share == Decimal("0.00")
    assert summary.total_commission_amount == Decimal("0.00")
    assert summary.commission_percent == Decimal(0)


def test_update_offer_rejects_empty_items_without_erasing_lines() -> None:
    uow, product_id = _active_card_uow()
    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Boş Teklif",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product_id, 1),),
        ),
    )
    before = list(uow.offers.get_items(offer_id))
    assert len(before) == 1

    with pytest.raises(ValidationError, match="En az bir ürün satırı gereklidir"):
        update_offer(
            uow,
            offer_id,
            OfferInput(
                customer_name="Boş Teklif",
                customer_phone=None,
                payment_type=PaymentType.CASH,
                dealer_discount_percent=Decimal(10),
                items=(),
            ),
        )

    after = list(uow.offers.get_items(offer_id))
    assert len(after) == 1
    assert after[0].product_id == before[0].product_id


def _mixed_group_uow() -> tuple[FakeUnitOfWork, uuid.UUID, uuid.UUID]:
    from bayios.adapters.db.models.commissions import (
        CommissionPeriod,
        CommissionRate,
    )
    from bayios.adapters.db.models.products import ProductCategory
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
    for group in ("other", "klima"):
        for installment in range(1, 4):
            uow.commissions.add_rate(
                CommissionRate(
                    id=uuid.uuid4(),
                    period_id=period.id,
                    channel="pos",
                    bank_id=None,
                    product_group=group,
                    amount_tier=None,
                    installment_count=installment,
                    commission_percent=Decimal(5),
                    scope_key=f"pos|-|{group}|-|{installment}",
                )
            )
    klima_category = ProductCategory(
        id=uuid.uuid4(),
        name="Klima",
        name_normalized="klima",
        commission_group="klima",
    )
    uow.products.add_category(klima_category)
    klima = Product(
        id=uuid.uuid4(),
        name="Klima 12000",
        name_normalized="klima 12000",
        regular_price=Decimal("40000.00"),
        cost_price=Decimal("30000.00"),
        physical_stock=1,
        category_id=klima_category.id,
    )
    tv = Product(
        id=uuid.uuid4(),
        name="Televizyon",
        name_normalized="televizyon",
        regular_price=Decimal("20000.00"),
        cost_price=Decimal("15000.00"),
        physical_stock=1,
    )
    uow.products.add(klima)
    uow.products.add(tv)
    return uow, klima.id, tv.id


def test_card_offer_rejects_mixed_commission_groups() -> None:
    uow, klima_id, tv_id = _mixed_group_uow()

    with pytest.raises(ValidationError, match="farklı komisyon"):
        create_offer(
            uow,
            OfferInput(
                customer_name="Karışık",
                customer_phone=None,
                payment_type=PaymentType.CARD,
                dealer_discount_percent=Decimal(10),
                items=(
                    OfferItemInput(klima_id, 1),
                    OfferItemInput(tv_id, 1),
                ),
                channel=PaymentChannel.POS,
                installment_count=1,
                card_type=CardType.CONSUMER,
            ),
        )


def test_cash_offer_allows_mixed_commission_groups() -> None:
    uow, klima_id, tv_id = _mixed_group_uow()

    offer_id = create_offer(
        uow,
        OfferInput(
            customer_name="Karışık Nakit",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(
                OfferItemInput(klima_id, 1),
                OfferItemInput(tv_id, 1),
            ),
        ),
    )

    assert uow.offers.get(offer_id) is not None


def test_comparison_rejects_mixed_commission_groups() -> None:
    uow, klima_id, tv_id = _mixed_group_uow()

    with pytest.raises(ValidationError, match="farklı komisyon"):
        preview_offer_comparison(
            uow,
            OfferInput(
                customer_name="Karışık",
                customer_phone=None,
                payment_type=PaymentType.CARD,
                dealer_discount_percent=Decimal(10),
                items=(
                    OfferItemInput(klima_id, 1),
                    OfferItemInput(tv_id, 1),
                ),
                channel=PaymentChannel.POS,
                installment_count=1,
                card_type=CardType.CONSUMER,
            ),
        )
