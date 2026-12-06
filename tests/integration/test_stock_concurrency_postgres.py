from __future__ import annotations

import os
import threading
import uuid
from collections.abc import Iterator
from decimal import Decimal

import pytest
import sqlalchemy as sa
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from bayios.adapters.db.models.inventory import StockMovement
from bayios.adapters.db.models.products import Product
from bayios.adapters.db.unit_of_work import SqlAlchemyUnitOfWork
from bayios.application.products import adjust_product_stock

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


def _product(session: Session) -> uuid.UUID:
    product = Product(
        name="Buzdolabı",
        name_normalized="buzdolabi",
        regular_price=Decimal("50000.00"),
        physical_stock=0,
    )
    session.add(product)
    session.commit()
    return product.id


def test_adjust_product_stock_no_lost_update_under_concurrency(
    session_factory: sessionmaker[Session],
) -> None:
    setup = session_factory()
    try:
        product_id = _product(setup)
    finally:
        setup.close()

    results: dict[str, object] = {}
    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    def worker(name: str, target: int) -> None:
        try:
            uow = SqlAlchemyUnitOfWork(session_factory)
            barrier.wait()
            results[name] = adjust_product_stock(uow, product_id, target)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [
        threading.Thread(target=worker, args=(name, target))
        for name, target in (("a", 10), ("b", 20))
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert not errors, errors

    check = session_factory()
    try:
        movements = check.scalars(
            sa.select(StockMovement).where(
                StockMovement.product_id == product_id
            )
        ).all()
        assert len(movements) == 2

        # A lost update would produce two movements both with quantity_before=0.
        # The lock must serialize them into a 0 -> X -> Y chain instead.
        from_zero = [m for m in movements if m.quantity_before == 0]
        assert len(from_zero) == 1
        first = from_zero[0]
        second = next(m for m in movements if m is not first)
        assert second.quantity_before == first.quantity_after

        product = check.get(Product, product_id)
        assert product is not None
        assert product.physical_stock == second.quantity_after
    finally:
        check.close()
