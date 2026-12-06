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
from bayios.adapters.db.models.offers import Offer
from bayios.adapters.db.models.products import Product
from bayios.adapters.db.models.reservations import Reservation, ReservationItem
from bayios.adapters.db.unit_of_work import SqlAlchemyUnitOfWork
from bayios.application.inventory import get_stock_overview
from bayios.application.offers import list_offers
from bayios.application.products import search_products
from bayios.application.reservations import list_reservations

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


@pytest.fixture(autouse=True)
def _clean_tables(session_factory: sessionmaker[Session]) -> None:
    engine = session_factory.kw["bind"]
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "TRUNCATE TABLE products, reservations, offers, "
                "reservation_items, offer_items RESTART IDENTITY CASCADE"
            )
        )


def _add_product(
    session_factory: sessionmaker[Session],
    name: str,
    stock: int,
    price_changed_at: datetime | None,
) -> uuid.UUID:
    session = session_factory()
    try:
        product = Product(
            name=name,
            name_normalized=name.lower(),
            regular_price=Decimal("100.00"),
            physical_stock=stock,
            last_price_changed_at=price_changed_at,
        )
        session.add(product)
        session.commit()
        return product.id
    finally:
        session.close()


def _add_reservation(
    session_factory: sessionmaker[Session],
    name: str,
    reservation_date: datetime,
    *,
    product_id: uuid.UUID | None = None,
    quantity: int = 0,
) -> uuid.UUID:
    session = session_factory()
    try:
        reservation = Reservation(
            customer_name=name,
            reservation_date=reservation_date,
            reminder_due_at=reservation_date,
            reminder_status="pending",
        )
        session.add(reservation)
        session.flush()
        if product_id is not None and quantity > 0:
            session.add(
                ReservationItem(
                    reservation_id=reservation.id,
                    product_id=product_id,
                    product_name_snapshot=name,
                    quantity=quantity,
                    delivered_quantity=0,
                    cancelled_quantity=0,
                    status="reserved",
                )
            )
        session.commit()
        return reservation.id
    finally:
        session.close()


def _add_offer(
    session_factory: sessionmaker[Session], name: str, created_at: datetime
) -> uuid.UUID:
    session = session_factory()
    try:
        offer = Offer(customer_name=name, created_at=created_at)
        session.add(offer)
        session.commit()
        return offer.id
    finally:
        session.close()


def test_product_sql_filters_and_sort(session_factory: sessionmaker[Session]) -> None:
    now = datetime.now(UTC)
    recent = _add_product(session_factory, "Yeni Fiyat", 5, now - timedelta(days=1))
    old = _add_product(session_factory, "Orta Fiyat", 0, now - timedelta(days=20))
    never = _add_product(session_factory, "Fiyatsız", -2, None)

    uow = SqlAlchemyUnitOfWork(session_factory)
    in_stock, total = search_products(uow, stock_status="in_stock", limit=10)
    assert total == 1
    assert [product.id for product in in_stock] == [recent]

    out_of_stock, total = search_products(uow, stock_status="out_of_stock", limit=10)
    assert total == 1
    assert [product.id for product in out_of_stock] == [old]

    negative, _ = search_products(uow, stock_status="negative", limit=10)
    assert [product.id for product in negative] == [never]

    week, total = search_products(
        uow, price_changed_since=now - timedelta(days=7), limit=10
    )
    assert total == 1
    assert [product.id for product in week] == [recent]

    ordered, total = search_products(uow, sort="price_changed_desc", limit=10)
    assert total == 3
    assert [product.id for product in ordered] == [recent, old, never]

    ascending, _ = search_products(uow, sort="price_changed_asc", limit=10)
    assert [product.id for product in ascending] == [old, recent, never]


def test_stock_reservation_filter_stays_in_sql(
    session_factory: sessionmaker[Session],
) -> None:
    now = datetime.now(UTC)
    reserved = _add_product(session_factory, "Rezerve Ürün", 5, None)
    free = _add_product(session_factory, "Serbest Ürün", 4, None)
    _add_reservation(
        session_factory,
        "Rezervasyon Müşterisi",
        now,
        product_id=reserved,
        quantity=2,
    )

    uow = SqlAlchemyUnitOfWork(session_factory)
    rows, total = get_stock_overview(uow, reservation_status="has")
    assert total == 1
    assert [row.product.id for row in rows] == [reserved]

    rows, total = get_stock_overview(uow, reservation_status="none")
    assert total == 1
    assert [row.product.id for row in rows] == [free]

    rows, total = get_stock_overview(uow, stock_status="in_stock", limit=1)
    assert total == 2
    assert len(rows) == 1


def test_offer_created_at_filter(session_factory: sessionmaker[Session]) -> None:
    now = datetime.now(UTC)
    _add_offer(session_factory, "Bugün Teklif", now)
    _add_offer(session_factory, "Haftalık Teklif", now - timedelta(days=5))
    _add_offer(session_factory, "Eski Teklif", now - timedelta(days=40))

    uow = SqlAlchemyUnitOfWork(session_factory)
    offers, total = list_offers(
        uow,
        created_from=now - timedelta(days=7),
        limit=10,
    )
    assert total == 2
    assert {offer.customer_name for offer in offers} == {
        "Bugün Teklif",
        "Haftalık Teklif",
    }


def test_reservation_date_filter(session_factory: sessionmaker[Session]) -> None:
    now = datetime.now(UTC)
    _add_reservation(session_factory, "Bugün Rezervasyon", now)
    _add_reservation(session_factory, "Haftalık Rezervasyon", now - timedelta(days=5))
    _add_reservation(session_factory, "Eski Rezervasyon", now - timedelta(days=40))

    uow = SqlAlchemyUnitOfWork(session_factory)
    rows, total = list_reservations(
        uow,
        date_from=now - timedelta(days=7),
        limit=10,
    )
    assert total == 2
    assert {row.customer_name for row in rows} == {
        "Bugün Rezervasyon",
        "Haftalık Rezervasyon",
    }
