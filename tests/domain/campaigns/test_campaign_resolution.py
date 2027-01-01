from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import bayios.domain.campaigns as campaign_domain
from bayios.domain.campaigns import (
    BasePriceType,
    CampaignContract,
    CampaignPaymentCondition,
    CampaignProductLink,
    CampaignType,
    DiscountType,
    PaymentContext,
    ProductRelationType,
)
from bayios.domain.campaigns.resolution import (
    BasketCampaign,
    BasketLine,
    eligible_gift_campaigns,
    resolve_basket,
)

NOW = datetime(2026, 11, 20, tzinfo=UTC)


def _dugun() -> CampaignContract:
    return CampaignContract(
        name="Düğün",
        campaign_type=CampaignType.PRODUCT_DISCOUNT,
        starts_at=NOW,
        ends_at=NOW,
        base_price_type=BasePriceType.REGULAR,
        discount_type=DiscountType.PERCENT,
        discount_value=Decimal(10),
        products=(
            CampaignProductLink("p1", "383510 EI", ProductRelationType.RELATED),
            CampaignProductLink("p2", "12142 A", ProductRelationType.RELATED),
            CampaignProductLink("p3", "A 811 i sd", ProductRelationType.RELATED),
        ),
    )


def _bundle(*, qualifying: tuple[str, ...] = ("p1", "p2", "p3")) -> CampaignContract:
    return CampaignContract(
        name="Kurutma / Klima",
        campaign_type=CampaignType.BUNDLE,
        starts_at=NOW,
        ends_at=NOW,
        base_price_type=BasePriceType.REGULAR,
        discount_type=DiscountType.FIXED_AMOUNT,
        discount_value=Decimal(17850),
        combines_with_others=False,
        products=tuple(
            CampaignProductLink(product_id, product_id, ProductRelationType.QUALIFYING)
            for product_id in qualifying
        )
        + (
            CampaignProductLink(
                None,
                "Kurutma Makinesi",
                ProductRelationType.BENEFIT,
                category_id="cat-kurutma",
                discount_type=DiscountType.FIXED_AMOUNT,
                discount_value=Decimal(17850),
                base_price_type=BasePriceType.REGULAR,
                applies_per_unit=False,
            ),
            CampaignProductLink(
                None,
                "Klima",
                ProductRelationType.BENEFIT,
                category_id="cat-klima",
                discount_type=DiscountType.FIXED_AMOUNT,
                discount_value=Decimal(19200),
                base_price_type=BasePriceType.REGULAR,
                applies_per_unit=False,
            ),
        ),
    )


def _qualifying_campaign() -> CampaignContract:
    return CampaignContract(
        name="Bulaşık ile buzdolabı",
        campaign_type=CampaignType.PRODUCT_DISCOUNT,
        starts_at=NOW,
        ends_at=NOW,
        base_price_type=BasePriceType.REGULAR,
        discount_type=DiscountType.FIXED_AMOUNT,
        discount_value=Decimal(10000),
        products=(
            CampaignProductLink(
                "p1",
                "Buzdolabı",
                ProductRelationType.BENEFIT,
                discount_type=DiscountType.FIXED_AMOUNT,
                discount_value=Decimal(10000),
                base_price_type=BasePriceType.REGULAR,
            ),
            CampaignProductLink(
                "p3", "Bulaşık", ProductRelationType.QUALIFYING
            ),
        ),
    )


def _campaigns(*contracts: CampaignContract) -> list[BasketCampaign]:
    return [
        BasketCampaign(
            campaign_id=f"c{index}",
            version_id=f"v{index}",
            name=contract.name,
            version_no=1,
            contract=contract,
        )
        for index, contract in enumerate(contracts)
    ]


def _base_lines() -> list[BasketLine]:
    return [
        BasketLine("l1", "p1", "cat-fridge", 1, Decimal(89799), Decimal(86299)),
        BasketLine("l2", "p2", "cat-wash", 1, Decimal(47599), None),
        BasketLine("l3", "p3", "cat-dish", 1, Decimal(46499), Decimal(41499)),
    ]


def _qualifying_lines(*, dishwasher_website: Decimal) -> list[BasketLine]:
    return [
        BasketLine(
            "l1", "p1", "cat-fridge", 1, Decimal(89799), Decimal(86299)
        ),
        BasketLine(
            "l3", "p3", "cat-dish", 1, Decimal(46499), dishwasher_website
        ),
    ]


