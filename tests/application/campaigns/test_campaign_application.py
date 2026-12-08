from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from bayios.adapters.db.models.campaigns import DealerDiscountSetting, DealerPricing
from bayios.adapters.db.models.products import Product
from bayios.application.campaigns import (
    CampaignInput,
    CampaignProductInput,
    archive_campaign,
    create_campaign,
    get_campaign_detail,
    list_active_campaigns_for_product,
    list_campaigns,
    update_campaign,
)
from bayios.application.errors import ValidationError
from bayios.application.offers import (
    OfferInput,
    OfferItemInput,
    preview_offer_basket,
)
from bayios.domain.campaigns import (
    BasePriceType,
    CampaignType,
    DiscountType,
    ProductRelationType,
)
from bayios.domain.offers import PaymentType
from tests.fakes import FakeUnitOfWork

NOW = datetime(2026, 11, 10, 9, 0, tzinfo=UTC)
END = datetime(2026, 12, 31, 23, 59, tzinfo=UTC)


def _product() -> Product:
    return Product(
        id=uuid.uuid4(),
        name="Buzdolabı",
        name_normalized="buzdolabı",
        regular_price=Decimal(25999),
        website_discounted_price=Decimal(23999),
        physical_stock=1,
    )


def _input(
    product_id: uuid.UUID, **overrides: object
) -> CampaignInput:
    values: dict[str, object] = {
        "name": "Hediye Kampanyası",
        "campaign_type": CampaignType.GIFT,
        "starts_at": NOW,
        "ends_at": END,
        "base_price_type": BasePriceType.REGULAR,
        "discount_type": DiscountType.GIFT,
        "gift_description": "Buzdolabı hediye",
        "gift_optional": True,
        "gift_yes_base_price_type": BasePriceType.REGULAR,
        "gift_no_base_price_type": BasePriceType.WEBSITE_DISCOUNTED,
        "products": (
            CampaignProductInput(product_id, ProductRelationType.BENEFIT),
        ),
    }
    values.update(overrides)
    return CampaignInput(**values)  # type: ignore[arg-type]


@pytest.fixture
def setup() -> tuple[FakeUnitOfWork, Product]:
    uow = FakeUnitOfWork()
    product = _product()
    uow.products.add(product)
    uow.dealer_pricing.add(
        DealerPricing(
            id=uuid.uuid4(),
            product_id=product.id,
            cash_floor_price=Decimal(22000),
            card_floor_price=Decimal(22500),
        )
    )
    return uow, product


def _role_products() -> tuple[Product, Product]:
    qualifying = Product(
        id=uuid.uuid4(),
        name="Şart Ürünü",
        name_normalized="şart ürünü",
        regular_price=Decimal("1000.00"),
        physical_stock=10,
    )
    benefit = Product(
        id=uuid.uuid4(),
        name="Fayda Ürünü",
        name_normalized="fayda ürünü",
        regular_price=Decimal("2000.00"),
        physical_stock=10,
    )
    return qualifying, benefit


def _role_campaign_input(
    qualifying: Product,
    benefit: Product,
    *,
    discount_type: DiscountType,
    discount_value: Decimal,
    qualifying_quantity: int = 1,
) -> CampaignInput:
    return CampaignInput(
        name="Şart + Fayda",
        campaign_type=CampaignType.BUNDLE,
        starts_at=NOW,
        ends_at=END,
        base_price_type=BasePriceType.REGULAR,
        discount_type=DiscountType.INFO_ONLY,
        products=(
            CampaignProductInput(
                qualifying.id,
                ProductRelationType.QUALIFYING,
                quantity_required=qualifying_quantity,
            ),
            CampaignProductInput(
                benefit.id,
                ProductRelationType.BENEFIT,
                quantity_required=1,
                discount_type=discount_type,
                discount_value=discount_value,
                base_price_type=BasePriceType.REGULAR,
                applies_per_unit=True,
            ),
        ),
    )


def _cash_preview(
    uow: FakeUnitOfWork, items: tuple[OfferItemInput, ...]
) -> object:
    return preview_offer_basket(
        uow,
        OfferInput(
            customer_name="Fizibilite",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(0),
            dealer_discount_cash_percent=Decimal(0),
            items=items,
        ),
    )


