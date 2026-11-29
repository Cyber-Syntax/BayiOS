from __future__ import annotations

import io
import os
from collections.abc import Iterator
from decimal import Decimal

import pytest
import sqlalchemy as sa
from alembic.config import Config
from openpyxl import Workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from bayios.adapters.db.models.imports import DataImportBatch
from bayios.adapters.db.models.offers import Offer
from bayios.adapters.db.models.products import Product
from bayios.adapters.db.models.reservations import Reservation
from bayios.adapters.db.unit_of_work import SqlAlchemyUnitOfWork
from bayios.application.imports import offers as offers_imports
from bayios.application.imports import reservations as reservations_imports
from bayios.domain.products import ActorContext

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


def _product(session: Session, name: str, name_normalized: str) -> None:
    product = Product(
        name=name,
        name_normalized=name_normalized,
        regular_price=Decimal("50000.00"),
        physical_stock=1,
    )
    session.add(product)
    session.commit()


def _flat_reservation_workbook(rows: list[list[object]]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Rezervasyonlar"
    sheet.append(
        [
            "Rezervasyon Anahtarı",
            "Müşteri Adı",
            "Rezervasyon Tarihi",
            "Hatırlatma Tarihi",
            "Ürün Adı",
            "Miktar",
        ]
    )
    for row in rows:
        sheet.append(row)
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def test_reservation_import_is_atomic_under_failure(
    session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    setup = session_factory()
    try:
        _product(setup, "Rezervasyon Test", "rezervasyon test")
    finally:
        setup.close()

    source = _flat_reservation_workbook(
        [
            ["MUS-1", "Mehmet", "10.11.2026", "10.12.2027", "Rezervasyon Test", 1],
            ["MUS-2", "Ayşe", "10.11.2026", "10.12.2027", "Rezervasyon Test", 1],
        ]
    )

    real = reservations_imports._create_reservation_in_uow
    calls = {"n": 0}

    def boom(uow, *, customer_name, items, reservation_date=None, note=None, actor=None):
        calls["n"] += 1
        if calls["n"] >= 2:
            raise RuntimeError("forced mid-import failure")
        return real(
            uow,
            customer_name=customer_name,
            items=items,
            reservation_date=reservation_date,
            note=note,
            actor=actor,
        )

    monkeypatch.setattr(reservations_imports, "_create_reservation_in_uow", boom)

    uow = SqlAlchemyUnitOfWork(session_factory)
    with pytest.raises(RuntimeError):
        reservations_imports.commit_reservation_import(
            uow,
            file_name="rezervasyon.xlsx",
            file_type="xlsx",
            source=source,
            decisions={},
            actor=ActorContext(),
            commit_token="atomicity-reservations",
        )

    check = session_factory()
    try:
        assert check.scalar(sa.select(sa.func.count()).select_from(Reservation)) == 0
        assert check.scalar(sa.select(sa.func.count()).select_from(DataImportBatch)) == 0
    finally:
        check.close()


def _flat_offer_workbook(rows: list[list[object]]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Teklifler"
    sheet.append(
        ["Teklif Anahtarı", "Müşteri Adı", "Ödeme Türü", "Ürün Adı", "Miktar"]
    )
    for row in rows:
        sheet.append(row)
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def test_offer_import_is_atomic_under_failure(
    session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    setup = session_factory()
    try:
        _product(setup, "Teklif Test", "teklif test")
    finally:
        setup.close()

    source = _flat_offer_workbook(
        [
            ["OF-1", "Mehmet", "Nakit", "Teklif Test", 1],
            ["OF-2", "Ayşe", "Nakit", "Teklif Test", 1],
        ]
    )

    real = offers_imports._create_offer_in_uow
    calls = {"n": 0}

    def boom(uow, data, actor=None):
        calls["n"] += 1
        if calls["n"] >= 2:
            raise RuntimeError("forced mid-import failure")
        return real(uow, data, actor)

    monkeypatch.setattr(offers_imports, "_create_offer_in_uow", boom)

    uow = SqlAlchemyUnitOfWork(session_factory)
    with pytest.raises(RuntimeError):
        offers_imports.commit_offer_import(
            uow,
            file_name="teklifler.xlsx",
            file_type="xlsx",
            source=source,
            decisions={},
            actor=ActorContext(),
            commit_token="atomicity-offers",
        )

    check = session_factory()
    try:
        assert check.scalar(sa.select(sa.func.count()).select_from(Offer)) == 0
        assert check.scalar(sa.select(sa.func.count()).select_from(DataImportBatch)) == 0
    finally:
        check.close()
