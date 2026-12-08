from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from bayios.adapters.db.models.products import ProductCategory
from bayios.application.errors import ProductAlreadyExistsError, ValidationError
from bayios.application.products import (
    DealerPricingInput,
    create_manual_product,
    update_product,
)
from tests.fakes import FakeUnitOfWork


def test_edit_saves_product_dealer_stock_and_scraper_id_together() -> None:
    uow = FakeUnitOfWork()
    category = ProductCategory(id=uuid.uuid4(), name="Klima")
    uow.products.add_category(category)
    product = create_manual_product(
        uow,
        name="07325 A",
        regular_price=Decimal(38099),
        website_discounted_price=Decimal(34099),
        cost_price=Decimal(25000),
        physical_stock=5,
    )
    initial_prices = len(uow.products.get_price_history(product.id))
    initial_movements = len(uow.products.get_stock_movements(product.id))

    updated = update_product(
        uow,
        product.id,
        name="07325 A V2",
        regular_price=Decimal(40000),
        website_discounted_price=Decimal(36000),
        cost_price=Decimal(27000),
        category_id=category.id,
        external_id="7188220260",
        dealer_pricing=DealerPricingInput(
            cash_floor_price=Decimal(36000),
            card_floor_price=Decimal(36500),
            note="Kasım bayi fiyatı",
        ),
        physical_stock=9,
    )

    assert uow.committed
    assert updated.name == "07325 A V2"
    assert updated.name_normalized == "07325 a v2"
    assert updated.regular_price == Decimal(40000)
    assert updated.website_discounted_price == Decimal(36000)
    assert updated.cost_price == Decimal(27000)
    assert updated.category_id == category.id
    assert updated.external_id == "7188220260"
    assert updated.physical_stock == 9

    assert len(uow.products.get_price_history(product.id)) == initial_prices + 3
    pricing = uow.dealer_pricing.get(product.id)
    assert pricing is not None
    assert pricing.cash_floor_price == Decimal(36000)
    assert pricing.card_floor_price == Decimal(36500)
    assert pricing.note == "Kasım bayi fiyatı"
    assert len(uow.dealer_pricing.pricing_history) == 1

    movements = uow.products.get_stock_movements(product.id)
    assert len(movements) == initial_movements + 1
    latest = movements[-1]
    assert latest.movement_type == "manual_adjustment"
    assert latest.quantity_delta == 4
    assert latest.quantity_before == 5
    assert latest.quantity_after == 9


def test_unchanged_values_write_no_history_movement_or_dealer_row() -> None:
    uow = FakeUnitOfWork()
    product = create_manual_product(
        uow,
        name="10121",
        regular_price=Decimal(39999),
        website_discounted_price=Decimal(35999),
        cost_price=Decimal(32000),
        physical_stock=4,
    )
    initial_prices = len(uow.products.get_price_history(product.id))
    initial_movements = len(uow.products.get_stock_movements(product.id))

    update_product(
        uow,
        product.id,
        name=product.name,
        regular_price=Decimal(39999),
        website_discounted_price=Decimal(35999),
        cost_price=Decimal(32000),
        dealer_pricing=DealerPricingInput(),
        physical_stock=4,
    )

    assert uow.committed
    assert len(uow.products.get_price_history(product.id)) == initial_prices
    assert len(uow.products.get_stock_movements(product.id)) == initial_movements
    assert uow.dealer_pricing.get(product.id) is None


def test_dealer_pricing_history_is_written_only_on_change() -> None:
    uow = FakeUnitOfWork()
    product = create_manual_product(uow, name="Ürün")

    update_product(
        uow,
        product.id,
        name=product.name,
        dealer_pricing=DealerPricingInput(
            cash_floor_price=Decimal(22000),
            card_floor_price=Decimal(22500),
        ),
    )
    assert len(uow.dealer_pricing.pricing_history) == 1
    pricing = uow.dealer_pricing.get(product.id)
    assert pricing is not None
    pricing_updated_at = pricing.updated_at

    update_product(
        uow,
        product.id,
        name=product.name,
        dealer_pricing=DealerPricingInput(
            cash_floor_price=Decimal(22000),
            card_floor_price=Decimal(22500),
        ),
    )
    assert len(uow.dealer_pricing.pricing_history) == 1
    assert pricing.updated_at == pricing_updated_at

    update_product(
        uow,
        product.id,
        name=product.name,
        dealer_pricing=DealerPricingInput(
            cash_floor_price=Decimal(22000),
            card_floor_price=None,
        ),
    )
    assert len(uow.dealer_pricing.pricing_history) == 2
    pricing = uow.dealer_pricing.get(product.id)
    assert pricing is not None
    assert pricing.card_floor_price is None