def _total(lines) -> Decimal:
    return sum(
        (benefit.unit_discount for benefit in lines.values()),
        Decimal(0),
    )


def test_wedding_and_oliz_choose_best_per_line() -> None:
    resolution = resolve_basket(_base_lines(), _campaigns(_dugun()))
    assert resolution.lines["l1"].campaign_name == "Düğün"
    assert resolution.lines["l1"].unit_discount == Decimal("8979.90")
    assert resolution.lines["l2"].unit_discount == Decimal("4759.90")
    assert resolution.lines["l3"].source == "oliz"
    assert resolution.lines["l3"].unit_discount == Decimal("5000.00")
    assert _total(resolution.lines) == Decimal("18739.80")


def test_qualifying_campaign_suppresses_trigger_oliz_when_campaign_wins() -> None:
    resolution = resolve_basket(
        _qualifying_lines(dishwasher_website=Decimal(41499)),
        _campaigns(_qualifying_campaign()),
    )

    assert resolution.lines["l1"].source == "campaign"
    assert resolution.lines["l1"].unit_discount == Decimal("10000.00")
    assert resolution.lines["l3"].source == "campaign"
    assert resolution.lines["l3"].unit_discount == Decimal("0.00")
    assert _total(resolution.lines) == Decimal("10000.00")


def test_qualifying_campaign_uses_oliz_when_group_oliz_is_better() -> None:
    resolution = resolve_basket(
        _qualifying_lines(dishwasher_website=Decimal(26499)),
        _campaigns(_qualifying_campaign()),
    )

    assert resolution.lines["l1"].source == "oliz"
    assert resolution.lines["l1"].unit_discount == Decimal("3500.00")
    assert resolution.lines["l3"].source == "oliz"
    assert resolution.lines["l3"].unit_discount == Decimal("20000.00")
    assert _total(resolution.lines) == Decimal("23500.00")


def test_mixed_flat_campaign_keeps_qualifying_group_without_flat_allocation() -> None:
    campaign = CampaignContract(
        name="Synthetic mixed qualifying campaign",
        campaign_type=CampaignType.PRODUCT_DISCOUNT,
        starts_at=NOW,
        ends_at=NOW,
        base_price_type=BasePriceType.REGULAR,
        discount_type=DiscountType.PERCENT,
        discount_value=Decimal(10),
        products=(
            CampaignProductLink(
                "qualifying",
                "Synthetic qualifying product",
                ProductRelationType.QUALIFYING,
            ),
            CampaignProductLink(
                "per-unit",
                "Synthetic per-unit product",
                ProductRelationType.BENEFIT,
                discount_type=DiscountType.PERCENT,
                discount_value=Decimal(50),
            ),
            CampaignProductLink(
                None,
                "Absent flat target",
                ProductRelationType.BENEFIT,
                category_id="absent-category",
                discount_type=DiscountType.FIXED_AMOUNT,
                discount_value=Decimal(50),
                applies_per_unit=False,
            ),
        ),
    )
    lines = [
        BasketLine(
            "qualifying-line",
            "qualifying",
            None,
            1,
            Decimal(1000),
            Decimal(900),
        ),
        BasketLine("per-unit-line", "per-unit", None, 1, Decimal(1000), None),
    ]

    resolution = resolve_basket(lines, _campaigns(campaign))

    assert resolution.lines["per-unit-line"].unit_discount == Decimal("500.00")
    assert resolution.lines["qualifying-line"].source == "campaign"
    assert resolution.lines["qualifying-line"].unit_discount == Decimal("0.00")


def test_explicit_qualifying_campaign_forces_campaign_group() -> None:
    resolution = resolve_basket(
        _qualifying_lines(dishwasher_website=Decimal(26499)),
        _campaigns(_qualifying_campaign()),
        preferences={"l1": "c0"},
    )

    assert resolution.lines["l1"].source == "campaign"
    assert resolution.lines["l3"].source == "campaign"
    assert resolution.lines["l3"].unit_discount == Decimal("0.00")


def test_explicit_campaign_excludes_oliz_for_selected_line() -> None:
    resolution = resolve_basket(
        _base_lines(),
        _campaigns(_dugun()),
        preferences={"l3": "c0"},
    )

    assert resolution.lines["l3"].source == "campaign"
    assert resolution.lines["l3"].campaign_name == "Düğün"
    assert resolution.lines["l3"].unit_discount == Decimal("4649.90")
    # The unselected wash line can still use its campaign, while other
    # auto-selected lines continue to compare campaign and Oliz normally.
    assert resolution.lines["l1"].source == "campaign"
    assert resolution.lines["l2"].source == "campaign"


