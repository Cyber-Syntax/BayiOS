from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from bayios.domain.commissions import (
    COMMISSION_PERIOD_TIMEZONE,
    CardType,
    CommissionLimit,
    CommissionPeriodStatus,
    CommissionRate,
    OderoTier,
    PaymentChannel,
    ProductCommissionGroup,
    ProfitTargetType,
    calculate_reference_price,
    commission_percent_for,
    effective_max_installments,
    odero_tier,
    period_bounds,
    period_key_for,
    validate_period,
)


def _rate(
    channel: PaymentChannel,
    installment: int,
    percent: str,
    *,
    group: ProductCommissionGroup = ProductCommissionGroup.OTHER,
    bank: str | None = "ykb",
    tier: OderoTier | None = None,
) -> CommissionRate:
    return CommissionRate(
        channel=channel,
        bank_id=bank,
        product_group=group,
        installment_count=installment,
        commission_percent=Decimal(percent),
        amount_tier=tier,
    )


def test_period_helpers_and_validation() -> None:
    start, end = period_bounds(2026, 11)

    assert period_key_for(datetime(2026, 11, 11, tzinfo=UTC)) == "2026-11"
    assert period_key_for(datetime(2026, 12, 31, 22, tzinfo=UTC)) == "2027-01"
    assert start == datetime(2026, 11, 1, tzinfo=COMMISSION_PERIOD_TIMEZONE)
    assert end.day == 30
    assert end == datetime(
        2026,
        11,
        30,
        23,
        59,
        59,
        999999,
        tzinfo=COMMISSION_PERIOD_TIMEZONE,
    )
    validate_period(
        period_key="2026-11",
        valid_from=start,
        valid_until=end,
        status=CommissionPeriodStatus.ACTIVE,
    )
    with pytest.raises(ValueError):
        validate_period(
            period_key="2026-11",
            valid_from=start,
            valid_until=datetime(2026, 11, 29, tzinfo=UTC),
            status=CommissionPeriodStatus.ACTIVE,
        )


def test_period_validation_requires_exact_local_datetime_boundaries() -> None:
    start, end = period_bounds(2026, 11)

    with pytest.raises(ValueError, match="başlangıcı"):
        validate_period(
            period_key="2026-11",
            valid_from=start.replace(hour=12),
            valid_until=end,
            status=CommissionPeriodStatus.ACTIVE,
        )
    with pytest.raises(ValueError, match="bitişi"):
        validate_period(
            period_key="2026-11",
            valid_from=start,
            valid_until=end.replace(second=0, microsecond=0),
            status=CommissionPeriodStatus.ACTIVE,
        )


def test_rate_validation() -> None:
    assert _rate(PaymentChannel.POS, 2, "4", bank=None).bank_id is None
    assert (
        _rate(PaymentChannel.CHIPPIN, 1, "3", bank="ykb").bank_id == "ykb"
    )
    assert (
        _rate(
            PaymentChannel.ODERO,
            2,
            "4",
            group=ProductCommissionGroup.KLIMA,
            tier=None,
        ).amount_tier
        is None
    )
    with pytest.raises(ValueError):
        _rate(
            PaymentChannel.ODERO,
            2,
            "4",
            group=ProductCommissionGroup.KLIMA,
            tier=OderoTier.UNDER_20000,
        )
    with pytest.raises(ValueError):
        _rate(PaymentChannel.ODERO, 2, "4", bank="ykb", tier=None)
    with pytest.raises(ValueError):
        _rate(PaymentChannel.POS, 2, "101")
    with pytest.raises(ValueError):
        _rate(PaymentChannel.POS, 0, "4")


def test_odero_tier_uses_basket_total() -> None:
    assert odero_tier(Decimal(19999)) is OderoTier.UNDER_20000
    assert odero_tier(Decimal(20000)) is OderoTier.OVER_20000
    assert odero_tier(Decimal(50000)) is OderoTier.OVER_20000


