from __future__ import annotations

import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest

from bayios.application.commissions import (
    CommissionRateInput,
    add_commission_rate,
    delete_commission_limit,
    delete_commission_period,
    delete_commission_rate,
    update_commission_rate,
)
from bayios.application.errors import ValidationError
from bayios.domain.commissions import PaymentChannel
from tests.fakes import FakeUnitOfWork


def _period(uow: FakeUnitOfWork, status: str) -> uuid.UUID:
    period = SimpleNamespace(id=uuid.uuid4(), status=status)
    uow.commissions.add_period(period)
    return period.id


def _rate(uow: FakeUnitOfWork, period_id: uuid.UUID) -> uuid.UUID:
    rate = SimpleNamespace(id=uuid.uuid4(), period_id=period_id)
    uow.commissions.add_rate(rate)
    return rate.id


def _limit(uow: FakeUnitOfWork, period_id: uuid.UUID) -> uuid.UUID:
    limit = SimpleNamespace(id=uuid.uuid4(), period_id=period_id)
    uow.commissions.add_limit(limit)
    return limit.id


@pytest.mark.parametrize("status", ["active", "inactive", "archived"])
def test_delete_commission_rate_rejects_non_draft_period(status: str) -> None:
    uow = FakeUnitOfWork()
    period_id = _period(uow, status)
    rate_id = _rate(uow, period_id)

    with pytest.raises(ValidationError, match="Yalnızca taslak dönem"):
        delete_commission_rate(uow, period_id, rate_id)


def test_delete_commission_rate_allows_draft_period() -> None:
    uow = FakeUnitOfWork()
    period_id = _period(uow, "draft")
    rate_id = _rate(uow, period_id)

    delete_commission_rate(uow, period_id, rate_id)

    assert uow.commissions.get_rate(rate_id) is None


@pytest.mark.parametrize("status", ["active", "inactive", "archived"])
def test_delete_commission_limit_rejects_non_draft_period(status: str) -> None:
    uow = FakeUnitOfWork()
    period_id = _period(uow, status)
    limit_id = _limit(uow, period_id)

    with pytest.raises(ValidationError, match="Yalnızca taslak dönem"):
        delete_commission_limit(uow, period_id, limit_id)


def test_delete_commission_limit_allows_draft_period() -> None:
    uow = FakeUnitOfWork()
    period_id = _period(uow, "draft")
    limit_id = _limit(uow, period_id)

    delete_commission_limit(uow, period_id, limit_id)

    assert uow.commissions.get_limit(limit_id) is None


@pytest.mark.parametrize("status", ["active", "inactive", "archived"])
def test_add_commission_rate_rejects_non_draft_period(status: str) -> None:
    uow = FakeUnitOfWork()
    period_id = _period(uow, status)
    item = CommissionRateInput(
        channel=PaymentChannel.CHIPPIN,
        bank_id=None,
        product_group=None,
        installment_count=2,
        commission_percent=Decimal(4),
    )

    with pytest.raises(ValidationError, match="Yalnızca taslak dönem"):
        add_commission_rate(uow, period_id, item)


@pytest.mark.parametrize("status", ["active", "inactive", "archived"])
def test_update_commission_rate_rejects_non_draft_period(status: str) -> None:
    uow = FakeUnitOfWork()
    period_id = _period(uow, status)

    with pytest.raises(ValidationError, match="Yalnızca taslak dönem"):
        update_commission_rate(uow, period_id, uuid.uuid4(), Decimal(50))


@pytest.mark.parametrize("status", ["active", "inactive", "archived"])
def test_delete_commission_period_rejects_non_draft_period(status: str) -> None:
    uow = FakeUnitOfWork()
    period_id = _period(uow, status)

    with pytest.raises(ValidationError, match="Yalnızca taslak dönem"):
        delete_commission_period(uow, period_id)


def test_delete_commission_period_rejects_referenced_draft() -> None:
    uow = FakeUnitOfWork()
    period_id = _period(uow, "draft")
    uow.offers.add(
        SimpleNamespace(id=uuid.uuid4(), commission_period_id=period_id)
    )

    with pytest.raises(ValidationError, match="kullanıldığı için silinemez"):
        delete_commission_period(uow, period_id)

    assert uow.commissions.get_period(period_id) is not None


def test_delete_commission_period_allows_unreferenced_draft() -> None:
    uow = FakeUnitOfWork()
    period_id = _period(uow, "draft")

    delete_commission_period(uow, period_id)

    assert uow.commissions.get_period(period_id) is None