@pytest.mark.parametrize(
    ("discount_type", "discount_value", "expected"),
    [
        (DiscountType.PERCENT, Decimal(25), Decimal("1500.00")),
        (DiscountType.FIXED_AMOUNT, Decimal(300), Decimal("1700.00")),
    ],
)
def test_campaign_applies_benefit_row_discount_only_with_qualifying_line(
    discount_type: DiscountType,
    discount_value: Decimal,
    expected: Decimal,
) -> None:
    uow = FakeUnitOfWork()
    qualifying, benefit = _role_products()
    uow.products.add(qualifying)
    uow.products.add(benefit)
    create_campaign(
        uow,
        _role_campaign_input(
            qualifying,
            benefit,
            discount_type=discount_type,
            discount_value=discount_value,
        ),
    )

    both = _cash_preview(
        uow,
        (
            OfferItemInput(qualifying.id, 1, auto_campaign=True),
            OfferItemInput(benefit.id, 1, auto_campaign=True),
        ),
    )
    benefit_line = next(
        line for line in both.lines if line.product_name == "Fayda Ürünü"
    )
    assert benefit_line.unit_price_cash == expected
    assert benefit_line.campaign_name == "Şart + Fayda"

    only_benefit = _cash_preview(
        uow,
        (OfferItemInput(benefit.id, 1, auto_campaign=True),),
    )
    unstaged = next(
        line
        for line in only_benefit.lines
        if line.product_name == "Fayda Ürünü"
    )
    assert unstaged.unit_price_cash == Decimal("2000.00")
    assert unstaged.campaign_name is None


def test_same_product_can_be_qualifying_and_benefit_with_one_time_discount() -> None:
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="1002 KMX",
        name_normalized="1002 kmx",
        regular_price=Decimal("1000.00"),
        physical_stock=10,
    )
    uow.products.add(product)
    create_campaign(
        uow,
        CampaignInput(
            name="İkinci Ürüne İndirim",
            campaign_type=CampaignType.BUNDLE,
            starts_at=NOW,
            ends_at=END,
            base_price_type=BasePriceType.REGULAR,
            discount_type=DiscountType.INFO_ONLY,
            products=(
                CampaignProductInput(
                    product.id,
                    ProductRelationType.QUALIFYING,
                    quantity_required=2,
                ),
                CampaignProductInput(
                    product.id,
                    ProductRelationType.BENEFIT,
                    quantity_required=1,
                    discount_type=DiscountType.FIXED_AMOUNT,
                    discount_value=Decimal(1000),
                    base_price_type=BasePriceType.REGULAR,
                    applies_per_unit=False,
                ),
            ),
        ),
    )

    two_units = _cash_preview(
        uow, (OfferItemInput(product.id, 2, auto_campaign=True),)
    )
    line = two_units.lines[0]
    assert line.campaign_name == "İkinci Ürüne İndirim"
    assert line.unit_price_cash == Decimal("500.00")
    assert line.line_total_cash == Decimal("1000.00")

    one_unit = _cash_preview(
        uow, (OfferItemInput(product.id, 1, auto_campaign=True),)
    )
    assert one_unit.lines[0].campaign_name is None
    assert one_unit.lines[0].unit_price_cash == Decimal("1000.00")


def test_campaign_qualifying_quantity_is_enforced() -> None:
    uow = FakeUnitOfWork()
    qualifying, benefit = _role_products()
    uow.products.add(qualifying)
    uow.products.add(benefit)
    create_campaign(
        uow,
        _role_campaign_input(
            qualifying,
            benefit,
            discount_type=DiscountType.PERCENT,
            discount_value=Decimal(25),
            qualifying_quantity=2,
        ),
    )

    short = _cash_preview(
        uow,
        (
            OfferItemInput(qualifying.id, 1, auto_campaign=True),
            OfferItemInput(benefit.id, 1, auto_campaign=True),
        ),
    )
    short_line = next(
        line for line in short.lines if line.product_name == "Fayda Ürünü"
    )
    assert short_line.unit_price_cash == Decimal("2000.00")
    assert short_line.campaign_name is None

    satisfied = _cash_preview(
        uow,
        (
            OfferItemInput(qualifying.id, 2, auto_campaign=True),
            OfferItemInput(benefit.id, 1, auto_campaign=True),
        ),
    )
    satisfied_line = next(
        line
        for line in satisfied.lines
        if line.product_name == "Fayda Ürünü"
    )
    assert satisfied_line.unit_price_cash == Decimal("1500.00")
    assert satisfied_line.campaign_name == "Şart + Fayda"


def test_create_campaign_builds_v1_and_gift_scenarios(
    setup: tuple[FakeUnitOfWork, Product],
) -> None:
    uow, product = setup

    campaign_id = create_campaign(uow, _input(product.id))
    detail = get_campaign_detail(uow, campaign_id, now=NOW)

    assert detail is not None
    assert detail.current_version.version_no == 1
    assert len(detail.versions) == 1
    assert detail.selected_product_name == product.name
    assert detail.scenarios[0].final_price == Decimal("23399.10")
    assert detail.scenarios[1].final_price == Decimal("21599.10")
    assert detail.scenarios[0].cash_floor_price == Decimal("22000.00")
    assert detail.scenarios[0].card_floor_price == Decimal("22500.00")

    items, total = list_campaigns(uow, state="active", now=NOW)
    assert total == 1
    assert items[0].name == "Hediye Kampanyası"
    assert items[0].state == "active"
    assert items[0].product_count == 1


