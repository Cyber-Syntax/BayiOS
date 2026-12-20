from __future__ import annotations

import os
import threading
import uuid
from collections.abc import Iterator
from decimal import Decimal

import pytest
import sqlalchemy as sa
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from bayios.adapters.db.models.inventory import StockMovement
from bayios.adapters.db.models.offers import Offer, OfferItem
from bayios.adapters.db.models.products import Product
from bayios.adapters.db.models.reservations import (
    Reservation,
    ReservationItem,
    ReservationItemEvent,
)
from bayios.adapters.db.unit_of_work import SqlAlchemyUnitOfWork
from bayios.application.errors import NotFoundError
from bayios.application.offers import (
    OfferInput,
    OfferItemInput,
    create_offer,
    delete_offer,
    get_offer_detail,
    reserve_offer,
    sell_offer,
)
from bayios.application.products import update_product
from bayios.bootstrap import ApplicationSettings
from bayios.domain.offers import PaymentType
from bayios.main import create_app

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


def test_offer_extra_share_persists(
    session_factory: sessionmaker[Session],
) -> None:
    setup = session_factory()
    try:
        offer_id = _offer_with_item(setup)
    finally:
        setup.close()

    session = session_factory()
    try:
        offer = session.get(Offer, offer_id)
        assert offer is not None
        assert offer.extra_share_amount == Decimal("0.00")
        offer.extra_share_amount = Decimal("100.00")
        offer.extra_share_note = "Harici hakediş"
        session.commit()
    finally:
        session.close()

    check = session_factory()
    try:
        offer = check.get(Offer, offer_id)
        assert offer is not None
        assert offer.extra_share_amount == Decimal("100.00")
        assert offer.extra_share_note == "Harici hakediş"
    finally:
        check.close()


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


def test_selling_and_deleting_offer_preserves_stock_and_reservation_history(
    session_factory: sessionmaker[Session],
) -> None:
    setup = session_factory()
    try:
        offer_id = _offer_with_item(setup)
        item = setup.scalar(
            sa.select(OfferItem).where(OfferItem.offer_id == offer_id)
        )
        assert item is not None
        product_id = item.product_id
    finally:
        setup.close()

    uow = SqlAlchemyUnitOfWork(session_factory)
    reservation_id = sell_offer(uow, offer_id)
    delete_offer(uow, offer_id)
    with pytest.raises(NotFoundError):
        delete_offer(uow, offer_id)

    check = session_factory()
    try:
        product = check.get(Product, product_id)
        assert product is not None
        assert product.physical_stock == 5

        movements = check.scalars(
            sa.select(StockMovement)
            .where(StockMovement.product_id == product_id)
            .order_by(StockMovement.created_at, StockMovement.id)
        ).all()
        assert [movement.movement_type for movement in movements] == [
            "delivery_out",
            "return_in",
        ]
        assert [movement.quantity_delta for movement in movements] == [-2, 2]

        reservation = check.get(Reservation, reservation_id)
        assert reservation is not None
        line = check.scalar(
            sa.select(ReservationItem).where(
                ReservationItem.reservation_id == reservation_id
            )
        )
        assert line is not None
        assert line.delivered_quantity == 0
        assert line.cancelled_quantity == 2
        assert line.status == "cancelled"
        event_count = check.scalar(
            sa.select(sa.func.count())
            .select_from(ReservationItemEvent)
            .where(ReservationItemEvent.reservation_item_id == line.id)
        )
        assert event_count >= 3

        replacement = Offer(customer_name="Ayşe", payment_type="cash")
        check.add(replacement)
        check.flush()
        check.add(
            OfferItem(
                offer_id=replacement.id,
                product_id=product_id,
                product_name_snapshot="Buzdolabı",
                quantity=2,
                dealer_discount_percent=Decimal(10),
            )
        )
        check.commit()
        replacement_id = replacement.id
    finally:
        check.close()

    sell_offer(uow, replacement_id)

    check = session_factory()
    try:
        product = check.get(Product, product_id)
        assert product is not None
        assert product.physical_stock == 3
        movement_count = check.scalar(
            sa.select(sa.func.count())
            .select_from(StockMovement)
            .where(StockMovement.product_id == product_id)
        )
        assert movement_count == 3
    finally:
        check.close()


def test_saved_offer_keeps_product_price_and_cost_snapshots_after_product_edit(
    session_factory: sessionmaker[Session],
) -> None:
    product = Product(
        name="Snapshot Test Product",
        name_normalized="snapshot test product",
        regular_price=Decimal("1300.00"),
        website_discounted_price=Decimal("1200.00"),
        # Fictional test values, independent of database-derived data.
        cost_price=Decimal("900.00"),
        physical_stock=4,
    )
    with session_factory() as session:
        session.add(product)
        session.commit()
        product_id = product.id

    offer_id = create_offer(
        SqlAlchemyUnitOfWork(session_factory),
        OfferInput(
            customer_name="Snapshot Integration Customer",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(0),
            dealer_discount_cash_percent=Decimal(0),
            items=(
                OfferItemInput(
                    product_id=product_id,
                    quantity=1,
                    unit_price_cash=Decimal("1100.00"),
                ),
            ),
        ),
    )

    update_product(
        SqlAlchemyUnitOfWork(session_factory),
        product_id,
        name="Snapshot Test Product Updated",
        regular_price=Decimal("2300.00"),
        website_discounted_price=Decimal("2100.00"),
        cost_price=Decimal("1000.00"),
    )

    detail = get_offer_detail(SqlAlchemyUnitOfWork(session_factory), offer_id)
    assert detail is not None
    assert detail.offer.selected_total == Decimal("1100.00")
    assert detail.items[0].product_name_snapshot == "Snapshot Test Product"
    assert detail.items[0].regular_price_snapshot == Decimal("1300.00")
    assert detail.items[0].website_price_snapshot == Decimal("1200.00")
    assert detail.items[0].cost_price_snapshot == Decimal("900.00")
    assert detail.items[0].unit_price_cash == Decimal("1100.00")

    settings = ApplicationSettings(database_url=TEST_DATABASE_URL)
    with TestClient(create_app(settings)) as client:
        offer_page = client.get(f"/offers/{offer_id}")
        dashboard = client.get("/")

    assert offer_page.status_code == 200
    assert "Snapshot Integration Customer" in offer_page.text
    assert dashboard.status_code == 200
    assert "Snapshot Integration Customer" in dashboard.text