def test_bundle_is_one_time_and_allocated_pro_rata() -> None:
    lines = _base_lines() + [
        BasketLine("l4", "p4", "cat-kurutma", 1, Decimal(35699), None)
    ]
    resolution = resolve_basket(lines, _campaigns(_dugun(), _bundle()))
    assert resolution.lines["l1"].campaign_name == "Düğün"
    assert resolution.lines["l1"].unit_discount == Decimal("8979.90")
    assert resolution.lines["l2"].campaign_name == "Kurutma / Klima"
    assert resolution.lines["l2"].unit_discount == Decimal("10200.03")
    assert resolution.lines["l4"].unit_discount == Decimal("7649.97")
    assert resolution.lines["l3"].source == "oliz"
    assert _total(resolution.lines) == Decimal("31829.90")


def test_bundle_requires_a_benefit_line() -> None:
    resolution = resolve_basket(_base_lines(), _campaigns(_dugun(), _bundle()))
    assert resolution.applied_campaign_ids == ()
    assert resolution.lines["l2"].campaign_name == "Düğün"
    assert _total(resolution.lines) == Decimal("18739.80")


def test_bundle_requires_a_qualifying_line() -> None:
    lines = [BasketLine("l4", "p4", "cat-kurutma", 1, Decimal(35699), None)]
    resolution = resolve_basket(lines, _campaigns(_bundle()))
    assert resolution.applied_campaign_ids == ()
    assert resolution.lines["l4"].unit_discount == Decimal(0)


def test_second_dryer_does_not_double_the_bundle() -> None:
    lines = _base_lines() + [
        BasketLine("l4", "p4", "cat-kurutma", 1, Decimal(35699), None),
        BasketLine("l5", "p5", "cat-kurutma", 1, Decimal(35699), None),
    ]
    resolution = resolve_basket(lines, _campaigns(_bundle()))
    bundle_lines = [
        benefit
        for benefit in resolution.lines.values()
        if benefit.campaign_name == "Kurutma / Klima"
    ]
    assert len(bundle_lines) == 3
    assert sum(
        (benefit.unit_discount for benefit in bundle_lines), Decimal(0)
    ) == Decimal("17850.00")


def test_climate_and_dryer_do_not_add_two_basket_discounts() -> None:
    lines = _base_lines() + [
        BasketLine("l4", "p4", "cat-kurutma", 1, Decimal(35699), None),
        BasketLine("l5", "p5", "cat-klima", 1, Decimal(50000), None),
    ]
    resolution = resolve_basket(lines, _campaigns(_bundle()))
    flat_total = sum(
        (
            benefit.unit_discount
            for benefit in resolution.lines.values()
            if benefit.is_flat_allocation
        ),
        Decimal(0),
    )
    assert flat_total == Decimal("19200.00")
    assert _total(resolution.lines) == Decimal("27700.00")


def _legacy_one_time_campaign() -> CampaignContract:
    return CampaignContract(
        name="Sepet İndirimi",
        campaign_type=CampaignType.PRODUCT_DISCOUNT,
        starts_at=NOW,
        ends_at=NOW,
        base_price_type=BasePriceType.REGULAR,
        discount_type=DiscountType.FIXED_AMOUNT,
        discount_value=Decimal(100),
        products=(
            CampaignProductLink(
                None,
                "Kurutma Makinesi",
                ProductRelationType.BENEFIT,
                category_id="cat-kurutma",
                applies_per_unit=False,
            ),
        ),
    )


def test_legacy_one_time_link_is_exposed_as_one_time() -> None:
    contract = _legacy_one_time_campaign()
    assert contract.explicit_benefit_links == ()
    assert len(contract.legacy_benefit_links) == 1
    assert len(contract.one_time_links) == 1
    assert [link.applies_per_unit for link in contract.one_time_links] == [False]