def test_update_without_changes_keeps_single_version(
    setup: tuple[FakeUnitOfWork, Product],
) -> None:
    uow, product = setup
    campaign_id = create_campaign(uow, _input(product.id))

    update_campaign(uow, campaign_id, _input(product.id))
    detail = get_campaign_detail(uow, campaign_id, now=NOW)

    assert detail is not None
    assert len(detail.versions) == 1


def test_update_creates_new_version_and_preserves_old(
    setup: tuple[FakeUnitOfWork, Product],
) -> None:
    uow, product = setup
    campaign_id = create_campaign(uow, _input(product.id))

    update_campaign(uow, campaign_id, _input(product.id, name="Yeni Ad"))
    detail = get_campaign_detail(uow, campaign_id, now=NOW)

    assert detail is not None
    assert detail.current_version.name == "Yeni Ad"
    assert detail.current_version.version_no == 2
    assert len(detail.versions) == 2
    assert detail.versions[1].name == "Hediye Kampanyası"


def test_archive_moves_campaign_to_history(
    setup: tuple[FakeUnitOfWork, Product],
) -> None:
    uow, product = setup
    campaign_id = create_campaign(uow, _input(product.id))

    archive_campaign(uow, campaign_id, archived=True)

    active, active_total = list_campaigns(uow, state="active", now=NOW)
    history, history_total = list_campaigns(uow, state="history", now=NOW)

    assert active_total == 0
    assert active == ()
    assert history_total == 1
    assert history[0].state == "archived"


def test_active_campaigns_for_product_use_floor_prices_separately(
    setup: tuple[FakeUnitOfWork, Product],
) -> None:
    uow, product = setup
    create_campaign(uow, _input(product.id))

    views = list_active_campaigns_for_product(uow, product.id, now=NOW)

    assert len(views) == 1
    assert views[0].scenarios[0].final_price == Decimal("23399.10")
    assert views[0].scenarios[0].cash_floor_price == Decimal("22000.00")
    assert views[0].relation_label == "Fayda ürünü"


def test_active_campaigns_use_link_discount_for_badge_and_price(
    setup: tuple[FakeUnitOfWork, Product],
) -> None:
    uow, product = setup
    create_campaign(
        uow,
        _input(
            product.id,
            name="Düğün",
            campaign_type=CampaignType.PRODUCT_DISCOUNT,
            discount_type=DiscountType.PERCENT,
            discount_value=Decimal(10),
            gift_description=None,
            gift_optional=False,
            products=(
                CampaignProductInput(
                    product_id=product.id,
                    relation_type=ProductRelationType.RELATED,
                    discount_type=DiscountType.PERCENT,
                    discount_value=Decimal(25),
                ),
            ),
        ),
    )

    views = list_active_campaigns_for_product(uow, product.id, now=NOW)

    assert len(views) == 1
    assert views[0].discount_type == "percent"
    assert views[0].discount_value == Decimal(25)
    assert views[0].scenarios[0].discount_amount == Decimal("6499.75")
    assert views[0].scenarios[0].final_price == Decimal("19499.25")


def test_active_campaigns_use_campaign_percent_for_price(
    setup: tuple[FakeUnitOfWork, Product],
) -> None:
    uow, product = setup
    create_campaign(
        uow,
        _input(
            product.id,
            name="Yüzde Kampanyası",
            campaign_type=CampaignType.PRODUCT_DISCOUNT,
            discount_type=DiscountType.PERCENT,
            discount_value=Decimal(20),
            gift_description=None,
            gift_optional=False,
        ),
    )

    views = list_active_campaigns_for_product(uow, product.id, now=NOW)

    assert len(views) == 1
    assert views[0].discount_value == Decimal(20)
    assert views[0].scenarios[0].final_price == Decimal("20799.20")


def test_active_campaigns_for_product_omit_unrelated_campaigns(
    setup: tuple[FakeUnitOfWork, Product],
) -> None:
    uow, product = setup
    other_product = _product()
    uow.products.add(other_product)
    create_campaign(uow, _input(other_product.id))

    assert list_active_campaigns_for_product(uow, product.id, now=NOW) == ()


def test_missing_product_is_rejected(
    setup: tuple[FakeUnitOfWork, Product],
) -> None:
    uow, _ = setup

    with pytest.raises(ValidationError, match="bulunamadı"):
        create_campaign(uow, _input(uuid.uuid4()))


def test_campaign_validation_errors_are_turkish(
    setup: tuple[FakeUnitOfWork, Product],
) -> None:
    uow, product = setup

    with pytest.raises(ValidationError, match="Hediye indirimi değer almaz"):
        create_campaign(
            uow, _input(product.id, discount_value=Decimal(5))
        )
    with pytest.raises(
        ValidationError,
        match="Hediye kampanyalarında hediye açıklaması zorunludur",
    ):
        create_campaign(
            uow,
            _input(
                product.id,
                gift_description=None,
                gift_optional=False,
            ),
        )


