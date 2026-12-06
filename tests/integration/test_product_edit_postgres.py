from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from threading import Barrier

import pytest
import sqlalchemy as sa
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from bayios.adapters.db.models.campaigns import DealerPricing, DealerPricingHistory
from bayios.adapters.db.models.inventory import StockMovement
from bayios.adapters.db.models.products import (
    Product,
    ProductExternalIdHistory,
    ProductPriceHistory,
)
from bayios.adapters.db.repositories.products import SqlAlchemyProductRepository
from bayios.adapters.db.unit_of_work import SqlAlchemyUnitOfWork
from bayios.application.errors import ConflictError
from bayios.application.products import DealerPricingInput, update_product

TEST_DATABASE_URL = os.environ.get("BAYIOS_TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason=(
        "BAYIOS_TEST_DATABASE_URL is not set; integration tests need a real "
        "PostgreSQL (SQLite fallback is not supported)"
    ),
)


@pytest.fixture(scope="module")
def session_factory() -> Iterator[sessionmaker[Session]]:
    assert TEST_DATABASE_URL is not None
    engine = create_engine(TEST_DATABASE_URL, future=True)
    with engine.begin() as connection:
        connection.execute(sa.text("DROP SCHEMA public CASCADE"))
        connection.execute(sa.text("CREATE SCHEMA public"))

    os.environ["DATABASE_URL"] = TEST_DATABASE_URL
    command.upgrade(Config("alembic.ini"), "head")

    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


def _add_product(session_factory: sessionmaker[Session], stock: int = 5) -> uuid.UUID:
    session = session_factory()
    try:
        product = Product(
            name="Düzenleme Ürünü",
            name_normalized="düzenleme ürünü",
            regular_price=Decimal("100.00"),
            physical_stock=stock,
        )
        session.add(product)
        session.commit()
        return product.id
    finally:
        session.close()


def test_price_history_orders_by_recorded_at_not_changed_at(
    session_factory: sessionmaker[Session],
) -> None:
    product_id = _add_product(session_factory)
    session = session_factory()
    try:
        session.add_all(
            [
                ProductPriceHistory(
                    id=uuid.UUID(int=3),
                    product_id=product_id,
                    field_name="regular_price",
                    old_value=Decimal("100.00"),
                    new_value=Decimal("90.00"),
                    source="manual",
                    changed_at=datetime(2026, 12, 4, 18, 1, tzinfo=UTC),
                    recorded_at=datetime(2026, 12, 4, 18, 1, tzinfo=UTC),
                ),
                ProductPriceHistory(
                    id=uuid.UUID(int=1),
                    product_id=product_id,
                    field_name="regular_price",
                    old_value=Decimal("90.00"),
                    new_value=Decimal("80.00"),
                    source="scraper_import",
                    changed_at=datetime(2026, 12, 1, 14, 42, tzinfo=UTC),
                    recorded_at=datetime(2026, 12, 4, 18, 3, tzinfo=UTC),
                ),
                ProductPriceHistory(
                    id=uuid.UUID(int=2),
                    product_id=product_id,
                    field_name="regular_price",
                    old_value=Decimal("80.00"),
                    new_value=Decimal("70.00"),
                    source="other",
                    changed_at=datetime(2026, 12, 1, 14, 42, tzinfo=UTC),
                    recorded_at=datetime(2026, 12, 4, 18, 3, tzinfo=UTC),
                ),
            ]
        )
        session.commit()

        rows = SqlAlchemyProductRepository(session).get_price_history(product_id)

        # The import was applied last even though its effective date is older.
        assert [row.source for row in rows] == ["scraper_import", "other", "manual"]
        assert rows[0].changed_at == datetime(
            2026, 12, 1, 14, 42, tzinfo=UTC
        )
    finally:
        session.close()


def _count(
    session_factory: sessionmaker[Session], model: type[sa.orm.DeclarativeBase], **filters: object
) -> int:
    session = session_factory()
    try:
        stmt = sa.select(sa.func.count()).select_from(model)
        for column, value in filters.items():
            stmt = stmt.where(getattr(model, column) == value)
        return session.scalar(stmt) or 0
    finally:
        session.close()