def test_mixed_benefit_links_apply_explicit_and_campaign_discounts() -> None:
    contract = CampaignContract(
        name="Sentetik karma kampanya",
        campaign_type=CampaignType.PRODUCT_DISCOUNT,
        starts_at=NOW,
        ends_at=NOW,
        base_price_type=BasePriceType.REGULAR,
        discount_type=DiscountType.PERCENT,
        discount_value=Decimal(10),
        products=(
            CampaignProductLink(
                "p1",
                "Sentetik ürün 1",
                ProductRelationType.BENEFIT,
                discount_type=DiscountType.PERCENT,
                discount_value=Decimal(20),
            ),
            CampaignProductLink(
                "p2", "Sentetik ürün 2", ProductRelationType.BENEFIT
            ),
        ),
    )

    assert len(contract.explicit_benefit_links) == 1
    assert len(contract.legacy_benefit_links) == 1
    assert len(contract.benefit_links) == 2

    result = resolve_basket(
        [
            BasketLine("l1", "p1", None, 1, Decimal(100), None),
            BasketLine("l2", "p2", None, 1, Decimal(200), None),
        ],
        _campaigns(contract),
    )

    assert result.lines["l1"].unit_discount == Decimal("20.00")
    assert result.lines["l2"].unit_discount == Decimal("20.00")


def test_campaign_package_keeps_dealer_pricing_exports() -> None:
    expected = {
        "DEFAULT_DEALER_DISCOUNT_PERCENT",
        "HUNDRED",
        "ZERO",
        "quantize_money",
        "validate_dealer_percent",
    }

    assert expected.issubset(set(campaign_domain.__all__))
    assert isinstance(campaign_domain.DEFAULT_DEALER_DISCOUNT_PERCENT, Decimal)
    assert campaign_domain.HUNDRED == Decimal(100)
    assert campaign_domain.ZERO == Decimal(0)
    assert campaign_domain.quantize_money(Decimal("1.005")) == Decimal("1.01")
    assert campaign_domain.validate_dealer_percent(campaign_domain.ZERO) == (
        campaign_domain.ZERO
    )


def test_legacy_one_time_link_is_allocated_once_not_per_unit() -> None:
    lines = [
        BasketLine("l4", "p4", "cat-kurutma", 2, Decimal(35699), None),
    ]
    resolution = resolve_basket(lines, _campaigns(_legacy_one_time_campaign()))
    benefit = resolution.lines["l4"]
    assert benefit.campaign_name == "Sepet İndirimi"
    assert benefit.is_flat_allocation is True
    # Fixed 100 is allocated once across quantity 2 => 50 per unit, not 100.
    assert benefit.unit_discount == Decimal("50.00")
    assert benefit.unit_discount * 2 == Decimal("100.00")


def _gift_campaign() -> CampaignContract:
    return CampaignContract(
        name="World Çay Makinesi",
        campaign_type=CampaignType.GIFT,
        starts_at=NOW,
        ends_at=NOW,
        discount_type=DiscountType.GIFT,
        gift_description="Çay makinesi",
        min_basket_total=Decimal("125000.00"),
        products=(
            CampaignProductLink(
                "gift-1", "Çay Makinesi", ProductRelationType.GIFT
            ),
        ),
    )


def test_gift_eligibility_uses_payable_total() -> None:
    lines = [
        BasketLine("l1", "p1", None, 1, Decimal("150000.00"), None),
    ]
    campaigns = _campaigns(_gift_campaign())

    assert (
        eligible_gift_campaigns(
            lines, campaigns, payable_total=Decimal("124999.99")
        )
        == ()
    )
    gifts = eligible_gift_campaigns(
        lines, campaigns, payable_total=Decimal("125000.00")
    )
    assert [gift.product_id for gift in gifts] == ["gift-1"]

    # Without a payable total the resolver keeps the legacy regular-total
    # behaviour for single-line previews.
    assert eligible_gift_campaigns(lines, campaigns)


def test_min_basket_total_blocks_and_allows_campaign() -> None:
    contract = CampaignContract(
        name="Eşik",
        campaign_type=CampaignType.PRODUCT_DISCOUNT,
        starts_at=NOW,
        ends_at=NOW,
        discount_type=DiscountType.PERCENT,
        discount_value=Decimal(10),
        min_basket_total=Decimal(50000),
        products=(CampaignProductLink("p1", "Ürün", ProductRelationType.RELATED),),
    )
    low = [BasketLine("l1", "p1", None, 1, Decimal(40000), None)]
    high = [BasketLine("l1", "p1", None, 1, Decimal(60000), None)]
    assert resolve_basket(low, _campaigns(contract)).lines["l1"].unit_discount == Decimal(0)
    assert resolve_basket(high, _campaigns(contract)).lines["l1"].unit_discount == Decimal("6000.00")