def test_default_dealer_percent_is_used_and_can_be_overridden(
    setup: tuple[FakeUnitOfWork, Product],
) -> None:
    uow, product = setup
    uow.dealer_pricing.setting = DealerDiscountSetting(
        id=uuid.uuid4(), default_percent=Decimal("15.00")
    )
    campaign_id = create_campaign(uow, _input(product.id))

    detail = get_campaign_detail(uow, campaign_id, now=NOW)
    overridden = get_campaign_detail(
        uow, campaign_id, dealer_percent=Decimal(10), now=NOW
    )

    assert detail is not None
    assert detail.dealer_percent == Decimal("15.00")
    assert detail.scenarios[0].final_price == Decimal("22099.15")
    assert overridden is not None
    assert overridden.scenarios[0].final_price == Decimal("23399.10")


def test_expired_campaign_is_not_active_but_in_history(
    setup: tuple[FakeUnitOfWork, Product],
) -> None:
    uow, product = setup
    create_campaign(
        uow,
        _input(
            product.id,
            starts_at=NOW - timedelta(days=60),
            ends_at=NOW - timedelta(days=30),
        ),
    )

    active, active_total = list_campaigns(uow, state="active", now=NOW)
    history, history_total = list_campaigns(uow, state="history", now=NOW)

    assert active_total == 0
    assert active == ()
    assert history_total == 1
    assert history[0].state == "expired"


def test_scheduled_campaign_is_upcoming_in_active_list(
    setup: tuple[FakeUnitOfWork, Product],
) -> None:
    uow, product = setup
    create_campaign(
        uow,
        _input(
            product.id,
            starts_at=NOW + timedelta(days=10),
            ends_at=NOW + timedelta(days=20),
        ),
    )

    active, total = list_campaigns(uow, state="active", now=NOW)

    assert total == 1
    assert active[0].state == "scheduled"
    assert active[0].state_label == "Yaklaşan"


def test_list_filters_by_query_type_and_date(
    setup: tuple[FakeUnitOfWork, Product],
) -> None:
    uow, product = setup
    create_campaign(
        uow,
        _input(product.id, ends_at=NOW + timedelta(days=5)),
    )
    create_campaign(
        uow,
        _input(
            product.id,
            name="Kış İndirimi",
            campaign_type=CampaignType.PRODUCT_DISCOUNT,
            discount_type=DiscountType.PERCENT,
            discount_value=Decimal(10),
            gift_description=None,
            gift_optional=False,
            gift_yes_base_price_type=None,
            gift_no_base_price_type=None,
            starts_at=NOW + timedelta(days=10),
            ends_at=NOW + timedelta(days=20),
        ),
    )

    by_query, query_total = list_campaigns(uow, query="Kış", now=NOW)
    by_type, type_total = list_campaigns(
        uow, campaign_type=CampaignType.PRODUCT_DISCOUNT, now=NOW
    )
    by_from, from_total = list_campaigns(
        uow, date_from=NOW + timedelta(days=7), now=NOW
    )
    by_to, to_total = list_campaigns(
        uow, date_to=NOW + timedelta(days=7), now=NOW
    )

    assert query_total == 1
    assert by_query[0].name == "Kış İndirimi"
    assert type_total == 1
    assert by_type[0].name == "Kış İndirimi"
    assert from_total == 1
    assert by_from[0].name == "Kış İndirimi"
    assert to_total == 1
    assert by_to[0].name == "Hediye Kampanyası"


def test_product_without_website_price_uses_regular(
    setup: tuple[FakeUnitOfWork, Product],
) -> None:
    uow, _ = setup
    product = Product(
        id=uuid.uuid4(),
        name="Fırın",
        name_normalized="fırın",
        regular_price=Decimal(25999),
        website_discounted_price=None,
        physical_stock=1,
    )
    uow.products.add(product)
    campaign_id = create_campaign(uow, _input(product.id))

    detail = get_campaign_detail(uow, campaign_id, now=NOW)

    assert detail is not None
    assert detail.scenarios[1].final_price == Decimal("23399.10")
    assert detail.scenarios[1].warning is not None
    assert "Oliz fiyatı" in detail.scenarios[1].warning


def test_invalid_dealer_percent_override_is_rejected(
    setup: tuple[FakeUnitOfWork, Product],
) -> None:
    uow, product = setup
    campaign_id = create_campaign(uow, _input(product.id))

    with pytest.raises(ValidationError, match="%0"):
        get_campaign_detail(
            uow, campaign_id, dealer_percent=Decimal(101), now=NOW
        )
