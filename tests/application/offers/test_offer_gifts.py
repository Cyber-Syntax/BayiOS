from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from bayios.adapters.db.models.products import Product
from bayios.application.campaigns import (
    CampaignInput,
    CampaignProductInput,
    create_campaign,
)
from bayios.application.offers import (
    OfferInput,
    OfferItemInput,
    build_offer_profit_summary,
    create_offer,
    get_offer_detail,
    preview_offer_basket,
)
from bayios.domain.campaigns import (
    CampaignType,
    DiscountType,
    ProductRelationType,
)
from bayios.domain.offers import PaymentType
from tests.fakes import FakeUnitOfWork

NOW = datetime.now(UTC)


def _uow() -> tuple[FakeUnitOfWork, uuid.UUID, uuid.UUID]:
    uow = FakeUnitOfWork()
    buyer = Product(
        id=uuid.uuid4(),
        name="Buzdolabı",
        name_normalized="buzdolabi",
        regular_price=Decimal("150000.00"),
        physical_stock=1,
    )
    gift = Product(
        id=uuid.uuid4(),
        name="CM 3626 IC",
        name_normalized="cm 3626 ic",
        regular_price=Decimal("4699.00"),
        website_discounted_price=Decimal("3899.00"),
        cost_price=Decimal("3000.00"),
        physical_stock=1,
    )
    uow.products.add(buyer)
    uow.products.add(gift)
    return uow, buyer.id, gift.id


def _gift_campaign(
    uow: FakeUnitOfWork,
    gift_id: uuid.UUID,
    *,
    min_total: Decimal = Decimal(100000),
    optional: bool = False,
    gift_price: Decimal | None = None,
) -> None:
    create_campaign(
        uow,
        CampaignInput(
            name="Çay Makinesi Hediye",
            campaign_type=CampaignType.GENERAL,
            starts_at=NOW - timedelta(days=1),
            ends_at=NOW + timedelta(days=30),
            discount_type=DiscountType.INFO_ONLY,
            gift_description="CM 3626 IC" if optional else None,
            gift_optional=optional,
            min_basket_total=min_total,
            products=(
                CampaignProductInput(
                    gift_id,
                    ProductRelationType.GIFT,
                    gift_price=gift_price,
                ),
            ),
        ),
    )


def _offer_input(
    buyer_id: uuid.UUID,
    *,
    gift_present: bool | None = None,
    dealer_discount_percent: Decimal = Decimal(0),
    dealer_discount_cash_percent: Decimal | None = None,
    cash_total_override: Decimal | None = None,
) -> OfferInput:
    cash_discount = (
        dealer_discount_percent
        if dealer_discount_cash_percent is None
        else dealer_discount_cash_percent
    )
    return OfferInput(
        customer_name="Hediye Testi",
        customer_phone=None,
        payment_type=PaymentType.CASH,
        dealer_discount_percent=dealer_discount_percent,
        dealer_discount_cash_percent=cash_discount,
        cash_total_override=cash_total_override,
        items=(
            OfferItemInput(
                buyer_id, 1, auto_campaign=True, gift_present=gift_present
            ),
        ),
    )


def _gift_items(detail: object) -> list[object]:
    return [
        item
        for item in detail.items
        if (item.campaign_snapshot or {}).get("is_gift")
    ]


def test_gift_line_is_added_when_basket_minimum_is_met() -> None:
    uow, buyer_id, gift_id = _uow()
    _gift_campaign(uow, gift_id)
    offer_id = create_offer(uow, _offer_input(buyer_id))
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    gift_items = [
        item
        for item in detail.items
        if (item.campaign_snapshot or {}).get("is_gift")
    ]
    assert len(gift_items) == 1
    item = gift_items[0]
    assert item.product_id == gift_id
    assert item.quantity == 1
    assert item.unit_price_cash == Decimal("0.00")
    assert item.unit_price_card == Decimal("0.00")
    assert item.line_total_cash == Decimal("0.00")
    assert item.base_price_used == Decimal("4699.00")
    assert item.website_price_snapshot == Decimal("3899.00")
    assert item.company_discount_source == "campaign"
    assert item.company_discount_amount == Decimal("4699.00")
    assert item.company_share_amount == Decimal("4699.00")
    assert item.campaign_snapshot["campaign_base_price"] == "4699.00"
    assert item.campaign_snapshot["campaign_price"] == "0.00"
    assert item.campaign_snapshot["campaign_discount_amount"] == "4699.00"
    assert item.warning_text == "Hediye ürün"
    assert detail.offer.company_discount_total == Decimal("4699.00")
    assert detail.offer.cash_total == Decimal("150000.00")


def test_explicit_gift_price_overrides_oliz_discount() -> None:
    uow, buyer_id, gift_id = _uow()
    _gift_campaign(uow, gift_id, gift_price=Decimal("1000.00"))
    offer_id = create_offer(uow, _offer_input(buyer_id))
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    gift = next(
        item
        for item in detail.items
        if (item.campaign_snapshot or {}).get("is_gift")
    )
    assert gift.unit_price_cash == Decimal("1000.00")
    assert gift.line_total_cash == Decimal("1000.00")
    assert gift.base_price_used == Decimal("4699.00")
    assert gift.company_discount_amount == Decimal("3699.00")
    assert gift.company_share_amount == Decimal("3699.00")
    assert gift.campaign_snapshot["campaign_base_price"] == "4699.00"
    assert gift.campaign_snapshot["campaign_price"] == "1000.00"
    assert gift.campaign_snapshot["campaign_discount_amount"] == "3699.00"