def _conditional_campaign() -> CampaignContract:
    return CampaignContract(
        name="Banka Koşullu",
        campaign_type=CampaignType.PRODUCT_DISCOUNT,
        starts_at=NOW,
        ends_at=NOW,
        discount_type=DiscountType.PERCENT,
        discount_value=Decimal(10),
        payment_conditions=(
            CampaignPaymentCondition(
                channel="pos",
                bank_ids=("b1",),
                card_type="consumer",
                installment_count=8,
            ),
        ),
        products=(
            CampaignProductLink("p1", "Ürün", ProductRelationType.RELATED),
        ),
    )


def test_payment_condition_filters_cash_and_card() -> None:
    lines = [BasketLine("l1", "p1", None, 1, Decimal(10000), None)]
    campaign = _campaigns(_conditional_campaign())
    cash = resolve_basket(
        lines,
        campaign,
        payment=PaymentContext(payment_type="cash"),
    )
    assert cash.lines["l1"].unit_discount == Decimal(0)

    matching = resolve_basket(
        lines,
        campaign,
        payment=PaymentContext(
            payment_type="card",
            channel="pos",
            bank_id="b1",
            card_type="consumer",
            installment_count=8,
        ),
    )
    assert matching.lines["l1"].unit_discount == Decimal("1000.00")

    other_bank = resolve_basket(
        lines,
        campaign,
        payment=PaymentContext(
            payment_type="card",
            channel="pos",
            bank_id="b2",
            card_type="consumer",
            installment_count=8,
        ),
    )
    assert other_bank.lines["l1"].unit_discount == Decimal(0)

    other_installment = resolve_basket(
        lines,
        campaign,
        payment=PaymentContext(
            payment_type="card",
            channel="pos",
            bank_id="b1",
            card_type="consumer",
            installment_count=9,
        ),
    )
    assert other_installment.lines["l1"].unit_discount == Decimal(0)


def test_qualifying_quantity_required_is_enforced() -> None:
    contract = CampaignContract(
        name="Adet Şartlı",
        campaign_type=CampaignType.PRODUCT_DISCOUNT,
        starts_at=NOW,
        ends_at=NOW,
        discount_type=DiscountType.PERCENT,
        discount_value=Decimal(10),
        products=(
            CampaignProductLink(
                "p1",
                "Ürün",
                ProductRelationType.QUALIFYING,
                quantity_required=2,
            ),
            CampaignProductLink("p1", "Ürün", ProductRelationType.RELATED),
        ),
    )
    one = [BasketLine("l1", "p1", None, 1, Decimal(10000), None)]
    two = [BasketLine("l1", "p1", None, 2, Decimal(10000), None)]
    assert resolve_basket(one, _campaigns(contract)).lines["l1"].unit_discount == Decimal(0)
    assert resolve_basket(two, _campaigns(contract)).lines["l1"].unit_discount == Decimal("1000.00")


def test_exclusion_group_keeps_largest_basket_campaign() -> None:
    def contract(name: str, product: str, percent: int) -> CampaignContract:
        return CampaignContract(
            name=name,
            campaign_type=CampaignType.PRODUCT_DISCOUNT,
            starts_at=NOW,
            ends_at=NOW,
            discount_type=DiscountType.PERCENT,
            discount_value=Decimal(percent),
            exclusion_group="grup",
            products=(
                CampaignProductLink(
                    product, product, ProductRelationType.RELATED
                ),
            ),
        )

    lines = [
        BasketLine("l1", "p1", None, 1, Decimal(10000), None),
        BasketLine("l2", "p2", None, 1, Decimal(10000), None),
    ]
    campaigns = _campaigns(
        contract("Büyük", "p1", 50),
        contract("Küçük", "p2", 10),
    )
    resolution = resolve_basket(lines, campaigns)
    assert resolution.lines["l1"].unit_discount == Decimal("5000.00")
    assert resolution.lines["l2"].unit_discount == Decimal(0)

    separate = _campaigns(
        contract("Büyük", "p1", 50),
        CampaignContract(
            name="Küçük",
            campaign_type=CampaignType.PRODUCT_DISCOUNT,
            starts_at=NOW,
            ends_at=NOW,
            discount_type=DiscountType.PERCENT,
            discount_value=Decimal(10),
            products=(
                CampaignProductLink(
                    "p2", "p2", ProductRelationType.RELATED
                ),
            ),
        ),
    )
    resolution = resolve_basket(lines, separate)
    assert resolution.lines["l1"].unit_discount == Decimal("5000.00")
    assert resolution.lines["l2"].unit_discount == Decimal("1000.00")