def test_full_edit_persists_all_sections_in_one_transaction(
    session_factory: sessionmaker[Session],
) -> None:
    product_id = _add_product(session_factory)
    uow = SqlAlchemyUnitOfWork(session_factory)

    update_product(
        uow,
        product_id,
        name="Düzenleme Ürünü V2",
        regular_price=Decimal("200.00"),
        website_discounted_price=Decimal("180.00"),
        cost_price=Decimal("150.00"),
        external_id="SCRAPER-1",
        dealer_pricing=DealerPricingInput(
            cash_floor_price=Decimal("170.00"),
            card_floor_price=Decimal("175.00"),
            note="Test bayi fiyatı",
        ),
        physical_stock=9,
    )

    session = session_factory()
    try:
        product = session.get(Product, product_id)
        assert product is not None
        assert product.name == "Düzenleme Ürünü V2"
        assert product.regular_price == Decimal("200.00")
        assert product.website_discounted_price == Decimal("180.00")
        assert product.cost_price == Decimal("150.00")
        assert product.external_id == "SCRAPER-1"
        assert product.physical_stock == 9

        pricing = session.scalar(
            sa.select(DealerPricing).where(DealerPricing.product_id == product_id)
        )
        assert pricing is not None
        assert pricing.cash_floor_price == Decimal("170.00")
        assert pricing.card_floor_price == Decimal("175.00")
        assert pricing.note == "Test bayi fiyatı"

        assert _count(session_factory, ProductPriceHistory, product_id=product_id) == 3
        assert _count(session_factory, DealerPricingHistory, product_id=product_id) == 1
        movement = session.scalar(
            sa.select(StockMovement).where(StockMovement.product_id == product_id)
        )
        assert movement is not None
        assert movement.movement_type == "manual_adjustment"
        assert movement.quantity_delta == 4
        assert (movement.quantity_before, movement.quantity_after) == (5, 9)
    finally:
        session.close()


