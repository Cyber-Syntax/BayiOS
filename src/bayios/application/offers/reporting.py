from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from bayios.adapters.db.models.offers import Offer
from bayios.application.offers import (
    OfferDetail,
    OfferProfitSummary,
    build_offer_profit_summary,
)
from bayios.application.ports.unit_of_work import UnitOfWork
from bayios.domain.commissions import quantize_money

ISTANBUL = ZoneInfo("Europe/Istanbul")
MAX_REPORT_OFFERS = 10_000


@dataclass(frozen=True)
class FeasibilityOfferRow:
    offer: Offer
    summary: OfferProfitSummary
    local_date: date
    group_key: str
    group_label: str


@dataclass(frozen=True)
class FeasibilityTotals:
    offer_count: int
    total_sale: Decimal
    total_commission: Decimal
    total_campaign_share: Decimal
    total_oliz_share: Decimal
    total_extra_share: Decimal
    total_cost: Decimal
    total_revenue: Decimal
    total_profit: Decimal
    margin_percent: Decimal | None
    missing_cost_count: int
    manual_adjustment: Decimal


@dataclass(frozen=True)
class FeasibilityGroup:
    key: str
    label: str
    rows: tuple[FeasibilityOfferRow, ...]
    totals: FeasibilityTotals


@dataclass(frozen=True)
class FeasibilityReport:
    rows: tuple[FeasibilityOfferRow, ...]
    groups: tuple[FeasibilityGroup, ...]
    totals: FeasibilityTotals
    generated_at: datetime
    status: str | None
    group_by: str
    created_from: datetime | None
    created_to: datetime | None


def _local_date(value: datetime) -> date:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(ISTANBUL).date()


def _group_meta(local_date: date, group_by: str) -> tuple[str, str]:
    if group_by == "month":
        return local_date.strftime("%Y-%m"), local_date.strftime("%m.%Y")
    return local_date.isoformat(), local_date.strftime("%d.%m.%Y")


def _totals(rows: list[FeasibilityOfferRow]) -> FeasibilityTotals:
    total_sale = sum(
        (row.offer.selected_total for row in rows), Decimal(0)
    )
    total_commission = sum(
        (row.summary.total_commission_amount for row in rows), Decimal(0)
    )
    total_campaign_share = sum(
        (row.summary.total_campaign_share for row in rows), Decimal(0)
    )
    total_oliz_share = sum(
        (row.summary.total_oliz_share for row in rows), Decimal(0)
    )
    total_extra_share = sum(
        (row.summary.extra_share for row in rows), Decimal(0)
    )
    total_cost = sum(
        (row.summary.total_cost for row in rows), Decimal(0)
    )
    total_revenue = sum(
        (row.summary.total_revenue for row in rows), Decimal(0)
    )
    total_profit = sum(
        (row.summary.total_profit for row in rows), Decimal(0)
    )
    missing_cost_count = sum(
        1 for row in rows if row.summary.has_missing_cost
    )
    manual_adjustment = sum(
        (row.summary.manual_adjustment for row in rows), Decimal(0)
    )
    margin = (
        quantize_money(total_profit / total_revenue * Decimal(100))
        if total_revenue and missing_cost_count == 0
        else None
    )
    return FeasibilityTotals(
        offer_count=len(rows),
        total_sale=quantize_money(total_sale),
        total_commission=quantize_money(total_commission),
        total_campaign_share=quantize_money(total_campaign_share),
        total_oliz_share=quantize_money(total_oliz_share),
        total_extra_share=quantize_money(total_extra_share),
        total_cost=quantize_money(total_cost),
        total_revenue=quantize_money(total_revenue),
        total_profit=quantize_money(total_profit),
        margin_percent=margin,
        missing_cost_count=missing_cost_count,
        manual_adjustment=quantize_money(manual_adjustment),
    )


def build_feasibility_report(
    uow: UnitOfWork,
    *,
    status: str | None = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    group_by: str = "day",
) -> FeasibilityReport:
    selected_group = group_by if group_by in {"day", "month"} else "day"
    with uow:
        offers, _total = uow.offers.list(
            status=status,
            limit=MAX_REPORT_OFFERS,
            offset=0,
            created_from=created_from,
            created_to=created_to,
        )
        items_by_offer = uow.offers.get_items_for_offers(
            [offer.id for offer in offers]
        )

    ordered = sorted(
        offers,
        key=lambda offer: (
            offer.created_at or datetime.min.replace(tzinfo=UTC),
            offer.offer_number or 0,
        ),
    )
    rows: list[FeasibilityOfferRow] = []
    for offer in ordered:
        detail = OfferDetail(
            offer=offer,
            items=tuple(items_by_offer.get(offer.id, ())),
            history=(),
        )
        summary = build_offer_profit_summary(detail)
        local_date = _local_date(offer.created_at or datetime.now(UTC))
        group_key, group_label = _group_meta(local_date, selected_group)
        rows.append(
            FeasibilityOfferRow(
                offer=offer,
                summary=summary,
                local_date=local_date,
                group_key=group_key,
                group_label=group_label,
            )
        )

    grouped: dict[str, list[FeasibilityOfferRow]] = {}
    labels: dict[str, str] = {}
    for row in rows:
        grouped.setdefault(row.group_key, []).append(row)
        labels[row.group_key] = row.group_label

    groups = tuple(
        FeasibilityGroup(
            key=key,
            label=labels[key],
            rows=tuple(grouped[key]),
            totals=_totals(grouped[key]),
        )
        for key in sorted(grouped)
    )
    return FeasibilityReport(
        rows=tuple(rows),
        groups=groups,
        totals=_totals(rows),
        generated_at=datetime.now(UTC),
        status=status,
        group_by=selected_group,
        created_from=created_from,
        created_to=created_to,
    )