def test_effective_max_installments_applies_all_caps() -> None:
    pos_rates = [
        _rate(PaymentChannel.POS, installment, "4")
        for installment in range(1, 41)
    ]
    klima_rates = [
        _rate(
            PaymentChannel.POS,
            installment,
            "5",
            group=ProductCommissionGroup.KLIMA,
        )
        for installment in range(1, 41)
    ]
    limits = [
        CommissionLimit(channel=PaymentChannel.POS, max_installments=35),
        CommissionLimit(channel=PaymentChannel.ODERO, max_installments=33),
        CommissionLimit(
            channel=PaymentChannel.ODERO, bank_id="ykb", max_installments=21
        ),
        CommissionLimit(channel=PaymentChannel.CHIPPIN, max_installments=37),
        CommissionLimit(
            product_group=ProductCommissionGroup.KLIMA, max_installments=39
        ),
        CommissionLimit(category_id="tv-cat", max_installments=17),
        CommissionLimit(
            product_group=ProductCommissionGroup.OTHER, max_installments=29
        ),
        CommissionLimit(card_type=CardType.BUSINESS, max_installments=13),
    ]
    total = Decimal(50000)

    assert (
        effective_max_installments(
            pos_rates,
            limits,
            channel=PaymentChannel.POS,
            bank_id="ykb",
            product_group=ProductCommissionGroup.OTHER,
            card_type=CardType.CONSUMER,
            total=total,
        )
        == 29
    )
    assert (
        effective_max_installments(
            pos_rates,
            limits,
            channel=PaymentChannel.POS,
            bank_id="ykb",
            product_group=ProductCommissionGroup.OTHER,
            card_type=CardType.CONSUMER,
            total=total,
            category_ids=("tv-cat",),
        )
        == 17
    )
    assert (
        effective_max_installments(
            klima_rates,
            limits,
            channel=PaymentChannel.POS,
            bank_id="ykb",
            product_group=ProductCommissionGroup.KLIMA,
            card_type=CardType.CONSUMER,
            total=total,
        )
        == 35
    )
    assert (
        effective_max_installments(
            pos_rates,
            limits,
            channel=PaymentChannel.POS,
            bank_id="ykb",
            product_group=ProductCommissionGroup.OTHER,
            card_type=CardType.BUSINESS,
            total=total,
        )
        == 13
    )

    odero_rates = [
        _rate(
            PaymentChannel.ODERO,
            installment,
            "4",
            tier=OderoTier.OVER_20000,
        )
        for installment in range(1, 41)
    ]
    odero_other_rates = [
        _rate(
            PaymentChannel.ODERO,
            installment,
            "4",
            bank="other",
            tier=OderoTier.OVER_20000,
        )
        for installment in range(1, 41)
    ]
    assert (
        effective_max_installments(
            odero_rates,
            limits,
            channel=PaymentChannel.ODERO,
            bank_id="ykb",
            product_group=ProductCommissionGroup.OTHER,
            card_type=CardType.CONSUMER,
            total=Decimal(50000),
        )
        == 21
    )
    assert (
        effective_max_installments(
            odero_other_rates,
            limits,
            channel=PaymentChannel.ODERO,
            bank_id="other",
            product_group=ProductCommissionGroup.OTHER,
            card_type=CardType.CONSUMER,
            total=Decimal(50000),
        )
        == 29
    )


def test_bank_specific_limit_replaces_general_limit() -> None:
    rates = [
        _rate(PaymentChannel.POS, installment, "4", bank=None)
        for installment in range(1, 41)
    ]
    limits = [
        CommissionLimit(channel=PaymentChannel.POS, max_installments=11),
        CommissionLimit(
            channel=PaymentChannel.POS, bank_id="akbank", max_installments=22
        ),
    ]

    assert (
        effective_max_installments(
            rates,
            limits,
            channel=PaymentChannel.POS,
            bank_id="akbank",
            product_group=ProductCommissionGroup.OTHER,
            card_type=CardType.CONSUMER,
            total=Decimal(1000),
        )
        == 22
    )
    assert (
        effective_max_installments(
            rates,
            limits,
            channel=PaymentChannel.POS,
            bank_id="other-bank",
            product_group=ProductCommissionGroup.OTHER,
            card_type=CardType.CONSUMER,
            total=Decimal(1000),
        )
        == 11
    )