def test_unchanged_stock_does_not_append_a_movement() -> None:
    uow = FakeUnitOfWork()
    product = create_manual_product(uow, name="Stok Testi", physical_stock=7)
    initial_movements = len(uow.products.get_stock_movements(product.id))

    update_product(
        uow,
        product.id,
        name=product.name,
        physical_stock=7,
    )

    assert len(uow.products.get_stock_movements(product.id)) == initial_movements


def test_external_id_alias_roundtrip_and_clear() -> None:
    uow = FakeUnitOfWork()
    product = create_manual_product(uow, name="07325 B")

    update_product(uow, product.id, name=product.name, external_id="OLD-1")
    assert product.external_id == "OLD-1"
    assert list(uow.products.get_external_id_history()) == []

    update_product(uow, product.id, name=product.name, external_id="NEW-1")
    assert product.external_id == "NEW-1"
    assert [entry.external_id for entry in uow.products.get_external_id_history()] == [
        "OLD-1"
    ]

    # Eski ID'yi yeniden sahiplenmek o alias satırını siler, NEW-1'i alias yapar.
    update_product(uow, product.id, name=product.name, external_id="OLD-1")
    assert product.external_id == "OLD-1"
    assert [entry.external_id for entry in uow.products.get_external_id_history()] == [
        "NEW-1"
    ]

    # Boş ID temizler ve önceki değeri alias olarak korur.
    update_product(uow, product.id, name=product.name, external_id="")
    assert product.external_id is None
    assert [entry.external_id for entry in uow.products.get_external_id_history()] == [
        "NEW-1",
        "OLD-1",
    ]

    # Alan hiç gönderilmezse mevcut ID korunur.
    update_product(uow, product.id, name=product.name)
    assert product.external_id is None


def test_create_manual_product_stores_trimmed_external_id() -> None:
    uow = FakeUnitOfWork()

    product = create_manual_product(
        uow, name="Manuel Ürün", external_id=" 00123 "
    )

    assert uow.committed
    assert product.external_id == "00123"


def test_create_manual_product_treats_blank_external_id_as_none() -> None:
    uow = FakeUnitOfWork()

    product = create_manual_product(uow, name="Manuel Ürün", external_id="   ")

    assert product.external_id is None


def test_create_manual_product_rejects_external_id_of_another_product() -> None:
    uow = FakeUnitOfWork()
    first = create_manual_product(uow, name="Ürün 1", external_id="SHARED")

    with pytest.raises(
        ProductAlreadyExistsError, match="başka bir üründe kullanılıyor"
    ):
        create_manual_product(uow, name="Ürün 2", external_id="SHARED")

    assert [product.name for product in uow.products.get_all()] == ["Ürün 1"]

    # Başka ürünün alias'ı da çakışma sayılır.
    update_product(uow, first.id, name=first.name, external_id="SHARED-NEW")
    with pytest.raises(
        ProductAlreadyExistsError, match="başka bir üründe kullanılıyor"
    ):
        create_manual_product(uow, name="Ürün 2", external_id="SHARED")


def test_create_manual_product_saves_dealer_pricing_and_history() -> None:
    uow = FakeUnitOfWork()

    product = create_manual_product(
        uow,
        name="Bayi Fiyatlı Ürün",
        dealer_pricing=DealerPricingInput(
            cash_floor_price=Decimal("90.00"),
            card_floor_price=Decimal("95.00"),
            note="  Kasım bayi fiyatı  ",
        ),
    )

    pricing = uow.dealer_pricing.get(product.id)
    assert pricing is not None
    assert pricing.cash_floor_price == Decimal("90.00")
    assert pricing.card_floor_price == Decimal("95.00")
    assert pricing.note == "Kasım bayi fiyatı"
    assert uow.committed

    history = uow.dealer_pricing.get_history(product.id)
    assert len(history) == 1
    assert history[0].old_cash_floor is None
    assert history[0].new_cash_floor == Decimal("90.00")
    assert history[0].old_card_floor is None
    assert history[0].new_card_floor == Decimal("95.00")
    assert history[0].note == "Kasım bayi fiyatı"


def test_create_manual_product_skips_blank_dealer_pricing() -> None:
    uow = FakeUnitOfWork()

    product = create_manual_product(
        uow,
        name="Bayi Fiyatsız Ürün",
        dealer_pricing=DealerPricingInput(),
    )

    assert uow.dealer_pricing.get(product.id) is None
    assert uow.dealer_pricing.get_history(product.id) == []