def test_gift_is_not_added_below_basket_minimum() -> None:
    uow, buyer_id, gift_id = _uow()
    _gift_campaign(uow, gift_id)
    uow.products.products[buyer_id].regular_price = Decimal("90000.00")
    offer_id = create_offer(uow, _offer_input(buyer_id))
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    assert all(
        not (item.campaign_snapshot or {}).get("is_gift")
        for item in detail.items
    )


def test_gift_uses_discounted_payable_total() -> None:
    uow, buyer_id, gift_id = _uow()
    _gift_campaign(uow, gift_id, min_total=Decimal("125000.00"))
    offer_id = create_offer(
        uow,
        _offer_input(
            buyer_id,
            dealer_discount_percent=Decimal(20),
        ),
    )
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    assert detail.offer.selected_total == Decimal("120000.00")
    assert _gift_items(detail) == []


def test_gift_uses_oliz_payable_total() -> None:
    uow, buyer_id, gift_id = _uow()
    _gift_campaign(uow, gift_id, min_total=Decimal("125000.00"))
    uow.products.products[buyer_id].website_discounted_price = Decimal(
        "120000.00"
    )
    offer_id = create_offer(uow, _offer_input(buyer_id))
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    assert detail.offer.selected_total == Decimal("120000.00")
    assert _gift_items(detail) == []


def test_gift_manual_total_controls_threshold() -> None:
    uow, buyer_id, gift_id = _uow()
    _gift_campaign(uow, gift_id, min_total=Decimal("125000.00"))

    low_id = create_offer(
        uow,
        _offer_input(
            buyer_id, cash_total_override=Decimal("124000.00")
        ),
    )
    low = get_offer_detail(uow, low_id)
    assert low is not None
    assert low.offer.selected_total == Decimal("124000.00")
    assert _gift_items(low) == []

    high_id = create_offer(
        uow,
        _offer_input(
            buyer_id, cash_total_override=Decimal("125000.00")
        ),
    )
    high = get_offer_detail(uow, high_id)
    assert high is not None
    assert len(_gift_items(high)) == 1


def test_gift_preview_uses_discounted_payable_total() -> None:
    uow, buyer_id, gift_id = _uow()
    _gift_campaign(uow, gift_id, min_total=Decimal("125000.00"))

    low = preview_offer_basket(
        uow,
        _offer_input(buyer_id, dealer_discount_percent=Decimal(20)),
    )
    assert all(not line.is_gift for line in low.lines)

    high = preview_offer_basket(uow, _offer_input(buyer_id))
    assert any(line.is_gift for line in high.lines)


def test_gift_threshold_is_inclusive() -> None:
    uow, buyer_id, gift_id = _uow()
    _gift_campaign(uow, gift_id, min_total=Decimal("125000.00"))
    uow.products.products[buyer_id].regular_price = Decimal("125000.00")
    offer_id = create_offer(uow, _offer_input(buyer_id))
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    assert len(_gift_items(detail)) == 1


def test_optional_gift_can_be_declined() -> None:
    uow, buyer_id, gift_id = _uow()
    _gift_campaign(uow, gift_id, optional=True)
    offer_id = create_offer(uow, _offer_input(buyer_id, gift_present=False))
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    assert all(
        not (item.campaign_snapshot or {}).get("is_gift")
        for item in detail.items
    )


def test_manual_total_with_free_gift_allocates_only_to_paid_line() -> None:
    uow, buyer_id, gift_id = _uow()
    _gift_campaign(uow, gift_id)
    offer_id = create_offer(
        uow,
        _offer_input(
            buyer_id, cash_total_override=Decimal("140000.00")
        ),
    )
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    buyer = next(
        item for item in detail.items if item.product_id == buyer_id
    )
    gift = _gift_items(detail)[0]
    assert buyer.unit_price_cash == Decimal("140000.00")
    assert buyer.line_total_cash == Decimal("140000.00")
    assert gift.unit_price_cash == Decimal("0.00")
    assert gift.line_total_cash == Decimal("0.00")
    assert detail.offer.cash_total == Decimal("140000.00")
    summary = build_offer_profit_summary(detail)
    assert summary.manual_adjustment == Decimal("0.00")


def test_manual_total_with_paid_gift_keeps_gift_price() -> None:
    uow, buyer_id, gift_id = _uow()
    _gift_campaign(uow, gift_id, gift_price=Decimal("1000.00"))
    offer_id = create_offer(
        uow,
        _offer_input(
            buyer_id, cash_total_override=Decimal("140000.00")
        ),
    )
    detail = get_offer_detail(uow, offer_id)
    assert detail is not None
    buyer = next(
        item for item in detail.items if item.product_id == buyer_id
    )
    gift = _gift_items(detail)[0]
    assert gift.unit_price_cash == Decimal("1000.00")
    assert gift.line_total_cash == Decimal("1000.00")
    assert buyer.unit_price_cash == Decimal("139000.00")
    assert buyer.line_total_cash == Decimal("139000.00")
    assert detail.offer.cash_total == Decimal("140000.00")
    summary = build_offer_profit_summary(detail)
    assert summary.manual_adjustment == Decimal("0.00")