def test_failure_after_writes_rolls_back_every_section(
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    product_id = _add_product(session_factory)
    uow = SqlAlchemyUnitOfWork(session_factory)

    def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("stock movement insert failed")

    monkeypatch.setattr(SqlAlchemyProductRepository, "add_stock_movement", boom)

    with pytest.raises(RuntimeError, match="stock movement insert failed"):
        update_product(
            uow,
            product_id,
            name="Bozuk Düzenleme",
            regular_price=Decimal("999.00"),
            external_id="SCRAPER-FAIL",
            dealer_pricing=DealerPricingInput(
                cash_floor_price=Decimal("900.00"),
                card_floor_price=Decimal("910.00"),
            ),
            physical_stock=42,
        )

    monkeypatch.undo()

    session = session_factory()
    try:
        product = session.get(Product, product_id)
        assert product is not None
        assert product.name == "Düzenleme Ürünü"
        assert product.regular_price == Decimal("100.00")
        assert product.external_id is None
        assert product.physical_stock == 5
        assert _count(session_factory, ProductPriceHistory, product_id=product_id) == 0
        assert _count(session_factory, DealerPricing, product_id=product_id) == 0
        assert _count(session_factory, DealerPricingHistory, product_id=product_id) == 0
        assert (
            _count(session_factory, ProductExternalIdHistory, product_id=product_id) == 0
        )
        assert _count(session_factory, StockMovement, product_id=product_id) == 0
    finally:
        session.close()


def test_external_id_alias_roundtrip_keeps_alias_table_unique(
    session_factory: sessionmaker[Session],
) -> None:
    product_id = _add_product(session_factory)
    uow = SqlAlchemyUnitOfWork(session_factory)

    update_product(uow, product_id, name="Düzenleme Ürünü", external_id="OLD-1")
    update_product(uow, product_id, name="Düzenleme Ürünü", external_id="NEW-1")
    # Re-adopting the old id must delete its alias before the new alias is added.
    update_product(uow, product_id, name="Düzenleme Ürünü", external_id="OLD-1")
    update_product(uow, product_id, name="Düzenleme Ürünü", external_id="")

    session = session_factory()
    try:
        product = session.get(Product, product_id)
        assert product is not None
        assert product.external_id is None
        aliases = set(
            session.scalars(
                sa.select(ProductExternalIdHistory.external_id).where(
                    ProductExternalIdHistory.product_id == product_id
                )
            ).all()
        )
        assert aliases == {"NEW-1", "OLD-1"}
    finally:
        session.close()


def test_concurrent_stale_product_edits_allow_only_one_update(
    session_factory: sessionmaker[Session],
) -> None:
    product_id = _add_product(session_factory)
    session = session_factory()
    try:
        product = session.get(Product, product_id)
        assert product is not None
        product.updated_at = datetime(2000, 1, 1, tzinfo=UTC)
        session.commit()
        original_name = product.name
        original_price = product.regular_price
        version = product.updated_at.isoformat()
    finally:
        session.close()

    start = Barrier(2)

    def update_as(
        name: str, price: Decimal
    ) -> tuple[str, str]:
        start.wait()
        try:
            update_product(
                SqlAlchemyUnitOfWork(session_factory),
                product_id,
                name=name,
                regular_price=price,
                expected_updated_at=version,
            )
        except ConflictError:
            return ("conflict", name)
        return ("updated", name)

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(
            executor.map(
                lambda values: update_as(*values),
                (
                    ("Edit A", original_price),
                    (original_name, Decimal("200.00")),
                ),
            )
        )

    assert sorted(result for result, _ in outcomes) == ["conflict", "updated"]
    winner = next(name for result, name in outcomes if result == "updated")

    session = session_factory()
    try:
        product = session.get(Product, product_id)
        assert product is not None
        if winner == "Edit A":
            assert product.name == "Edit A"
            assert product.regular_price == original_price
        else:
            assert product.name == original_name
            assert product.regular_price == Decimal("200.00")
    finally:
        session.close()


def test_concurrent_dealer_pricing_only_edits_use_pricing_version(
    session_factory: sessionmaker[Session],
) -> None:
    product_id = _add_product(session_factory)
    session = session_factory()
    try:
        product = session.get(Product, product_id)
        assert product is not None
        product.updated_at = datetime(2000, 1, 1, tzinfo=UTC)
        session.commit()
        product_version = product.updated_at.isoformat()
        original_name = product.name
        original_price = product.regular_price
    finally:
        session.close()

    start = Barrier(2)
    attempted_prices = (
        (Decimal("170.00"), Decimal("180.00")),
        (Decimal("190.00"), Decimal("200.00")),
    )

    def update_as(
        prices: tuple[Decimal, Decimal],
    ) -> tuple[str, tuple[Decimal, Decimal]]:
        start.wait()
        try:
            update_product(
                SqlAlchemyUnitOfWork(session_factory),
                product_id,
                name=original_name,
                regular_price=original_price,
                dealer_pricing=DealerPricingInput(
                    cash_floor_price=prices[0],
                    card_floor_price=prices[1],
                ),
                expected_updated_at=product_version,
                expected_dealer_pricing_updated_at="none",
            )
        except ConflictError:
            return ("conflict", prices)
        return ("updated", prices)

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(update_as, attempted_prices))

    assert sorted(result for result, _ in outcomes) == ["conflict", "updated"]
    winning_prices = next(prices for result, prices in outcomes if result == "updated")

    session = session_factory()
    try:
        product = session.get(Product, product_id)
        assert product is not None
        assert product.updated_at.isoformat() == product_version
        pricing = session.scalar(
            sa.select(DealerPricing).where(DealerPricing.product_id == product_id)
        )
        assert pricing is not None
        assert pricing.cash_floor_price == winning_prices[0]
        assert pricing.card_floor_price == winning_prices[1]
        assert _count(session_factory, DealerPricingHistory, product_id=product_id) == 1
    finally:
        session.close()
