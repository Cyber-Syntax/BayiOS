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
from bayios.adapters.db.models.offers import Offer, OfferItem
from bayios.adapters.db.models.products import Product
from bayios.adapters.db.models.reservations import Reservation, ReservationItem
from bayios.adapters.db.unit_of_work import SqlAlchemyUnitOfWork
from bayios.application.offers import reserve_offer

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


def _offer_with_item(session: Session) -> uuid.UUID:
    product = Product(
        name="Buzdolabı",
        name_normalized="buzdolabi",
        regular_price=Decimal("50000.00"),
        physical_stock=5,
    )
    session.add(product)
    session.flush()

    offer = Offer(customer_name="Ayşe", payment_type="cash")
    session.add(offer)
    session.flush()

    item = OfferItem(
        offer_id=offer.id,
        product_id=product.id,
        product_name_snapshot=product.name,
        quantity=2,
        dealer_discount_percent=Decimal(10),
    )
    session.add(item)
    session.commit()
    return offer.id


def test_reserve_offer_is_atomic_under_concurrency(
    session_factory: sessionmaker[Session],
) -> None:
    setup = session_factory()
    try:
        offer_id = _offer_with_item(setup)
    finally:
        setup.close()

    results: dict[str, uuid.UUID] = {}
    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    def worker(name: str) -> None:
        try:
            uow = SqlAlchemyUnitOfWork(session_factory)
            barrier.wait()
            results[name] = reserve_offer(uow, offer_id)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [
        threading.Thread(target=worker, args=(name,)) for name in ("a", "b")
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert not errors, errors
    assert results["a"] == results["b"]

    check = session_factory()
    try:
        reservation_count = check.scalar(
            sa.select(sa.func.count()).select_from(Reservation)
        )
        assert reservation_count == 1

        offer = check.get(Offer, offer_id)
        assert offer is not None
        assert offer.converted_reservation_id == results["a"]

        items = check.scalars(
            sa.select(ReservationItem).where(
                ReservationItem.reservation_id == results["a"]
            )
        ).all()
        assert len(items) == 1
    finally:
        check.close()