def test_create_manual_product_rejects_negative_floor_prices_without_writes() -> None:
    uow = FakeUnitOfWork()

    with pytest.raises(ValidationError, match="taban fiyatları negatif olamaz"):
        create_manual_product(
            uow,
            name="Negatif Tabanlı Ürün",
            dealer_pricing=DealerPricingInput(
                cash_floor_price=Decimal("-1.00")
            ),
        )

    assert uow.products.get_all() == []
    assert uow.dealer_pricing.pricing == {}


def test_external_id_of_another_product_is_rejected() -> None:
    uow = FakeUnitOfWork()
    first = create_manual_product(uow, name="Ürün 1")
    second = create_manual_product(uow, name="Ürün 2")
    update_product(uow, second.id, name=second.name, external_id="SHARED")

    with pytest.raises(ValidationError, match="başka bir üründe kullanılıyor"):
        update_product(uow, first.id, name=first.name, external_id="SHARED")

    assert first.external_id is None

    # Başka ürünün alias'ı da çakışma sayılır.
    update_product(uow, second.id, name=second.name, external_id="SHARED-NEW")
    with pytest.raises(ValidationError, match="başka bir üründe kullanılıyor"):
        update_product(uow, first.id, name=first.name, external_id="SHARED")


def test_invalid_stock_and_floor_prices_are_rejected_without_writes() -> None:
    uow = FakeUnitOfWork()
    product = create_manual_product(
        uow,
        name="Ürün",
        regular_price=Decimal(100),
        physical_stock=3,
    )
    initial_prices = len(uow.products.get_price_history(product.id))
    initial_movements = len(uow.products.get_stock_movements(product.id))

    with pytest.raises(ValidationError, match="Fiziksel stok negatif olamaz"):
        update_product(
            uow,
            product.id,
            name=product.name,
            regular_price=Decimal(200),
            physical_stock=-2,
        )
    with pytest.raises(ValidationError, match="taban fiyatları negatif olamaz"):
        update_product(
            uow,
            product.id,
            name=product.name,
            regular_price=Decimal(200),
            dealer_pricing=DealerPricingInput(cash_floor_price=Decimal(-1)),
        )

    assert product.regular_price == Decimal(100)
    assert product.physical_stock == 3
    assert len(uow.products.get_price_history(product.id)) == initial_prices
    assert len(uow.products.get_stock_movements(product.id)) == initial_movements
    assert uow.dealer_pricing.get(product.id) is None


def test_duplicate_name_failure_leaves_prices_stock_and_dealer_untouched() -> None:
    uow = FakeUnitOfWork()
    product = create_manual_product(
        uow,
        name="Ürün 1",
        regular_price=Decimal(100),
        physical_stock=3,
    )
    create_manual_product(uow, name="Ürün 2")
    initial_prices = len(uow.products.get_price_history(product.id))
    initial_movements = len(uow.products.get_stock_movements(product.id))

    with pytest.raises(ProductAlreadyExistsError, match="adında bir ürün zaten mevcut"):
        update_product(
            uow,
            product.id,
            name="Ürün 2",
            regular_price=Decimal(200),
            physical_stock=10,
            dealer_pricing=DealerPricingInput(cash_floor_price=Decimal(90)),
        )

    assert product.name == "Ürün 1"
    assert product.regular_price == Decimal(100)
    assert product.physical_stock == 3
    assert len(uow.products.get_price_history(product.id)) == initial_prices
    assert len(uow.products.get_stock_movements(product.id)) == initial_movements
    assert uow.dealer_pricing.get(product.id) is None


def test_new_category_is_created_inside_the_edit_transaction() -> None:
    uow = FakeUnitOfWork()
    product = create_manual_product(uow, name="Ürün")

    update_product(
        uow,
        product.id,
        name=product.name,
        new_category_name="Klima",
    )

    category = uow.products.get_category_by_name("Klima")
    assert category is not None
    assert product.category_id == category.id
    assert uow.committed


def test_invalid_category_is_rejected_before_any_write() -> None:
    uow = FakeUnitOfWork()
    product = create_manual_product(
        uow,
        name="Ürün",
        regular_price=Decimal(100),
        physical_stock=2,
    )
    initial_prices = len(uow.products.get_price_history(product.id))
    initial_movements = len(uow.products.get_stock_movements(product.id))

    with pytest.raises(ValueError, match="kategori bulunamadı"):
        update_product(
            uow,
            product.id,
            name="Ürün V2",
            regular_price=Decimal(200),
            category_id=uuid.uuid4(),
            physical_stock=9,
        )

    assert product.name == "Ürün"
    assert product.regular_price == Decimal(100)
    assert product.physical_stock == 2
    assert len(uow.products.get_price_history(product.id)) == initial_prices
    assert len(uow.products.get_stock_movements(product.id)) == initial_movements
