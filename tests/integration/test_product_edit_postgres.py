from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal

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
