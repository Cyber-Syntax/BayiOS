from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from decimal import Decimal

import pytest
import sqlalchemy as sa
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from bayios.adapters.db.models.products import Product, ProductImportBatch
from bayios.adapters.db.unit_of_work import SqlAlchemyUnitOfWork
from bayios.application.errors import ImportFormatError
from bayios.application.imports import commit_product_import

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


def test_commit_rejects_when_product_changed_after_preview(
    session_factory: sessionmaker[Session],
) -> None:
    token = uuid.uuid4().hex

    setup = session_factory()
    try:
        product = Product(
            name="STALE",
            name_normalized="stale",
            regular_price=Decimal("1000.00"),
            physical_stock=5,
        )
        setup.add(product)
        setup.commit()
        product_id = product.id

        updated_at = setup.scalar(
            sa.select(Product.updated_at).where(Product.id == product_id)
        )
        assert updated_at is not None

        preview_batch = ProductImportBatch(
            file_name="stale.csv",
            file_type="csv",
            source_checksum=token,
            status="previewed",
            row_count=1,
            preview_snapshot={str(product_id): updated_at.isoformat()},
        )
        setup.add(preview_batch)
        setup.commit()
    finally:
        setup.close()

    # A concurrent edit after the operator approved the preview bumps
    # updated_at via the onupdate=now() trigger.
    edit = session_factory()
    try:
        current = edit.get(Product, product_id)
        assert current is not None
        current.physical_stock = 99
        current.regular_price = Decimal("2000.00")
        edit.commit()
    finally:
        edit.close()

    source = b"product_name,regular_price,quantity\nSTALE,3000.00,8\n"
    uow = SqlAlchemyUnitOfWork(session_factory)
    with pytest.raises(ImportFormatError, match="önizlemeden sonra değişti"):
        commit_product_import(
            uow,
            file_name="stale.csv",
            file_type="csv",
            source=source,
            decisions={"2": "update"},
            commit_token=token,
        )

    check = session_factory()
    try:
        persisted = check.get(Product, product_id)
        assert persisted is not None
        assert persisted.physical_stock == 99
        assert persisted.regular_price == Decimal("2000.00")
    finally:
        check.close()
