from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from bayios.application.commissions import (
    delete_commission_limit,
    delete_commission_rate,
)
from bayios.application.errors import ValidationError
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


def test_delete_commission_rate_rejects_archived_period() -> None:
    uow = FakeUnitOfWork()
    period_id = _period(uow, "archived")
    rate_id = _rate(uow, period_id)

    with pytest.raises(ValidationError, match="Arşivlenmiş dönem düzenlenemez"):
        delete_commission_rate(uow, period_id, rate_id)


def test_delete_commission_rate_allows_non_archived_period() -> None:
    uow = FakeUnitOfWork()
    period_id = _period(uow, "draft")
    rate_id = _rate(uow, period_id)

    delete_commission_rate(uow, period_id, rate_id)

    assert uow.commissions.get_rate(rate_id) is None


def test_delete_commission_limit_rejects_archived_period() -> None:
    uow = FakeUnitOfWork()
    period_id = _period(uow, "archived")
    limit_id = _limit(uow, period_id)

    with pytest.raises(ValidationError, match="Arşivlenmiş dönem düzenlenemez"):
        delete_commission_limit(uow, period_id, limit_id)


def test_delete_commission_limit_allows_non_archived_period() -> None:
    uow = FakeUnitOfWork()
    period_id = _period(uow, "draft")
    limit_id = _limit(uow, period_id)

    delete_commission_limit(uow, period_id, limit_id)

    assert uow.commissions.get_limit(limit_id) is None