def test_category_cap_cannot_be_raised_by_bank_limit() -> None:
    rates = [
        _rate(PaymentChannel.POS, installment, "4", bank=None)
        for installment in range(1, 41)
    ]
    limits = [
        CommissionLimit(
            channel=PaymentChannel.POS, bank_id="akbank", max_installments=22
        ),
        CommissionLimit(category_id="tv-cat", max_installments=6),
    ]

    assert (
        effective_max_installments(
            rates,
            limits,
            channel=PaymentChannel.POS,
            bank_id="akbank",
            product_group=ProductCommissionGroup.OTHER,
            card_type=CardType.CONSUMER,
            total=Decimal(1000),
            category_ids=("tv-cat",),
        )
        == 6
    )


def test_effective_installment_cap_uses_general_rates_per_missing_installment() -> None:
    # Fictional rows/counts; only per-installment bank precedence is under test.
    rates = [
        *(
            _rate(PaymentChannel.POS, installment, "0", bank=None)
            for installment in range(1, 5)
        ),
        _rate(
            PaymentChannel.POS,
            2,
            "0",
            bank="fictional-test-bank",
        ),
    ]

    assert effective_max_installments(
        rates,
        [],
        channel=PaymentChannel.POS,
        bank_id="fictional-test-bank",
        product_group=ProductCommissionGroup.OTHER,
        card_type=CardType.CONSUMER,
        total=Decimal(100),
    ) == 4


def test_commission_percent_lookup() -> None:
    rates = [
        _rate(PaymentChannel.POS, 2, "4"),
        _rate(PaymentChannel.POS, 3, "7.25"),
        _rate(
            PaymentChannel.ODERO,
            2,
            "5",
            tier=OderoTier.OVER_20000,
        ),
    ]

    assert (
        commission_percent_for(
            rates,
            channel=PaymentChannel.POS,
            bank_id="ykb",
            product_group=ProductCommissionGroup.OTHER,
            installment_count=3,
            total=Decimal(50000),
        )
        == Decimal("7.25")
    )
    assert (
        commission_percent_for(
            rates,
            channel=PaymentChannel.ODERO,
            bank_id="ykb",
            product_group=ProductCommissionGroup.OTHER,
            installment_count=2,
            total=Decimal(20000),
        )
        == Decimal(5)
    )
    assert (
        commission_percent_for(
            rates,
            channel=PaymentChannel.ODERO,
            bank_id="ykb",
            product_group=ProductCommissionGroup.OTHER,
            installment_count=2,
            total=Decimal(19999),
        )
        is None
    )


def test_rate_lookup_falls_back_to_general() -> None:
    rates = [
        _rate(PaymentChannel.POS, installment, "4", bank=None)
        for installment in range(1, 11)
    ] + [_rate(PaymentChannel.POS, 8, "15", bank="akbank")]

    assert (
        commission_percent_for(
            rates,
            channel=PaymentChannel.POS,
            bank_id="akbank",
            product_group=ProductCommissionGroup.OTHER,
            installment_count=2,
            total=Decimal(1000),
        )
        == Decimal(4)
    )
    assert (
        commission_percent_for(
            rates,
            channel=PaymentChannel.POS,
            bank_id="akbank",
            product_group=ProductCommissionGroup.OTHER,
            installment_count=8,
            total=Decimal(1000),
        )
        == Decimal(15)
    )
    assert (
        commission_percent_for(
            rates,
            channel=PaymentChannel.POS,
            bank_id="other-bank",
            product_group=ProductCommissionGroup.OTHER,
            installment_count=8,
            total=Decimal(1000),
        )
        == Decimal(4)
    )


def test_chippin_rate_without_group_applies() -> None:
    rates = [
        CommissionRate(
            channel=PaymentChannel.CHIPPIN,
            bank_id=None,
            product_group=None,
            installment_count=2,
            commission_percent=Decimal(3),
        )
    ]

    assert (
        commission_percent_for(
            rates,
            channel=PaymentChannel.CHIPPIN,
            bank_id=None,
            product_group=ProductCommissionGroup.OTHER,
            installment_count=2,
            total=Decimal(1000),
        )
        == Decimal(3)
    )


