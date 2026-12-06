from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import sqlalchemy as sa
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from bayios.adapters.db.models.inventory import StockMovement
from bayios.adapters.db.models.products import Product
from bayios.adapters.db.models.reservations import (
    Reservation,
    ReservationItem,
    ReservationItemEvent,
    ReservationReminder,
    ReservationSetting,
)
from bayios.adapters.db.repositories.reservations import (
    SqlAlchemyReservationRepository,
)
from bayios.adapters.db.unit_of_work import SqlAlchemyUnitOfWork
from bayios.application.reservations import (
    NewReservationItem,
    ReturnReservationItem,
    create_reservation,
    deliver_item,
    return_reservation_items,
)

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


@pytest.fixture
def session(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    session = session_factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def _product(name: str, stock: int = 5) -> Product:
    return Product(
        name=name,
        name_normalized=name.lower(),
        regular_price=Decimal("100.00"),
        physical_stock=stock,
    )


def _reservation(items: list[tuple[uuid.UUID, str, int]]) -> tuple[Reservation, list[ReservationItem]]:
    now = datetime.now(UTC)
    reservation = Reservation(
        customer_name="Test Müşteri",
        reservation_date=now,
        reminder_due_at=now + timedelta(days=395),
        reminder_status="pending",
    )
    lines = [
        ReservationItem(
            reservation_id=reservation.id,
            product_id=product_id,
            product_name_snapshot=name,
            quantity=quantity,
            status="reserved",
        )
        for product_id, name, quantity in items
    ]
    return reservation, lines


def _persist(
    session: Session, reservation: Reservation, lines: list[ReservationItem]
) -> SqlAlchemyReservationRepository:
    repository = SqlAlchemyReservationRepository(session)
    session.add(reservation)
    session.flush()  # assign reservation.id (uuid_pk default) before linking lines
    for line in lines:
        if line.reservation_id is None:
            line.reservation_id = reservation.id
    repository.add_items(lines)
    session.commit()
    return repository


def test_migrations_apply_and_open_quantity_aggregates(session: Session) -> None:
    first = _product("07325 A")
    second = _product("09325 A")
    session.add_all([first, second])
    session.flush()

    reservation, lines = _reservation(
        [(first.id, first.name, 2), (second.id, second.name, 3)]
    )
    lines[0].delivered_quantity = 1
    repository = _persist(session, reservation, lines)

    totals = repository.open_quantity_by_product([first.id, second.id])

    assert totals == {first.id: 1, second.id: 3}
    assert repository.open_product_ids([first.id, second.id]) == {first.id, second.id}
    session.delete(first)
    session.commit()


def test_hard_deleted_product_keeps_closed_line_snapshot(session: Session) -> None:
    product = _product("09470 HP")
    session.add(product)
    session.flush()

    reservation, lines = _reservation([(product.id, product.name, 1)])
    lines[0].delivered_quantity = 1
    lines[0].status = "delivered"
    repository = _persist(session, reservation, lines)
    assert repository.open_product_ids([product.id]) == set()

    session.delete(product)
    session.commit()

    stored = session.get(ReservationItem, lines[0].id)
    assert stored is not None
    # expire_on_commit=False keeps the stale FK in the identity map; re-read the
    # ON DELETE SET NULL the database applied to the product_id column.
    session.refresh(stored)
    assert stored.product_id is None
    assert stored.product_name_snapshot == "09470 HP"


def test_delete_cascades_items_events_and_reminders(session: Session) -> None:
    product = _product("Delete Cascade")
    session.add(product)
    session.flush()
    reservation, lines = _reservation([(product.id, product.name, 2)])
    repository = _persist(session, reservation, lines)
    session.add(
        ReservationItemEvent(
            reservation_item_id=lines[0].id,
            old_status=None,
            new_status="reserved",
            note="created",
        )
    )
    session.add(
        ReservationReminder(
            reservation_id=reservation.id,
            previous_due_at=reservation.reminder_due_at,
            new_due_at=reservation.reminder_due_at,
        )
    )
    session.commit()
    reservation_id = reservation.id
    item_id = lines[0].id

    repository.delete(reservation)
    session.commit()

    assert session.get(Reservation, reservation_id) is None
    assert session.get(ReservationItem, item_id) is None
    assert (
        session.scalar(
            sa.select(sa.func.count())
            .select_from(ReservationItemEvent)
            .where(ReservationItemEvent.reservation_item_id == item_id)
        )
        == 0
    )
    assert (
        session.scalar(
            sa.select(sa.func.count())
            .select_from(ReservationReminder)
            .where(ReservationReminder.reservation_id == reservation_id)
        )
        == 0
    )


def test_delete_item_removes_its_events_from_session(session: Session) -> None:
    product = _product("Delete Line")
    session.add(product)
    session.flush()
    reservation, lines = _reservation([(product.id, product.name, 1)])
    repository = _persist(session, reservation, lines)
    event = ReservationItemEvent(
        reservation_item_id=lines[0].id,
        old_status=None,
        new_status="reserved",
        note="created",
    )
    session.add(event)
    session.commit()
    item_id = lines[0].id
    event_id = event.id

    repository.delete_item(lines[0])
    session.commit()

    assert session.get(ReservationItem, item_id) is None
    assert session.get(ReservationItemEvent, event_id) is None
    assert (
        session.scalar(
            sa.select(sa.func.count())
            .select_from(ReservationItemEvent)
            .where(ReservationItemEvent.reservation_item_id == item_id)
        )
        == 0
    )


def test_reservation_settings_singleton_round_trip(session: Session) -> None:
    repository = SqlAlchemyReservationRepository(session)
    assert repository.get_setting() is None

    setting = ReservationSetting(
        setting_key="default",
        reminder_months=12,
    )
    repository.add_setting(setting)
    session.commit()

    stored = repository.get_setting()
    assert stored is not None
    assert stored.reminder_months == 12

    locked = repository.get_setting_for_update()
    assert locked is not None
    locked.reminder_months = 6
    session.commit()

    assert repository.get_setting().reminder_months == 6


def test_duplicate_delivery_idempotency_key_is_rejected(session: Session) -> None:
    product = _product("09605")
    session.add(product)
    session.flush()

    reservation, lines = _reservation([(product.id, product.name, 2)])
    _persist(session, reservation, lines)

    key = f"reservation_delivery:{lines[0].id}:{uuid.uuid4()}"
    session.add(
        StockMovement(
            product_id=product.id,
            movement_type="delivery_out",
            quantity_delta=-1,
            quantity_before=5,
            quantity_after=4,
            reference_type="reservation_item",
            reference_id=lines[0].id,
            idempotency_key=key,
        )
    )
    session.commit()

    session.add(
        StockMovement(
            product_id=product.id,
            movement_type="delivery_out",
            quantity_delta=-1,
            quantity_before=4,
            quantity_after=3,
            reference_type="reservation_item",
            reference_id=lines[0].id,
            idempotency_key=key,
        )
    )
    with pytest.raises(sa.exc.IntegrityError):
        session.commit()
    session.rollback()


def test_reservation_delivery_and_return_update_product_stock_once(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as setup:
        product = _product("Reservation Stock Integration", stock=5)
        setup.add(product)
        setup.commit()
        product_id = product.id

    reservation = create_reservation(
        SqlAlchemyUnitOfWork(session_factory),
        "Stock Integration Customer",
        [NewReservationItem(product_id=product_id, quantity=2)],
    )
    item_id = reservation.items[0].id
    assert reservation.summary.open_quantity == 2

    with session_factory() as session:
        product = session.get(Product, product_id)
        assert product is not None
        assert product.physical_stock == 5
        assert session.scalar(
            sa.select(sa.func.count())
            .select_from(StockMovement)
            .where(StockMovement.product_id == product_id)
        ) == 0

    deliver_item(
        SqlAlchemyUnitOfWork(session_factory),
        item_id,
        1,
        idempotency_key="reservation-stock-delivery",
    )
    deliver_item(
        SqlAlchemyUnitOfWork(session_factory),
        item_id,
        1,
        idempotency_key="reservation-stock-delivery",
    )
    with session_factory() as session:
        product = session.get(Product, product_id)
        assert product is not None
        assert product.physical_stock == 4
        assert session.scalar(
            sa.select(sa.func.count())
            .select_from(StockMovement)
            .where(StockMovement.product_id == product_id)
        ) == 1

    return_reservation_items(
        SqlAlchemyUnitOfWork(session_factory),
        reservation.id,
        [ReturnReservationItem(item_id=item_id, quantity=1)],
        idempotency_prefix="reservation-stock-return",
    )
    return_reservation_items(
        SqlAlchemyUnitOfWork(session_factory),
        reservation.id,
        [ReturnReservationItem(item_id=item_id, quantity=1)],
        idempotency_prefix="reservation-stock-return",
    )

    with session_factory() as session:
        product = session.get(Product, product_id)
        line = session.get(ReservationItem, item_id)
        assert product is not None
        assert line is not None
        assert product.physical_stock == 5
        assert line.delivered_quantity == 0
        assert line.status == "reserved"

        movements = session.scalars(
            sa.select(StockMovement).where(
                StockMovement.product_id == product_id
            )
        ).all()
        assert len(movements) == 2
        assert {
            movement.movement_type: movement.quantity_delta
            for movement in movements
        } == {"delivery_out": -1, "return_in": 1}