def test_klima_odero_rate_has_no_tier() -> None:
    rates = [
        CommissionRate(
            channel=PaymentChannel.ODERO,
            bank_id="akbank",
            product_group=ProductCommissionGroup.KLIMA,
            installment_count=2,
            commission_percent=Decimal(4),
            amount_tier=None,
        )
    ]

    for total in (Decimal(19999), Decimal(20000), Decimal(50000)):
        assert (
            commission_percent_for(
                rates,
                channel=PaymentChannel.ODERO,
                bank_id="akbank",
                product_group=ProductCommissionGroup.KLIMA,
                installment_count=2,
                total=total,
            )
            == Decimal(4)
        )


def test_chippin_bank_specific_rate_and_limit() -> None:
    rates = [
        CommissionRate(
            channel=PaymentChannel.CHIPPIN,
            bank_id=None,
            product_group=None,
            installment_count=1,
            commission_percent=Decimal(3),
        ),
        CommissionRate(
            channel=PaymentChannel.CHIPPIN,
            bank_id="akbank",
            product_group=None,
            installment_count=3,
            commission_percent=Decimal(5),
        ),
        CommissionRate(
            channel=PaymentChannel.CHIPPIN,
            bank_id="akbank",
            product_group=None,
            installment_count=40,
            commission_percent=Decimal(7),
        ),
    ]
    limits = [
        CommissionLimit(channel=PaymentChannel.CHIPPIN, max_installments=25),
        CommissionLimit(
            channel=PaymentChannel.CHIPPIN,
            bank_id="akbank",
            card_type=CardType.BUSINESS,
            max_installments=33,
        ),
    ]

    assert (
        commission_percent_for(
            rates,
            channel=PaymentChannel.CHIPPIN,
            bank_id="akbank",
            product_group=ProductCommissionGroup.OTHER,
            installment_count=1,
            total=Decimal(1000),
        )
        == Decimal(3)
    )
    assert (
        commission_percent_for(
            rates,
            channel=PaymentChannel.CHIPPIN,
            bank_id="akbank",
            product_group=ProductCommissionGroup.OTHER,
            installment_count=3,
            total=Decimal(1000),
        )
        == Decimal(5)
    )
    assert (
        commission_percent_for(
            rates,
            channel=PaymentChannel.CHIPPIN,
            bank_id="other",
            product_group=ProductCommissionGroup.OTHER,
            installment_count=3,
            total=Decimal(1000),
        )
        is None
    )
    assert (
        effective_max_installments(
            rates,
            limits,
            channel=PaymentChannel.CHIPPIN,
            bank_id="akbank",
            product_group=ProductCommissionGroup.OTHER,
            card_type=CardType.BUSINESS,
            total=Decimal(1000),
        )
        == 33
    )
    assert (
        effective_max_installments(
            rates,
            limits,
            channel=PaymentChannel.CHIPPIN,
            bank_id="akbank",
            product_group=ProductCommissionGroup.OTHER,
            card_type=CardType.CONSUMER,
            total=Decimal(1000),
        )
        == 25
    )
    assert (
        effective_max_installments(
            rates,
            limits,
            channel=PaymentChannel.CHIPPIN,
            bank_id="other",
            product_group=ProductCommissionGroup.OTHER,
            card_type=CardType.BUSINESS,
            total=Decimal(1000),
        )
        == 1
    )


def test_reference_price_examples() -> None:
    reference = calculate_reference_price(
        Decimal(30000),
        ProfitTargetType.FIXED_AMOUNT,
        Decimal(1500),
        Decimal(5),
    )
    zero = calculate_reference_price(
        Decimal(30000),
        ProfitTargetType.FIXED_AMOUNT,
        Decimal(1500),
        Decimal(0),
    )
    missing = calculate_reference_price(
        Decimal(30000), None, None, Decimal(5)
    )
    no_cost = calculate_reference_price(
        None, ProfitTargetType.PERCENT, Decimal(10), Decimal(5)
    )

    assert reference.price == Decimal("33157.89")
    assert zero.price == Decimal("31500.00")
    assert missing.price is None
    assert missing.warning is None
    assert no_cost.price is None
    assert no_cost.warning is not None
