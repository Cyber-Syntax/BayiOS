from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time
from decimal import Decimal
from enum import StrEnum

from bayios.adapters.db.models.offers import Offer, OfferHistory, OfferItem
from bayios.application.campaigns import _contract_from_row
from bayios.application.commissions import (
    _domain_limits,
    _domain_rates,
    _resolve_commission_in_uow,
)
from bayios.application.date_filters import ISTANBUL
from bayios.application.errors import NotFoundError, ValidationError
from bayios.application.ports.unit_of_work import UnitOfWork
from bayios.application.reservations import (
    NewReservationItem,
    _create_reservation_in_uow,
    close_offer_reservation_in_uow,
    deliver_item,
)
from bayios.domain.campaigns import PaymentContext
from bayios.domain.campaigns.resolution import (
    BasketCampaign,
    BasketLine,
    eligible_gift_campaigns,
    resolve_basket,
)
from bayios.domain.commissions import (
    CHANNEL_LABELS,
    CardType,
    PaymentChannel,
    ProductCommissionGroup,
    ProfitTargetType,
    effective_max_installments,
    matching_commission_rate,
    quantize_money,
)
from bayios.domain.offers import (
    DEALER_SHARE_PERCENT,
    OfferPriceLayers,
    OfferStatus,
    OfferTotals,
    PaymentType,
    ensure_status_transition,
    quote_offer_item,
    summarize_offer,
)
from bayios.domain.offers.pricing import (
    SCENARIO_LABELS,
    CompanyDiscountSource,
    CompanyPriceCandidate,
    PricingScenario,
    regular_candidate,
)
from bayios.domain.products import ActorContext, normalize_website_price


class OfferPaymentType(StrEnum):
    CASH = "cash"
    CARD = "card"


@dataclass(frozen=True)
class OfferItemInput:
    product_id: uuid.UUID
    quantity: int
    campaign_id: uuid.UUID | None = None
    gift_present: bool | None = None
    unit_price_cash: Decimal | None = None
    unit_price_card: Decimal | None = None
    auto_campaign: bool = False
    is_gift: bool = False


@dataclass(frozen=True)
class OfferInput:
    customer_name: str | None
    customer_phone: str | None
    payment_type: PaymentType
    dealer_discount_percent: Decimal
    items: tuple[OfferItemInput, ...]
    channel: PaymentChannel | None = None
    bank_id: uuid.UUID | None = None
    card_network: str | None = None
    installment_count: int | None = None
    card_type: CardType | None = None
    note: str | None = None
    dealer_discount_cash_percent: Decimal = Decimal(10)
    cash_total_override: Decimal | None = None
    card_total_override: Decimal | None = None
    extra_share_amount: Decimal = Decimal(0)
    extra_share_note: str | None = None
    created_at: datetime | None = None


@dataclass(frozen=True)
class OfferDetail:
    offer: Offer
    items: tuple[OfferItem, ...]
    history: tuple[OfferHistory, ...]


@dataclass(frozen=True)
class InstallmentProfit:
    installment_count: int
    commission_percent: Decimal
    net_after_commission: Decimal
    campaign_share: Decimal
    oliz_share: Decimal
    total_revenue: Decimal
    cost: Decimal | None
    profit: Decimal | None


@dataclass(frozen=True)
class OfferLineAnalysis:
    item: OfferItem
    sale_price_cash: Decimal | None
    sale_price_card: Decimal | None
    installments: tuple[InstallmentProfit, ...]


@dataclass(frozen=True)
class OfferProfitLine:
    item: OfferItem
    quantity: int
    sale_price: Decimal | None
    installment_count: int
    commission_percent: Decimal
    net_after_commission: Decimal
    campaign_share: Decimal
    oliz_share: Decimal
    total_revenue: Decimal
    cost: Decimal | None
    profit: Decimal | None
    margin_percent: Decimal | None


@dataclass(frozen=True)
class OfferBasketLinePreview:
    product_name: str
    quantity: int
    regular_price: Decimal | None
    base_price: Decimal | None
    oliz_price: Decimal | None
    source: str
    campaign_name: str | None
    discount_amount: Decimal
    unit_price_cash: Decimal | None
    unit_price_card: Decimal | None
    line_total_cash: Decimal | None
    line_total_card: Decimal | None
    is_flat: bool
    is_gift: bool
    warning: str | None


@dataclass(frozen=True)
class OfferBasketPreview:
    lines: tuple[OfferBasketLinePreview, ...]
    total_discount: Decimal
    total_regular: Decimal
    total_base: Decimal
    cash_total: Decimal
    card_total: Decimal
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class OfferProfitSummary:
    lines: tuple[OfferProfitLine, ...]
    total_revenue: Decimal
    total_cost: Decimal
    total_profit: Decimal
    margin_percent: Decimal | None
    has_missing_cost: bool
    manual_adjustment: Decimal = Decimal(0)
    total_sale_price: Decimal = Decimal(0)
    total_net_after_commission: Decimal = Decimal(0)
    total_campaign_share: Decimal = Decimal(0)
    total_oliz_share: Decimal = Decimal(0)
    total_commission_amount: Decimal = Decimal(0)
    commission_percent: Decimal | None = None
    extra_share: Decimal = Decimal(0)


def build_offer_line_analyses(
    detail: OfferDetail,
) -> tuple[OfferLineAnalysis, ...]:
    offer = detail.offer
    share = offer.dealer_share_percent_snapshot or DEALER_SHARE_PERCENT
    raw_options = offer.commission_options_snapshot or []
    parsed_options = [
        (
            int(row["installment"]),
            Decimal(str(row["percent"])),
        )
        for row in raw_options
        if isinstance(row, dict) and row.get("installment") is not None
    ]
    analyses: list[OfferLineAnalysis] = []
    is_v2 = getattr(offer, "pricing_version", "legacy") == "v2"
    for item in detail.items:
        sale_cash = item.unit_price_cash
        sale_card = item.unit_price_card
        is_cash = offer.payment_type == PaymentType.CASH.value
        sale = sale_cash if is_cash else sale_card
        if sale is None:
            analyses.append(
                OfferLineAnalysis(
                    item=item,
                    sale_price_cash=sale_cash,
                    sale_price_card=sale_card,
                    installments=(),
                )
            )
            continue
        options = (
            [(0, Decimal(0))]
            if is_cash
            else parsed_options
            or (
                [
                    (
                        offer.installment_count or 1,
                        offer.commission_percent_snapshot or Decimal(0),
                    )
                ]
                if offer.installment_count
                else []
            )
        )
        rows: list[InstallmentProfit] = []
        for installment, percent in options:
            net = quantize_money(sale * (Decimal(100) - percent) / Decimal(100))
            if is_v2:
                company_share = quantize_money(
                    (item.company_share_amount or Decimal(0))
                    * share
                    / Decimal(100)
                )
                source = item.company_discount_source or "none"
                campaign_share = (
                    company_share if source == "campaign" else Decimal(0)
                )
                oliz_share = (
                    company_share if source == "oliz" else Decimal(0)
                )
            else:
                campaign_share = _campaign_share(item, sale, share)
                oliz_share = _oliz_share(item, share)
            total = quantize_money(net + campaign_share + oliz_share)
            profit = (
                quantize_money(total - item.cost_price_snapshot)
                if item.cost_price_snapshot is not None
                else None
            )
            rows.append(
                InstallmentProfit(
                    installment_count=installment,
                    commission_percent=percent,
                    net_after_commission=net,
                    campaign_share=campaign_share,
                    oliz_share=oliz_share,
                    total_revenue=total,
                    cost=item.cost_price_snapshot,
                    profit=profit,
                )
            )
        analyses.append(
            OfferLineAnalysis(
                item=item,
                sale_price_cash=sale_cash,
                sale_price_card=sale_card,
                installments=tuple(rows),
            )
        )
    return tuple(analyses)


def build_offer_profit_summary(detail: OfferDetail) -> OfferProfitSummary:
    offer = detail.offer
    extra_share = quantize_money(
        getattr(offer, "extra_share_amount", None) or Decimal(0)
    )
    lines: list[OfferProfitLine] = []
    for analysis in build_offer_line_analyses(detail):
        if not analysis.installments:
            continue
        selected = analysis.installments[0]
        if offer.payment_type == PaymentType.CARD.value and offer.installment_count:
            selected = next(
                (
                    row
                    for row in analysis.installments
                    if row.installment_count == offer.installment_count
                ),
                selected,
            )
        elif offer.payment_type == PaymentType.CASH.value:
            selected = analysis.installments[0]
        quantity = analysis.item.quantity
        line_net = quantize_money(selected.net_after_commission * quantity)
        line_campaign = quantize_money(selected.campaign_share * quantity)
        line_oliz = quantize_money(selected.oliz_share * quantity)
        line_revenue = quantize_money(selected.total_revenue * quantity)
        line_cost = (
            quantize_money(selected.cost * quantity)
            if selected.cost is not None
            else None
        )
        line_profit = (
            quantize_money(line_revenue - line_cost)
            if line_cost is not None
            else None
        )
        margin = (
            (line_profit / line_revenue * Decimal(100))
            if line_profit is not None and line_revenue
            else None
        )
        lines.append(
            OfferProfitLine(
                item=analysis.item,
                quantity=quantity,
                sale_price=(
                    analysis.sale_price_cash
                    if offer.payment_type == PaymentType.CASH.value
                    else analysis.sale_price_card
                ),
                installment_count=selected.installment_count,
                commission_percent=selected.commission_percent,
                net_after_commission=line_net,
                campaign_share=line_campaign,
                oliz_share=line_oliz,
                total_revenue=line_revenue,
                cost=line_cost,
                profit=line_profit,
                margin_percent=quantize_money(margin) if margin is not None else None,
            )
        )
    line_sales_total = sum(
        (
            (
                analysis.sale_price_cash
                if offer.payment_type == PaymentType.CASH.value
                else analysis.sale_price_card
            )
            or Decimal(0)
        )
        * analysis.item.quantity
        for analysis in build_offer_line_analyses(detail)
    )
    effective_total = (
        offer.cash_total
        if offer.payment_type == PaymentType.CASH.value
        else offer.card_total
    )
    manual_adjustment = quantize_money(
        effective_total - quantize_money(line_sales_total)
    )
    total_revenue = (
        sum((line.total_revenue for line in lines), Decimal(0))
        + manual_adjustment
        + extra_share
    )
    total_cost = sum(
        (line.cost for line in lines if line.cost is not None), Decimal(0)
    )
    total_profit = (
        sum(
            (line.profit for line in lines if line.profit is not None),
            Decimal(0),
        )
        + manual_adjustment
        + extra_share
    )
    has_missing_cost = any(line.cost is None for line in lines)
    margin = (
        quantize_money(total_profit / total_revenue * Decimal(100))
        if total_revenue and not has_missing_cost
        else None
    )
    total_sale_price = quantize_money(line_sales_total)
    total_net_after_commission = quantize_money(
        sum((line.net_after_commission for line in lines), Decimal(0))
    )
    total_campaign_share = quantize_money(
        sum((line.campaign_share for line in lines), Decimal(0))
    )
    total_oliz_share = quantize_money(
        sum((line.oliz_share for line in lines), Decimal(0))
    )
    total_commission_amount = quantize_money(
        total_sale_price - total_net_after_commission
    )
    commission_rates = {line.commission_percent for line in lines}
    commission_percent = (
        next(iter(commission_rates)) if len(commission_rates) == 1 else None
    )
    return OfferProfitSummary(
        lines=tuple(lines),
        total_revenue=quantize_money(total_revenue),
        total_cost=quantize_money(total_cost),
        total_profit=quantize_money(total_profit),
        margin_percent=margin,
        has_missing_cost=has_missing_cost,
        manual_adjustment=manual_adjustment,
        total_sale_price=total_sale_price,
        total_net_after_commission=total_net_after_commission,
        total_campaign_share=total_campaign_share,
        total_oliz_share=total_oliz_share,
        total_commission_amount=total_commission_amount,
        commission_percent=commission_percent,
        extra_share=extra_share,
    )


def _campaign_share(
    item: OfferItem, sale_price: Decimal, share_percent: Decimal
) -> Decimal:
    snapshot = item.campaign_snapshot or {}
    raw_amount = snapshot.get("campaign_discount_amount")
    if raw_amount is not None:
        return quantize_money(
            Decimal(str(raw_amount)) * share_percent / Decimal(100)
        )
    discount_type = snapshot.get("discount_type")
    raw_value = snapshot.get("discount_value")
    if not discount_type or raw_value is None:
        return Decimal(0)
    value = Decimal(str(raw_value))
    if discount_type == "percent":
        discount = sale_price * value / Decimal(100)
    elif discount_type == "fixed_amount":
        discount = min(value, sale_price)
    elif discount_type == "special_price":
        base = item.regular_price_snapshot or sale_price
        discount = max(Decimal(0), base - value)
    else:
        discount = Decimal(0)
    return quantize_money(discount * share_percent / Decimal(100))


def _oliz_share(item: OfferItem, share_percent: Decimal) -> Decimal:
    if item.campaign_snapshot:
        return Decimal(0)
    regular = item.regular_price_snapshot
    website = item.website_price_snapshot
    if regular is None or website is None or regular <= website:
        return Decimal(0)
    return quantize_money(
        (regular - website) * share_percent / Decimal(100)
    )


@dataclass(frozen=True)
class _PreparedItem:
    product: object
    input: OfferItemInput
    layers: OfferPriceLayers
    pricing: object
    dealer_discount: Decimal
    dealer_discount_cash: Decimal
    product_group: ProductCommissionGroup
    category_id: uuid.UUID | None = None
    campaign_version_id: uuid.UUID | None = None
    campaign_snapshot: dict[str, object] | None = None
    company: CompanyPriceCandidate | None = None
    best_campaign: CompanyPriceCandidate | None = None
    regular_price: Decimal | None = None
    oliz_price: Decimal | None = None
    cost_price: Decimal | None = None
    is_gift: bool = False


def _apply_manual_totals(
    prepared: list[_PreparedItem], data: OfferInput
) -> list[_PreparedItem]:
    """Distribute manual cash/card totals across line unit prices.

    Line prices are recalculated proportionally to their current sale totals;
    the manual total remains the authoritative offer total for any rounding
    residue on non-unit quantities.
    """
    if (
        data.cash_total_override is None
        and data.card_total_override is None
    ):
        return prepared
    quotes = [
        quote_offer_item(
            item.layers,
            quantity=item.input.quantity,
            dealer_discount_percent=item.dealer_discount,
            dealer_discount_cash_percent=item.dealer_discount_cash,
            commission_percent=Decimal(0),
            target_type=None,
            target_value=None,
            cash_floor=getattr(item.pricing, "cash_floor_price", None),
            card_floor=getattr(item.pricing, "card_floor_price", None),
            unit_price_cash=item.input.unit_price_cash,
            unit_price_card=item.input.unit_price_card,
        )
        for item in prepared
    ]
    cash_line_totals = [
        quote.line_total_cash or Decimal(0) for quote in quotes
    ]
    card_line_totals = [
        quote.line_total_card or Decimal(0) for quote in quotes
    ]
    cash_fixed = sum(
        (
            total
            for total, item in zip(cash_line_totals, prepared, strict=True)
            if item.is_gift
        ),
        Decimal(0),
    )
    card_fixed = sum(
        (
            total
            for total, item in zip(card_line_totals, prepared, strict=True)
            if item.is_gift
        ),
        Decimal(0),
    )
    cash_lines: dict[int, Decimal] | None = None
    if data.cash_total_override is not None:
        cash_target = quantize_money(data.cash_total_override) - cash_fixed
        if cash_target < 0:
            raise ValidationError(
                "Manuel toplam hediye satırlarının toplamından küçük olamaz."
            )
        cash_lines = _allocate_paid_total(
            cash_target, cash_line_totals, prepared
        )
    card_lines: dict[int, Decimal] | None = None
    if data.card_total_override is not None:
        card_target = quantize_money(data.card_total_override) - card_fixed
        if card_target < 0:
            raise ValidationError(
                "Manuel toplam hediye satırlarının toplamından küçük olamaz."
            )
        card_lines = _allocate_paid_total(
            card_target, card_line_totals, prepared
        )
    updated: list[_PreparedItem] = []
    for index, item in enumerate(prepared):
        unit_cash = item.input.unit_price_cash
        unit_card = item.input.unit_price_card
        if cash_lines is not None and index in cash_lines:
            unit_cash = quantize_money(
                cash_lines[index] / item.input.quantity
            )
        if card_lines is not None and index in card_lines:
            unit_card = quantize_money(
                card_lines[index] / item.input.quantity
            )
        updated.append(
            replace(
                item,
                input=replace(
                    item.input,
                    unit_price_cash=unit_cash,
                    unit_price_card=unit_card,
                ),
            )
        )
    return updated


def _allocate_total(
    total: Decimal, weights: list[Decimal]
) -> list[Decimal]:
    target = quantize_money(total)
    if not weights:
        return []
    positive = [weight if weight > 0 else Decimal(0) for weight in weights]
    denominator = sum(positive, Decimal(0))
    if denominator <= 0:
        positive = [Decimal(1) for _ in weights]
        denominator = Decimal(len(weights))
    allocated = [
        quantize_money(target * weight / denominator)
        for weight in positive[:-1]
    ]
    allocated.append(quantize_money(target - sum(allocated, Decimal(0))))
    return allocated


def _allocate_paid_total(
    total: Decimal,
    line_totals: list[Decimal],
    prepared: list[_PreparedItem],
) -> dict[int, Decimal]:
    """Allocate a manual total only to non-gift lines.

    Gift lines keep their own final price (0 for a free gift, the explicit
    gift price for a paid gift). Their fixed total is subtracted by the caller
    before this function runs.
    """
    paid = [
        (index, item)
        for index, item in enumerate(prepared)
        if not item.is_gift
    ]
    if not paid:
        if total == 0:
            return {}
        raise ValidationError(
            "Manuel toplam için ücretli satır bulunmuyor."
        )
    weights = [
        line_totals[index]
        if line_totals[index] > 0
        else (item.regular_price or Decimal(0)) * item.input.quantity
        for index, item in paid
    ]
    allocations = _allocate_total(total, weights)
    return {
        index: allocation
        for (index, _item), allocation in zip(
            paid, allocations, strict=True
        )
    }


def _estimate_card_total(
    prepared: list[_PreparedItem],
    override: Decimal | None = None,
) -> Decimal:
    if override is not None:
        return quantize_money(override)
    total = Decimal(0)
    for item in prepared:
        unit = item.input.unit_price_card
        if unit is None and item.layers.base_price is not None:
            unit = (
                item.layers.base_price
                * (Decimal(100) - item.dealer_discount)
                / Decimal(100)
            )
        if unit is None:
            continue
        total += quantize_money(unit) * item.input.quantity
    return quantize_money(total)


@dataclass(frozen=True)
class _ComparisonItem:
    sale_card: Decimal
    sale_cash: Decimal
    quantity: int
    cost: Decimal | None
    campaign_snapshot: dict[str, object] | None
    regular_price: Decimal | None
    website_price: Decimal | None
    product_group: ProductCommissionGroup
    company_source: str = "none"
    company_discount_amount: Decimal = Decimal(0)
    company_share_amount: Decimal = Decimal(0)


@dataclass(frozen=True)
class OfferComparisonOption:
    payment_type: str
    channel: str | None
    channel_label: str
    bank_id: uuid.UUID | None
    bank_name: str
    installment_count: int
    commission_percent: Decimal
    commission_source: str
    card_total: Decimal
    cash_total: Decimal
    monthly_payment: Decimal | None
    net_after_commission: Decimal
    company_share: Decimal
    campaign_share: Decimal
    oliz_share: Decimal
    total_revenue: Decimal
    cost: Decimal
    profit: Decimal | None
    margin_percent: Decimal | None
    has_missing_cost: bool


@dataclass(frozen=True)
class OfferScenarioSummary:
    key: str
    label: str
    sale_cash: Decimal
    sale_card: Decimal
    company_share: Decimal
    total_revenue: Decimal
    cost: Decimal
    cash_profit: Decimal | None
    card_profit: Decimal | None
    margin_percent: Decimal | None
    has_missing_cost: bool
    partial: bool = False
    campaign_names: tuple[str, ...] = ()


@dataclass(frozen=True)
class OfferComparison:
    cash: OfferComparisonOption
    options: tuple[OfferComparisonOption, ...]
    selected_card_option: OfferComparisonOption | None
    card_total: Decimal
    cash_total: Decimal
    dealer_discount_percent: Decimal
    dealer_discount_cash_percent: Decimal
    card_type: str
    has_missing_cost: bool
    scenarios: tuple[OfferScenarioSummary, ...] = ()
    has_oliz: bool = False
    regular_total: Decimal = Decimal(0)
    oliz_total: Decimal = Decimal(0)
    company_discount_total: Decimal = Decimal(0)
    cost_total: Decimal = Decimal(0)
    selected_scenario: str = "auto"


def _option_profit(
    items: tuple[_ComparisonItem, ...],
    *,
    commission_percent: Decimal,
    share_percent: Decimal,
    sale_attr: str,
) -> tuple[Decimal, Decimal, Decimal, Decimal, Decimal, Decimal | None, bool, Decimal]:
    net_total = Decimal(0)
    campaign_total = Decimal(0)
    oliz_total = Decimal(0)
    company_total = Decimal(0)
    revenue_total = Decimal(0)
    cost_total = Decimal(0)
    has_missing_cost = False
    for item in items:
        sale = getattr(item, sale_attr)
        net = quantize_money(
            sale * (Decimal(100) - commission_percent) / Decimal(100)
        )
        company_share = quantize_money(
            item.company_share_amount * share_percent / Decimal(100)
        )
        if item.company_source == "campaign":
            campaign = company_share
            oliz = Decimal(0)
        elif item.company_source == "oliz":
            campaign = Decimal(0)
            oliz = company_share
        else:
            campaign = Decimal(0)
            oliz = Decimal(0)
        revenue = quantize_money(net + company_share)
        net_total += net * item.quantity
        campaign_total += campaign * item.quantity
        oliz_total += oliz * item.quantity
        company_total += company_share * item.quantity
        revenue_total += revenue * item.quantity
        if item.cost is None:
            has_missing_cost = True
        else:
            cost_total += item.cost * item.quantity
    if has_missing_cost:
        profit = None
    else:
        profit = quantize_money(revenue_total - cost_total)
    return (
        quantize_money(net_total),
        quantize_money(campaign_total),
        quantize_money(oliz_total),
        quantize_money(company_total),
        quantize_money(revenue_total),
        cost_total,
        profit,
        has_missing_cost,
    )


def _comparison_row(
    items: tuple[_ComparisonItem, ...],
    *,
    payment_type: str,
    channel: PaymentChannel | None,
    bank: object | None,
    installment_count: int,
    commission_percent: Decimal,
    commission_source: str,
    card_total: Decimal,
    cash_total: Decimal,
    share_percent: Decimal,
) -> OfferComparisonOption:
    sale_attr = "sale_cash" if payment_type == PaymentType.CASH.value else "sale_card"
    (
        net_total,
        campaign_total,
        oliz_total,
        company_total,
        revenue_total,
        cost_total,
        profit,
        missing,
    ) = _option_profit(
        items,
        commission_percent=commission_percent,
        share_percent=share_percent,
        sale_attr=sale_attr,
    )
    margin = (
        quantize_money(profit / revenue_total * Decimal(100))
        if profit is not None and revenue_total
        else None
    )
    return OfferComparisonOption(
        payment_type=payment_type,
        channel=channel.value if channel else None,
        channel_label=CHANNEL_LABELS.get(channel, "Nakit") if channel else "Nakit",
        bank_id=getattr(bank, "id", None),
        bank_name=getattr(bank, "name", "Genel (tüm bankalar)") if bank else "Genel (tüm bankalar)",
        installment_count=installment_count,
        commission_percent=commission_percent,
        commission_source=commission_source,
        card_total=card_total,
        cash_total=cash_total,
        monthly_payment=(
            quantize_money(card_total / installment_count)
            if payment_type == PaymentType.CARD.value and installment_count
            else None
        ),
        net_after_commission=net_total,
        company_share=company_total,
        campaign_share=campaign_total,
        oliz_share=oliz_total,
        total_revenue=revenue_total,
        cost=quantize_money(cost_total),
        profit=profit,
        margin_percent=margin,
        has_missing_cost=missing,
    )


def preview_offer_comparison(
    uow: UnitOfWork, data: OfferInput
) -> OfferComparison:
    now = datetime.now(UTC)
    with uow:
        period = uow.commissions.get_active_period(now)
        if period is None:
            raise ValidationError("Aktif komisyon dönemi tanımlı değil.")
        raw_rates = uow.commissions.get_rates(period.id)
        raw_limits = uow.commissions.get_limits(period.id)
        rates = _domain_rates(raw_rates)
        limits = _domain_limits(raw_limits)
        banks = list(uow.commissions.get_banks(active_only=True))
        prepared = _prepare_items(uow, data)
        prepared = _apply_manual_totals(prepared, data)

    if not prepared:
        raise ValidationError("En az bir ürün satırı gereklidir.")

    items = tuple(_comparison_item_from_prepared(item) for item in prepared)
    card_total = sum((item.sale_card * item.quantity for item in items), Decimal(0))
    cash_total = sum((item.sale_cash * item.quantity for item in items), Decimal(0))
    card_total = (
        quantize_money(data.card_total_override)
        if data.card_total_override is not None
        else quantize_money(card_total)
    )
    cash_total = (
        quantize_money(data.cash_total_override)
        if data.cash_total_override is not None
        else quantize_money(cash_total)
    )
    share_percent = DEALER_SHARE_PERCENT
    regular_total = quantize_money(
        sum(
            (
                (item.regular_price or Decimal(0)) * item.input.quantity
                for item in prepared
            ),
            Decimal(0),
        )
    )
    oliz_total = quantize_money(
        sum(
            (
                (item.oliz_price or Decimal(0)) * item.input.quantity
                for item in prepared
            ),
            Decimal(0),
        )
    )
    company_discount_total = quantize_money(
        sum(
            (
                (item.company.discount_amount if item.company else Decimal(0))
                * item.input.quantity
                for item in prepared
            ),
            Decimal(0),
        )
    )
    cost_total = quantize_money(
        sum(
            (
                (item.cost_price or Decimal(0)) * item.input.quantity
                for item in prepared
            ),
            Decimal(0),
        )
    )
    cash = _comparison_row(
        items,
        payment_type=PaymentType.CASH.value,
        channel=None,
        bank=None,
        installment_count=0,
        commission_percent=Decimal(0),
        commission_source="none",
        card_total=Decimal(0),
        cash_total=cash_total,
        share_percent=share_percent,
    )
    product_group = _require_single_commission_group(prepared)
    category_ids = [
        str(item.category_id)
        for item in prepared
        if item.category_id is not None and not item.is_gift
    ]
    options: list[OfferComparisonOption] = []
    for channel in PaymentChannel:
        for bank in (None, *banks):
            bank_id = str(bank.id) if bank is not None else None
            maximum = effective_max_installments(
                rates,
                limits,
                channel=channel,
                bank_id=bank_id,
                product_group=product_group,
                card_type=data.card_type or CardType.CONSUMER,
                total=card_total,
                category_ids=category_ids,
            )
            for installment in range(1, maximum + 1):
                rate = matching_commission_rate(
                    rates,
                    channel=channel,
                    bank_id=bank_id,
                    product_group=product_group,
                    installment_count=installment,
                    total=card_total,
                )
                if rate is None:
                    continue
                options.append(
                    _comparison_row(
                        items,
                        payment_type=PaymentType.CARD.value,
                        channel=channel,
                        bank=bank,
                        installment_count=installment,
                        commission_percent=rate.commission_percent,
                        commission_source=(
                            "bank_specific" if rate.bank_id else "general"
                        ),
                        card_total=card_total,
                        cash_total=Decimal(0),
                        share_percent=share_percent,
                    )
                )
    options.sort(
        key=lambda row: (
            row.channel or "",
            row.bank_name,
            row.installment_count,
        )
    )
    selected_card_option: OfferComparisonOption | None = None
    selected_bank = str(data.bank_id) if data.bank_id is not None else None
    for option in options:
        option_bank = str(option.bank_id) if option.bank_id is not None else None
        if (
            option.channel == (data.channel.value if data.channel else None)
            and option_bank == selected_bank
            and option.installment_count == data.installment_count
        ):
            selected_card_option = option
            break
    selected_commission = (
        selected_card_option.commission_percent
        if selected_card_option is not None
        else None
    )

    scenario_specs: list[PricingScenario] = [
        PricingScenario.NORMAL,
        PricingScenario.DEALER,
    ]
    if any(item.oliz_price is not None for item in prepared):
        scenario_specs.append(PricingScenario.OLIZ)
    if any(item.best_campaign is not None for item in prepared):
        scenario_specs.extend(
            [PricingScenario.CAMPAIGN, PricingScenario.CAMPAIGN_DEALER]
        )
    if any(
        item.input.unit_price_cash is not None
        or item.input.unit_price_card is not None
        for item in prepared
    ):
        scenario_specs.append(PricingScenario.MANUAL)
    scenarios = tuple(
        _scenario_summary(
            prepared,
            scenario,
            share_percent=share_percent,
            card_commission_percent=selected_commission,
        )
        for scenario in scenario_specs
    )
    return OfferComparison(
        cash=cash,
        options=tuple(options),
        selected_card_option=selected_card_option,
        card_total=card_total,
        cash_total=cash_total,
        dealer_discount_percent=data.dealer_discount_percent,
        dealer_discount_cash_percent=data.dealer_discount_cash_percent,
        card_type=(data.card_type or CardType.CONSUMER).value,
        has_missing_cost=any(item.cost is None for item in items),
        scenarios=scenarios,
        has_oliz=any(item.oliz_price is not None for item in prepared),
        regular_total=regular_total,
        oliz_total=oliz_total,
        company_discount_total=company_discount_total,
        cost_total=cost_total,
    )


def _comparison_item_from_prepared(item: _PreparedItem) -> _ComparisonItem:
    base = item.layers.base_price or Decimal(0)
    card = item.input.unit_price_card
    if card is None:
        card = base * (Decimal(100) - item.dealer_discount) / Decimal(100)
    cash = item.input.unit_price_cash
    if cash is None:
        cash = base * (Decimal(100) - item.dealer_discount_cash) / Decimal(100)
    company = item.company
    return _ComparisonItem(
        sale_card=quantize_money(card),
        sale_cash=quantize_money(cash),
        quantity=item.input.quantity,
        cost=item.layers.cost_price,
        campaign_snapshot=item.campaign_snapshot,
        regular_price=item.layers.regular_price,
        website_price=item.oliz_price,
        product_group=item.product_group,
        company_source=(
            company.source.value if company is not None else "none"
        ),
        company_discount_amount=(
            company.discount_amount if company is not None else Decimal(0)
        ),
        company_share_amount=(
            company.share_amount if company is not None else Decimal(0)
        ),
    )


def _discounted(price: Decimal, percent: Decimal) -> Decimal:
    return quantize_money(price * (Decimal(100) - percent) / Decimal(100))


def _scenario_item(
    item: _PreparedItem, scenario: PricingScenario
) -> tuple[_ComparisonItem, bool]:
    regular = item.regular_price
    oliz = item.oliz_price
    campaign = item.best_campaign
    selected = item.company
    dealer = item.dealer_discount
    dealer_cash = item.dealer_discount_cash
    partial = False

    if scenario in (PricingScenario.NORMAL, PricingScenario.DEALER):
        base = regular
        source = "none"
        share = Decimal(0)
        if base is None:
            partial = True
            base = Decimal(0)
        if scenario is PricingScenario.NORMAL:
            cash = base
            card = base
        else:
            cash = _discounted(base, dealer_cash)
            card = _discounted(base, dealer)
        campaign_snapshot = None
    elif scenario is PricingScenario.OLIZ:
        if oliz is None:
            partial = True
            base = regular or Decimal(0)
            share = Decimal(0)
            source = "none"
        else:
            base = oliz
            share = max(Decimal(0), (regular or oliz) - oliz)
            source = "oliz"
        cash = _discounted(base, dealer_cash)
        card = _discounted(base, dealer)
        campaign_snapshot = None
    elif scenario in (PricingScenario.CAMPAIGN, PricingScenario.CAMPAIGN_DEALER):
        if campaign is None:
            partial = True
            base = regular or Decimal(0)
            share = Decimal(0)
            source = "none"
            campaign_snapshot = None
        else:
            base = campaign.price
            share = campaign.share_amount
            source = "campaign"
            campaign_snapshot = campaign.snapshot
        if scenario is PricingScenario.CAMPAIGN:
            cash = base
            card = base
        else:
            cash = _discounted(base, dealer_cash)
            card = _discounted(base, dealer)
    else:  # MANUAL
        if selected is None:
            partial = True
            base = regular or Decimal(0)
            share = Decimal(0)
            source = "none"
        else:
            base = selected.price
            share = selected.share_amount
            source = selected.source.value
        cash = (
            quantize_money(item.input.unit_price_cash)
            if item.input.unit_price_cash is not None
            else _discounted(base, dealer_cash)
        )
        card = (
            quantize_money(item.input.unit_price_card)
            if item.input.unit_price_card is not None
            else _discounted(base, dealer)
        )
        campaign_snapshot = (
            selected.snapshot
            if selected is not None
            and selected.source is CompanyDiscountSource.CAMPAIGN
            else None
        )

    discount = max(Decimal(0), (regular or base) - base)
    return (
        _ComparisonItem(
            sale_card=quantize_money(card),
            sale_cash=quantize_money(cash),
            quantity=item.input.quantity,
            cost=item.cost_price,
            campaign_snapshot=campaign_snapshot,
            regular_price=regular,
            website_price=oliz,
            product_group=item.product_group,
            company_source=source,
            company_discount_amount=discount,
            company_share_amount=share,
        ),
        partial,
    )


def _scenario_summary(
    prepared: list[_PreparedItem],
    scenario: PricingScenario,
    *,
    share_percent: Decimal,
    card_commission_percent: Decimal | None,
) -> OfferScenarioSummary:
    items: list[_ComparisonItem] = []
    partial = False
    for item in prepared:
        comparison, item_partial = _scenario_item(item, scenario)
        items.append(comparison)
        partial = partial or item_partial
    sale_cash = quantize_money(
        sum((item.sale_cash * item.quantity for item in items), Decimal(0))
    )
    sale_card = quantize_money(
        sum((item.sale_card * item.quantity for item in items), Decimal(0))
    )
    company_share = quantize_money(
        sum(
            (
                quantize_money(
                    item.company_share_amount * share_percent / Decimal(100)
                )
                * item.quantity
                for item in items
            ),
            Decimal(0),
        )
    )
    missing_cost = any(item.cost is None for item in items)
    cost_total = quantize_money(
        sum(
            (item.cost * item.quantity for item in items if item.cost is not None),
            Decimal(0),
        )
    )
    cash_revenue = quantize_money(sale_cash + company_share)
    card_revenue = None
    if card_commission_percent is not None:
        card_net = quantize_money(
            sale_card * (Decimal(100) - card_commission_percent) / Decimal(100)
        )
        card_revenue = quantize_money(card_net + company_share)
    if missing_cost:
        cash_profit = None
        card_profit = None
        margin = None
    else:
        cash_profit = quantize_money(cash_revenue - cost_total)
        card_profit = (
            quantize_money(card_revenue - cost_total)
            if card_revenue is not None
            else None
        )
        margin = (
            quantize_money(card_profit / card_revenue * Decimal(100))
            if card_profit is not None and card_revenue
            else None
        )
    label = SCENARIO_LABELS[scenario]
    if partial:
        label = f"{label} (kısmi)"
    campaign_names: tuple[str, ...] = ()
    if scenario in (
        PricingScenario.CAMPAIGN,
        PricingScenario.CAMPAIGN_DEALER,
    ):
        campaign_names = tuple(
            dict.fromkeys(
                item.best_campaign.campaign_name
                for item in prepared
                if item.best_campaign is not None
                and item.best_campaign.campaign_name
            )
        )
    return OfferScenarioSummary(
        key=scenario.value,
        label=label,
        sale_cash=sale_cash,
        sale_card=sale_card,
        company_share=company_share,
        total_revenue=card_revenue,
        cost=cost_total,
        cash_profit=cash_profit,
        card_profit=card_profit,
        margin_percent=margin,
        has_missing_cost=missing_cost,
        partial=partial,
        campaign_names=campaign_names,
    )


def preview_offer_basket(
    uow: UnitOfWork, data: OfferInput
) -> OfferBasketPreview:
    """Resolve the basket exactly as it will be saved, for the form preview."""
    with uow:
        prepared = _prepare_items(uow, data)
        prepared = _apply_manual_totals(prepared, data)
    quotes = [
        quote_offer_item(
            item.layers,
            quantity=item.input.quantity,
            dealer_discount_percent=item.dealer_discount,
            dealer_discount_cash_percent=item.dealer_discount_cash,
            commission_percent=Decimal(0),
            target_type=None,
            target_value=None,
            cash_floor=getattr(item.pricing, "cash_floor_price", None),
            card_floor=getattr(item.pricing, "card_floor_price", None),
            unit_price_cash=item.input.unit_price_cash,
            unit_price_card=item.input.unit_price_card,
        )
        for item in prepared
    ]
    lines: list[OfferBasketLinePreview] = []
    total_discount = Decimal(0)
    total_regular = Decimal(0)
    total_base = Decimal(0)
    warnings: list[str] = []
    for item, quote in zip(prepared, quotes, strict=True):
        company = item.company
        discount = (
            company.discount_amount if company is not None else Decimal(0)
        )
        total_discount += quantize_money(discount * item.input.quantity)
        if item.regular_price is not None:
            total_regular += quantize_money(
                item.regular_price * item.input.quantity
            )
        if quote.base_price is not None:
            total_base += quantize_money(
                quote.base_price * item.input.quantity
            )
        if item.is_gift:
            line_warnings = []
            unit_price_cash = quote.unit_price_cash
            unit_price_card = quote.unit_price_card
            line_total_cash = quote.line_total_cash
            line_total_card = quote.line_total_card
            campaign_name = (
                str((item.campaign_snapshot or {}).get("name") or "")
                or "Hediye"
            )
        else:
            line_warnings = list(quote.warnings)
            if company is not None and company.warning:
                line_warnings.append(company.warning)
            unit_price_cash = quote.unit_price_cash
            unit_price_card = quote.unit_price_card
            line_total_cash = quote.line_total_cash
            line_total_card = quote.line_total_card
            campaign_name = (
                company.campaign_name if company is not None else None
            )
        warnings.extend(line_warnings)
        lines.append(
            OfferBasketLinePreview(
                product_name=getattr(item.product, "name", ""),
                quantity=item.input.quantity,
                regular_price=item.regular_price,
                base_price=quote.base_price,
                oliz_price=item.oliz_price,
                source=(
                    company.source.value if company is not None else "none"
                ),
                campaign_name=campaign_name,
                discount_amount=quantize_money(discount),
                unit_price_cash=unit_price_cash,
                unit_price_card=unit_price_card,
                line_total_cash=line_total_cash,
                line_total_card=line_total_card,
                is_flat=bool(
                    company is not None
                    and company.snapshot
                    and company.snapshot.get("is_flat_allocation")
                ),
                is_gift=item.is_gift,
                warning="; ".join(dict.fromkeys(line_warnings)) or None,
            )
        )
    cash_total = sum(
        (line.line_total_cash or Decimal(0) for line in lines), Decimal(0)
    )
    card_total = sum(
        (line.line_total_card or Decimal(0) for line in lines), Decimal(0)
    )
    return OfferBasketPreview(
        lines=tuple(lines),
        total_discount=quantize_money(total_discount),
        total_regular=quantize_money(total_regular),
        total_base=quantize_money(total_base),
        cash_total=quantize_money(cash_total),
        card_total=quantize_money(card_total),
        warnings=tuple(dict.fromkeys(warnings)),
    )


def create_offer(
    uow: UnitOfWork,
    data: OfferInput,
    actor: ActorContext | None = None,
) -> uuid.UUID:
    with uow:
        offer_id = _create_offer_in_uow(uow, data, actor)
        uow.commit()
        return offer_id


def _create_offer_in_uow(
    uow: UnitOfWork,
    data: OfferInput,
    actor: ActorContext | None = None,
) -> uuid.UUID:
    actor = actor or ActorContext()
    now = datetime.now(UTC)
    created_at = data.created_at or now
    if not data.items:
        raise ValidationError("En az bir ürün satırı gereklidir.")
    if not (Decimal(0) <= data.dealer_discount_percent <= Decimal(100)):
        raise ValidationError("Kart bayi indirimi %0 ile %100 arasında olmalıdır.")
    if not (
        Decimal(0) <= data.dealer_discount_cash_percent <= Decimal(100)
    ):
        raise ValidationError("Nakit bayi indirimi %0 ile %100 arasında olmalıdır.")
    _validate_totals_overrides(data)
    if data.extra_share_amount < 0:
        raise ValidationError("Ek hakediş negatif olamaz.")

    prepared = _prepare_items(uow, data)
    prepared = _apply_manual_totals(prepared, data)
    card_total_estimate = _estimate_card_total(
        prepared, data.card_total_override
    )

    commission_percent = Decimal(0)
    commission_source = "none"
    period = None
    commission_options: list[dict[str, object]] | None = None
    if data.payment_type is PaymentType.CARD:
        if (
            data.channel is None
            or data.installment_count is None
            or data.card_type is None
        ):
            raise ValidationError(
                "Kart teklifi için kanal, taksit ve kart tipi zorunludur."
            )
        resolution = _resolve_commission_in_uow(
            uow,
            channel=data.channel,
            bank_id=data.bank_id,
            product_group=_require_single_commission_group(prepared),
            card_type=data.card_type,
            installment_count=data.installment_count,
            total=card_total_estimate,
            category_ids=[
                item.category_id
                for item in prepared
                if item.category_id is not None and not item.is_gift
            ],
        )
        commission_percent = resolution.commission_percent
        commission_source = resolution.commission_source
        period = resolution.period
        commission_options = [
            {"installment": installment, "percent": str(percent)}
            for installment, percent in resolution.options
        ]

    selected_bank_id = (
        data.bank_id if data.payment_type is PaymentType.CARD else None
    )
    bank = (
        uow.commissions.get_bank(selected_bank_id)
        if selected_bank_id is not None
        else None
    )
    if selected_bank_id is not None and bank is None:
        raise ValidationError("Seçilen banka bulunamadı.")
    extra_totals = _offer_totals(prepared)
    offer = Offer(
        id=uuid.uuid4(),
        customer_name=_clean(data.customer_name),
        customer_phone=_clean(data.customer_phone),
        status=OfferStatus.DRAFT.value,
        payment_type=data.payment_type.value,
        channel=data.channel.value if data.channel else None,
        bank_id=selected_bank_id,
        bank_name_snapshot=bank.name if bank is not None else None,
        card_network=_clean(data.card_network),
        installment_count=data.installment_count,
        card_type=data.card_type.value if data.card_type else None,
        dealer_discount_percent=data.dealer_discount_percent,
        dealer_discount_cash_percent=data.dealer_discount_cash_percent,
        commission_period_id=period.id if period else None,
        commission_period_key_snapshot=period.period_key if period else None,
        commission_percent_snapshot=(
            commission_percent if data.payment_type is PaymentType.CARD else None
        ),
        commission_source=commission_source,
        commission_options_snapshot=commission_options,
        dealer_share_percent_snapshot=DEALER_SHARE_PERCENT,
        pricing_version="v2",
        regular_total=extra_totals.regular_total,
        oliz_total=extra_totals.oliz_total,
        company_discount_total=extra_totals.company_discount_total,
        cost_total=extra_totals.cost_total,
        cash_total_override=data.cash_total_override,
        card_total_override=data.card_total_override,
        extra_share_amount=quantize_money(data.extra_share_amount),
        extra_share_note=_clean(data.extra_share_note),
        note=_clean(data.note),
        created_at=created_at,
        updated_at=now,
        created_by_name=actor.worker_name,
        created_by_device=actor.device_name,
    )
    uow.offers.add(offer)
    items = _build_items(
        uow, offer, prepared, data, commission_percent, actor, now
    )
    uow.offers.add_items(items)
    totals = _totals(prepared, data, commission_percent)
    offer.cash_total = totals.cash_total
    offer.card_total = totals.card_total
    offer.selected_total = totals.selected_total
    uow.offers.save(offer)
    uow.offers.add_history(
        OfferHistory(
            id=uuid.uuid4(),
            offer_id=offer.id,
            old_status=None,
            new_status=OfferStatus.DRAFT.value,
            note="Teklif oluşturuldu",
            changed_at=now,
            changed_by_name=actor.worker_name,
            changed_by_device=actor.device_name,
        )
    )
    return offer.id


def offer_would_change(
    uow: UnitOfWork,
    offer_id: uuid.UUID,
    data: OfferInput,
) -> bool:
    """True when re-applying the same input would change the draft offer.

    The caller must already have an active unit of work. Import previews use
    this so an unchanged re-import is reported as "Değişiklik yok" instead of
    "Güncellenecek".
    """
    offer = uow.offers.get(offer_id)
    if offer is None or offer.status != OfferStatus.DRAFT.value:
        return True
    items = list(uow.offers.get_items(offer_id))
    campaign_id_by_version: dict[uuid.UUID, uuid.UUID | None] = {}
    for item in items:
        version_id = item.campaign_version_id
        if version_id is None or version_id in campaign_id_by_version:
            continue
        version = uow.campaigns.get_version(version_id)
        campaign_id_by_version[version_id] = (
            version.campaign_id if version is not None else None
        )
    return not _offer_input_matches(
        offer, items, campaign_id_by_version, data
    )


def _offer_input_matches(
    offer: Offer,
    items: Sequence[OfferItem],
    campaign_id_by_version: Mapping[uuid.UUID, uuid.UUID | None],
    data: OfferInput,
) -> bool:
    if getattr(offer, "pricing_version", "legacy") != "v2":
        return False
    actual_items = [
        item for item in items if item.warning_text != "Hediye ürün"
    ]
    if len(actual_items) != len(data.items):
        return False
    for existing, incoming in zip(actual_items, data.items, strict=True):
        if existing.product_id != incoming.product_id:
            return False
        if existing.quantity != incoming.quantity:
            return False
        existing_campaign_id = (
            campaign_id_by_version.get(existing.campaign_version_id)
            if existing.campaign_version_id is not None
            else None
        )
        if existing_campaign_id != incoming.campaign_id:
            return False
        if (
            incoming.gift_present is not None
            and existing.campaign_gift_present != incoming.gift_present
        ):
            return False
        if (
            incoming.unit_price_cash is not None
            and existing.unit_price_cash != incoming.unit_price_cash
        ):
            return False
        if (
            incoming.unit_price_card is not None
            and existing.unit_price_card != incoming.unit_price_card
        ):
            return False
    return (
        _clean(offer.customer_name) == _clean(data.customer_name)
        and _clean(offer.customer_phone) == _clean(data.customer_phone)
        and offer.payment_type == data.payment_type.value
        and offer.channel == (data.channel.value if data.channel else None)
        and offer.bank_id == data.bank_id
        and _clean(offer.card_network) == _clean(data.card_network)
        and offer.installment_count == data.installment_count
        and offer.card_type == (data.card_type.value if data.card_type else None)
        and offer.dealer_discount_percent == data.dealer_discount_percent
        and offer.dealer_discount_cash_percent
        == data.dealer_discount_cash_percent
        and _clean(offer.note) == _clean(data.note)
        and offer.cash_total_override == data.cash_total_override
        and offer.card_total_override == data.card_total_override
        and (offer.extra_share_amount or Decimal(0))
        == quantize_money(data.extra_share_amount)
        and _clean(offer.extra_share_note) == _clean(data.extra_share_note)
    )


def update_offer(
    uow: UnitOfWork,
    offer_id: uuid.UUID,
    data: OfferInput,
    actor: ActorContext | None = None,
    *,
    update_created_at: bool = False,
) -> uuid.UUID:
    with uow:
        result = _update_offer_in_uow(
            uow,
            offer_id,
            data,
            actor,
            update_created_at=update_created_at,
        )
        uow.commit()
        return result


def _set_offer_date(
    uow: UnitOfWork,
    offer: Offer,
    new_date: date,
    *,
    actor: ActorContext,
    now: datetime,
) -> bool:
    current = offer.created_at
    if current is None:
        return False
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    current_local = current.astimezone(ISTANBUL)
    if current_local.date() == new_date:
        return False
    old_label = current_local.strftime("%d.%m.%Y")
    offer.created_at = datetime.combine(
        new_date, time(12, 0), tzinfo=ISTANBUL
    ).astimezone(UTC)
    uow.offers.add_history(
        OfferHistory(
            id=uuid.uuid4(),
            offer_id=offer.id,
            old_status=offer.status,
            new_status=offer.status,
            note=(
                "Teklif tarihi değiştirildi: "
                f"{old_label} → {new_date:%d.%m.%Y}"
            ),
            changed_at=now,
            changed_by_name=actor.worker_name,
            changed_by_device=actor.device_name,
        )
    )
    return True


def update_offer_date(
    uow: UnitOfWork,
    offer_id: uuid.UUID,
    new_date: date,
    actor: ActorContext | None = None,
) -> None:
    actor = actor or ActorContext()
    now = datetime.now(UTC)
    with uow:
        offer = uow.offers.get_for_update(offer_id)
        if offer is None:
            raise NotFoundError("Teklif bulunamadı.")
        _set_offer_date(uow, offer, new_date, actor=actor, now=now)
        uow.commit()


def _update_offer_in_uow(
    uow: UnitOfWork,
    offer_id: uuid.UUID,
    data: OfferInput,
    actor: ActorContext | None = None,
    *,
    update_created_at: bool = False,
) -> uuid.UUID:
    actor = actor or ActorContext()
    now = datetime.now(UTC)
    if not data.items:
        raise ValidationError("En az bir ürün satırı gereklidir.")
    if not (Decimal(0) <= data.dealer_discount_percent <= Decimal(100)):
        raise ValidationError("Kart bayi indirimi %0 ile %100 arasında olmalıdır.")
    if not (
        Decimal(0) <= data.dealer_discount_cash_percent <= Decimal(100)
    ):
        raise ValidationError("Nakit bayi indirimi %0 ile %100 arasında olmalıdır.")
    _validate_totals_overrides(data)
    if data.extra_share_amount < 0:
        raise ValidationError("Ek hakediş negatif olamaz.")
    offer = uow.offers.get_for_update(offer_id)
    if offer is None:
        raise NotFoundError("Teklif bulunamadı.")
    if offer.status != OfferStatus.DRAFT.value:
        raise ValidationError("Yalnızca taslak teklif düzenlenebilir.")
    prepared = _prepare_items(uow, data)
    prepared = _apply_manual_totals(prepared, data)
    card_total_estimate = _estimate_card_total(
        prepared, data.card_total_override
    )
    commission_percent = Decimal(0)
    commission_source = "none"
    period = None
    commission_options: list[dict[str, object]] | None = None
    if data.payment_type is PaymentType.CARD:
        if not data.channel or not data.installment_count or not data.card_type:
            raise ValidationError(
                "Kart teklifi için kanal, taksit ve kart tipi zorunludur."
            )
        resolution = _resolve_commission_in_uow(
            uow,
            channel=data.channel,
            bank_id=data.bank_id,
            product_group=_require_single_commission_group(prepared),
            card_type=data.card_type,
            installment_count=data.installment_count,
            total=card_total_estimate,
            category_ids=[
                item.category_id
                for item in prepared
                if item.category_id is not None and not item.is_gift
            ],
        )
        commission_percent = resolution.commission_percent
        commission_source = resolution.commission_source
        period = resolution.period
        commission_options = [
            {"installment": installment, "percent": str(percent)}
            for installment, percent in resolution.options
        ]

    uow.offers.delete_items(offer_id)
    selected_bank_id = (
        data.bank_id if data.payment_type is PaymentType.CARD else None
    )
    bank = (
        uow.commissions.get_bank(selected_bank_id)
        if selected_bank_id is not None
        else None
    )
    if selected_bank_id is not None and bank is None:
        raise ValidationError("Seçilen banka bulunamadı.")
    offer.customer_name = _clean(data.customer_name)
    offer.customer_phone = _clean(data.customer_phone)
    offer.payment_type = data.payment_type.value
    offer.channel = data.channel.value if data.channel else None
    offer.bank_id = selected_bank_id
    offer.bank_name_snapshot = bank.name if bank is not None else None
    offer.card_network = _clean(data.card_network)
    offer.installment_count = data.installment_count
    offer.card_type = data.card_type.value if data.card_type else None
    offer.dealer_discount_percent = data.dealer_discount_percent
    offer.dealer_discount_cash_percent = data.dealer_discount_cash_percent
    offer.cash_total_override = data.cash_total_override
    offer.card_total_override = data.card_total_override
    offer.extra_share_amount = quantize_money(data.extra_share_amount)
    offer.extra_share_note = _clean(data.extra_share_note)
    offer.commission_period_id = period.id if period else None
    offer.commission_period_key_snapshot = period.period_key if period else None
    offer.commission_percent_snapshot = (
        commission_percent if data.payment_type is PaymentType.CARD else None
    )
    offer.commission_source = commission_source
    offer.commission_options_snapshot = commission_options
    offer.dealer_share_percent_snapshot = DEALER_SHARE_PERCENT
    extra_totals = _offer_totals(prepared)
    offer.pricing_version = "v2"
    offer.regular_total = extra_totals.regular_total
    offer.oliz_total = extra_totals.oliz_total
    offer.company_discount_total = extra_totals.company_discount_total
    offer.cost_total = extra_totals.cost_total
    offer.note = _clean(data.note)
    offer.updated_at = now
    items = _build_items(
        uow, offer, prepared, data, commission_percent, actor, now
    )
    uow.offers.add_items(items)
    totals = _totals(prepared, data, commission_percent)
    offer.cash_total = totals.cash_total
    offer.card_total = totals.card_total
    offer.selected_total = totals.selected_total
    if update_created_at and data.created_at is not None:
        new_date = data.created_at
        if new_date.tzinfo is None:
            new_date = new_date.replace(tzinfo=UTC)
        _set_offer_date(
            uow,
            offer,
            new_date.astimezone(ISTANBUL).date(),
            actor=actor,
            now=now,
        )
    uow.offers.save(offer)
    return offer.id


def refresh_offer_missing_costs(
    uow: UnitOfWork,
    offer_id: uuid.UUID,
    actor: ActorContext | None = None,
) -> int:
    """Fill only missing cost snapshots on an offer.

    Existing cost, price and stock data are never touched. If any missing line
    still has no product cost, the whole operation is rejected before writes.
    """
    actor = actor or ActorContext()
    now = datetime.now(UTC)
    with uow:
        offer = uow.offers.get_for_update(offer_id)
        if offer is None:
            raise NotFoundError("Teklif bulunamadı.")
        items = list(uow.offers.get_items(offer_id))
        missing = [
            item for item in items if item.cost_price_snapshot is None
        ]
        if not missing:
            raise ValidationError("Teklifte maliyeti eksik satır yok.")

        product_ids = [
            item.product_id for item in missing if item.product_id is not None
        ]
        products = {
            product.id: product
            for product in uow.products.get_by_ids(product_ids)
        }
        unresolved: list[str] = []
        resolved: list[tuple[OfferItem, Decimal]] = []
        for item in missing:
            product = (
                products.get(item.product_id)
                if item.product_id is not None
                else None
            )
            if product is None or product.cost_price is None:
                unresolved.append(item.product_name_snapshot)
                continue
            resolved.append((item, product.cost_price))
        if unresolved:
            raise ValidationError(
                "Şu ürünlerde hâlâ maliyet yok: " + ", ".join(unresolved)
            )

        parts: list[str] = []
        for item, cost in resolved:
            item.cost_price_snapshot = cost
            parts.append(f"{item.product_name_snapshot}: {cost}")
        offer.cost_total = quantize_money(
            sum(
                (item.cost_price_snapshot or Decimal(0)) * item.quantity
                for item in items
            )
        )
        offer.updated_at = now
        uow.offers.save(offer)
        uow.offers.add_history(
            OfferHistory(
                id=uuid.uuid4(),
                offer_id=offer.id,
                old_status=offer.status,
                new_status=offer.status,
                note="Eksik maliyet güncellendi: " + "; ".join(parts),
                changed_at=now,
                changed_by_name=actor.worker_name,
                changed_by_device=actor.device_name,
            )
        )
        uow.commit()
        return len(resolved)


def sync_offer_costs(
    uow: UnitOfWork,
    offer_id: uuid.UUID,
    actor: ActorContext | None = None,
) -> int:
    """Apply current product costs to an offer's cost snapshots on request."""
    actor = actor or ActorContext()
    now = datetime.now(UTC)
    with uow:
        offer = uow.offers.get_for_update(offer_id)
        if offer is None:
            raise NotFoundError("Teklif bulunamadı.")
        items = list(uow.offers.get_items(offer_id))
        product_ids = [
            item.product_id for item in items if item.product_id is not None
        ]
        products = {
            product.id: product
            for product in uow.products.get_by_ids(product_ids)
        }
        changed: list[OfferItem] = []
        for item in items:
            product = products.get(item.product_id)
            if (
                product is not None
                and product.cost_price is not None
                and item.cost_price_snapshot != product.cost_price
            ):
                item.cost_price_snapshot = product.cost_price
                changed.append(item)
        if not changed:
            raise ValidationError(
                "Teklif maliyetleri güncel ürün maliyetleriyle aynı."
            )
        offer.cost_total = quantize_money(
            sum(
                (item.cost_price_snapshot or Decimal(0)) * item.quantity
                for item in items
            )
        )
        offer.updated_at = now
        uow.offers.save(offer)
        uow.offers.add_history(
            OfferHistory(
                id=uuid.uuid4(),
                offer_id=offer.id,
                old_status=offer.status,
                new_status=offer.status,
                note=f"Teklif maliyetleri güncellendi ({len(changed)} satır).",
                changed_at=now,
                changed_by_name=actor.worker_name,
                changed_by_device=actor.device_name,
            )
        )
        uow.commit()
        return len(changed)


def delete_offer(
    uow: UnitOfWork,
    offer_id: uuid.UUID,
    actor: ActorContext | None = None,
) -> None:
    actor = actor or ActorContext()
    with uow:
        offer = uow.offers.get_for_update(offer_id)
        if offer is None:
            raise NotFoundError("Teklif bulunamadı.")
        if offer.converted_reservation_id is not None:
            close_offer_reservation_in_uow(
                uow,
                offer.converted_reservation_id,
                offer_id=offer.id,
                offer_number=offer.offer_number,
                actor=actor,
            )
        uow.offers.delete(offer_id)
        uow.commit()


def get_offer_detail(uow: UnitOfWork, offer_id: uuid.UUID) -> OfferDetail | None:
    with uow:
        offer = uow.offers.get(offer_id)
        if offer is None:
            return None
        return OfferDetail(
            offer=offer,
            items=tuple(uow.offers.get_items(offer_id)),
            history=tuple(uow.offers.get_history(offer_id)),
        )


def list_offers(
    uow: UnitOfWork,
    *,
    status: str | None = None,
    query: str | None = None,
    limit: int = 50,
    offset: int = 0,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
):
    with uow:
        offers, total = uow.offers.list(
            status=status,
            query=query,
            limit=limit,
            offset=offset,
            created_from=created_from,
            created_to=created_to,
        )
        items_by_offer = uow.offers.get_items_for_offers(
            [offer.id for offer in offers]
        )
        for offer in offers:
            offer.products_summary = _offer_products_summary(  # type: ignore[attr-defined]
                items_by_offer.get(offer.id, ())
            )
        return offers, total


def _offer_products_summary(items: object) -> str:
    parts: list[str] = []
    for item in items:  # type: ignore[union-attr]
        quantity = getattr(item, "quantity", 1) or 1
        name = getattr(item, "product_name_snapshot", "")
        if quantity > 1:
            parts.append(f"{name} ×{quantity}")
        else:
            parts.append(name)
    return " · ".join(parts)


def set_offer_status(
    uow: UnitOfWork,
    offer_id: uuid.UUID,
    target_status: str,
    *,
    note: str | None = None,
    actor: ActorContext | None = None,
) -> None:
    with uow:
        _set_offer_status_in_uow(
            uow, offer_id, target_status, note=note, actor=actor
        )
        uow.commit()


def _set_offer_status_in_uow(
    uow: UnitOfWork,
    offer_id: uuid.UUID,
    target_status: str,
    *,
    note: str | None = None,
    actor: ActorContext | None = None,
) -> None:
    actor = actor or ActorContext()
    now = datetime.now(UTC)
    offer = uow.offers.get_for_update(offer_id)
    if offer is None:
        raise NotFoundError("Teklif bulunamadı.")
    try:
        target = OfferStatus(target_status)
        current = OfferStatus(offer.status)
        ensure_status_transition(current, target)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    offer.status = target.value
    offer.updated_at = now
    uow.offers.save(offer)
    uow.offers.add_history(
        OfferHistory(
            id=uuid.uuid4(),
            offer_id=offer.id,
            old_status=current.value,
            new_status=target.value,
            note=_clean(note),
            changed_at=now,
            changed_by_name=actor.worker_name,
            changed_by_device=actor.device_name,
        )
    )


def convert_offer_to_reservation(
    uow: UnitOfWork,
    offer_id: uuid.UUID,
    actor: ActorContext | None = None,
) -> uuid.UUID:
    actor = actor or ActorContext()
    with uow:
        offer = uow.offers.get_for_update(offer_id)
        if offer is None:
            raise NotFoundError("Teklif bulunamadı.")
        if offer.converted_reservation_id is not None:
            return offer.converted_reservation_id
        if offer.status != OfferStatus.ACCEPTED.value:
            raise ValidationError("Yalnızca kabul edilmiş teklif rezervasyona dönüşür.")
        items = uow.offers.get_items(offer_id)
        reservation_items = []
        for item in items:
            if item.product_id is None:
                raise ValidationError(
                    "Ürünü silinmiş teklif satırı rezervasyona dönüştürülemez."
                )
            reservation_items.append(
                NewReservationItem(item.product_id, item.quantity)
            )
        customer_name = offer.customer_name or "Teklif müşterisi"
        note = f"Teklif #{offer.offer_number} dönüşümü"

        view = _create_reservation_in_uow(
            uow,
            customer_name=customer_name,
            items=reservation_items,
            note=note,
            actor=actor,
        )
        offer.converted_reservation_id = view.id
        uow.offers.save(offer)
        uow.commit()
    return view.id


def reserve_offer(
    uow: UnitOfWork,
    offer_id: uuid.UUID,
    actor: ActorContext | None = None,
) -> uuid.UUID:
    """Create a reservation from an offer and mark the offer accepted.

    This is the quick path from the offer detail screen. It is idempotent: an
    offer that already has a converted reservation returns the same id. The
    offer row is locked for the whole transaction, so concurrent clicks cannot
    create more than one reservation.
    """
    actor = actor or ActorContext()
    with uow:
        offer = uow.offers.get_for_update(offer_id)
        if offer is None:
            raise NotFoundError("Teklif bulunamadı.")
        if offer.converted_reservation_id is not None:
            return offer.converted_reservation_id
        if offer.status in (OfferStatus.LOST.value, OfferStatus.EXPIRED.value):
            raise ValidationError(
                "Kaybedilmiş veya geçersiz teklif rezervasyona dönüştürülemez."
            )
        items = uow.offers.get_items(offer_id)
        reservation_items: list[NewReservationItem] = []
        for item in items:
            if item.product_id is None:
                raise ValidationError(
                    "Ürünü silinmiş teklif satırı rezervasyona dönüştürülemez."
                )
            reservation_items.append(
                NewReservationItem(item.product_id, item.quantity)
            )
        if not reservation_items:
            raise ValidationError("Teklifte rezervasyona alınacak ürün yok.")
        customer_name = offer.customer_name or "Teklif müşterisi"
        offer_number = offer.offer_number
        note = f"Teklif #{offer_number} rezervasyonu"

        view = _create_reservation_in_uow(
            uow,
            customer_name=customer_name,
            items=reservation_items,
            note=note,
            actor=actor,
        )

        offer.converted_reservation_id = view.id
        if offer.status != OfferStatus.ACCEPTED.value:
            old_status = offer.status
            offer.status = OfferStatus.ACCEPTED.value
            uow.offers.add_history(
                OfferHistory(
                    id=uuid.uuid4(),
                    offer_id=offer.id,
                    old_status=old_status,
                    new_status=OfferStatus.ACCEPTED.value,
                    note=f"Rezervasyon açıldı: #{view.reservation_number}",
                    changed_at=datetime.now(UTC),
                    changed_by_name=actor.worker_name,
                    changed_by_device=actor.device_name,
                )
            )
        uow.offers.save(offer)
        uow.commit()
    return view.id


@dataclass(frozen=True)
class OfferSaleLinePreview:
    product_name: str
    quantity: int
    physical_stock: int

    @property
    def has_shortage(self) -> bool:
        return self.quantity > self.physical_stock


@dataclass(frozen=True)
class OfferSalePreview:
    lines: tuple[OfferSaleLinePreview, ...]
    shortages: tuple[OfferSaleLinePreview, ...]
    blocked_reason: str | None


def preview_offer_sale(uow: UnitOfWork, offer_id: uuid.UUID) -> OfferSalePreview:
    """Show open quantities and physical stock before quickly selling an offer."""
    with uow:
        offer = uow.offers.get(offer_id)
        if offer is None:
            raise NotFoundError("Teklif bulunamadı.")
        if offer.status in (OfferStatus.LOST.value, OfferStatus.EXPIRED.value):
            return OfferSalePreview(
                (),
                (),
                "Kaybedilmiş veya geçersiz teklif teslim edilemez.",
            )

        entries: list[tuple[uuid.UUID | None, str, int]] = []
        if offer.converted_reservation_id is not None:
            reservation_items = list(
                uow.reservations.get_items(offer.converted_reservation_id)
            )
            open_entries = [
                (
                    item.product_id,
                    item.product_name_snapshot,
                    item.quantity
                    - item.delivered_quantity
                    - item.cancelled_quantity,
                )
                for item in reservation_items
                if item.quantity
                - item.delivered_quantity
                - item.cancelled_quantity
                > 0
            ]
            if not open_entries:
                if reservation_items and all(
                    item.delivered_quantity == item.quantity
                    for item in reservation_items
                ):
                    return OfferSalePreview((), (), "Teklif zaten satılmış.")
                return OfferSalePreview(
                    (),
                    (),
                    "Teklifte teslim edilecek açık ürün bulunmuyor.",
                )
            entries = open_entries
        else:
            offer_items = list(uow.offers.get_items(offer_id))
            if not offer_items:
                return OfferSalePreview(
                    (),
                    (),
                    "Teklifte teslim edilecek açık ürün bulunmuyor.",
                )
            entries = [
                (item.product_id, item.product_name_snapshot, item.quantity)
                for item in offer_items
            ]

        if any(product_id is None for product_id, _, _ in entries):
            return OfferSalePreview(
                (), (), "Ürün kaydı silinmiş; teslimat yapılamaz."
            )

        quantities: dict[uuid.UUID, tuple[str, int]] = {}
        for product_id, product_name, quantity in entries:
            assert product_id is not None
            if product_id in quantities:
                existing_name, existing_quantity = quantities[product_id]
                quantities[product_id] = (
                    existing_name,
                    existing_quantity + quantity,
                )
            else:
                quantities[product_id] = (product_name, quantity)

        products = {
            product.id: product
            for product in uow.products.get_by_ids(list(quantities))
        }
        lines: list[OfferSaleLinePreview] = []
        shortages: list[OfferSaleLinePreview] = []
        for product_id, (product_name, quantity) in quantities.items():
            product = products.get(product_id)
            if product is None:
                return OfferSalePreview(
                    (), (), "Ürün kaydı silinmiş; teslimat yapılamaz."
                )
            line = OfferSaleLinePreview(
                product_name=product_name,
                quantity=quantity,
                physical_stock=int(product.physical_stock),
            )
            lines.append(line)
            if line.has_shortage:
                shortages.append(line)
        return OfferSalePreview(
            lines=tuple(lines),
            shortages=tuple(shortages),
            blocked_reason=None,
        )


def sell_offer(
    uow: UnitOfWork,
    offer_id: uuid.UUID,
    *,
    low_stock_reason: str | None = None,
    actor: ActorContext | None = None,
) -> uuid.UUID:
    """Create a reservation from the offer and immediately deliver all lines.

    Stock is reduced through the normal reservation delivery path so stock
    movements and reservation events stay consistent. Repeated clicks are
    idempotent per reservation line.
    """
    actor = actor or ActorContext()
    reason = _clean(low_stock_reason)
    with uow:
        offer = uow.offers.get(offer_id)
        if offer is None:
            raise NotFoundError("Teklif bulunamadı.")
        if offer.status in (OfferStatus.LOST.value, OfferStatus.EXPIRED.value):
            raise ValidationError(
                "Kaybedilmiş veya geçersiz teklif teslim edilemez."
            )
        offer_number = offer.offer_number

    reservation_id = reserve_offer(uow, offer_id, actor)
    with uow:
        if uow.reservations.get(reservation_id) is None:
            raise NotFoundError("Rezervasyon bulunamadı.")
        lines = uow.reservations.get_items(reservation_id)
        quantities: dict[uuid.UUID, int] = {}
        for line in lines:
            open_quantity = (
                line.quantity - line.delivered_quantity - line.cancelled_quantity
            )
            if open_quantity <= 0:
                continue
            if line.product_id is None:
                raise ValidationError(
                    "Ürün kaydı silinmiş; teslimat yapılamaz."
                )
            quantities[line.product_id] = (
                quantities.get(line.product_id, 0) + open_quantity
            )
        products = {
            product.id: product
            for product in uow.products.get_by_ids(list(quantities))
        }
        for product_id, quantity in quantities.items():
            product = products.get(product_id)
            if product is None:
                raise ValidationError(
                    "Ürün kaydı silinmiş; teslimat yapılamaz."
                )
            if quantity > product.physical_stock and reason is None:
                raise ValidationError(
                    "Fiziksel stok yetersiz; teslim için gerekçe girilmelidir."
                )
        actions = [
            (
                line.id,
                line.quantity - line.delivered_quantity - line.cancelled_quantity,
            )
            for line in lines
            if line.quantity - line.delivered_quantity - line.cancelled_quantity > 0
        ]
        if not actions:
            if lines and all(
                line.delivered_quantity == line.quantity for line in lines
            ):
                raise ValidationError("Teklif zaten satılmış.")
            raise ValidationError(
                "Teklifte teslim edilecek açık ürün bulunmuyor."
            )

    for line_id, quantity in actions:
        deliver_item(
            uow,
            line_id,
            quantity=quantity,
            idempotency_key=f"offer-sale:{offer_id}:{line_id}",
            low_stock_reason=reason,
            note=f"Teklif #{offer_number} hızlı satış",
            actor=actor,
            duplicate_message="Teklif zaten satılmış.",
        )
    return reservation_id


def _prepare_items(
    uow: UnitOfWork, data: OfferInput
) -> list[_PreparedItem]:
    products = {
        product.id: product
        for product in uow.products.get_by_ids(
            [item.product_id for item in data.items]
        )
    }
    categories: dict[uuid.UUID, object] = {}
    for product in products.values():
        category_id = getattr(product, "category_id", None)
        if category_id is not None and category_id not in categories:
            category = uow.products.get_category(category_id)
            if category is not None:
                categories[category_id] = category

    lines: list[BasketLine] = []
    product_by_key: dict[str, object] = {}
    category_by_key: dict[str, object] = {}
    pricing_by_key: dict[str, object] = {}
    group_by_key: dict[str, ProductCommissionGroup] = {}
    for index, item in enumerate(data.items):
        product = products.get(item.product_id)
        if product is None:
            raise ValidationError("Seçilen ürünlerden bazıları bulunamadı.")
        category = categories.get(getattr(product, "category_id", None))
        group_value = (
            getattr(category, "commission_group", "other")
            if category is not None
            else "other"
        )
        try:
            product_group = ProductCommissionGroup(group_value)
        except ValueError:
            product_group = ProductCommissionGroup.OTHER
        key = f"{index}:{product.id}"
        lines.append(
            BasketLine(
                key=key,
                product_id=str(product.id),
                category_id=(
                    str(product.category_id)
                    if getattr(product, "category_id", None)
                    else None
                ),
                quantity=item.quantity,
                regular_price=product.regular_price,
                website_price=normalize_website_price(
                    product.website_discounted_price
                ),
            )
        )
        product_by_key[key] = product
        category_by_key[key] = category
        pricing_by_key[key] = uow.dealer_pricing.get(product.id)
        group_by_key[key] = product_group

    preferences: dict[str, str] = {}
    for line, item in zip(lines, data.items, strict=True):
        if item.auto_campaign:
            preferences[line.key] = "auto"
        elif item.campaign_id is not None:
            preferences[line.key] = str(item.campaign_id)
        else:
            preferences[line.key] = "none"

    campaign_definitions = _active_basket_campaigns(
        uow,
        [str(item.product_id) for item in data.items],
        [
            str(product.category_id)
            for product in products.values()
            if getattr(product, "category_id", None) is not None
        ],
    )
    payment_context = PaymentContext(
        payment_type=data.payment_type.value,
        channel=data.channel.value if data.channel is not None else None,
        bank_id=str(data.bank_id) if data.bank_id is not None else None,
        card_type=(
            data.card_type.value if data.card_type is not None else None
        ),
        card_network=data.card_network,
        installment_count=data.installment_count,
    )
    resolution = resolve_basket(
        lines,
        campaign_definitions,
        preferences=preferences,
        payment=payment_context,
    )
    campaign_resolution = resolve_basket(
        lines,
        campaign_definitions,
        preferences={line.key: "auto" for line in lines},
        payment=payment_context,
        include_oliz=False,
    )
    campaign_by_id = {
        campaign.campaign_id: campaign for campaign in campaign_definitions
    }

    prepared: list[_PreparedItem] = []
    for line, item in zip(lines, data.items, strict=True):
        product = product_by_key[line.key]
        category = category_by_key[line.key]
        pricing = pricing_by_key[line.key]
        product_group = group_by_key[line.key]
        benefit = resolution.lines[line.key]
        regular_price = getattr(product, "regular_price", None)
        oliz_price = normalize_website_price(
            getattr(product, "website_discounted_price", None)
        )
        company = _company_from_benefit(
            benefit,
            campaign_by_id,
            product,
            item,
        )
        campaign_benefit = campaign_resolution.lines[line.key]
        best_campaign = (
            _company_from_benefit(
                campaign_benefit,
                campaign_by_id,
                product,
                item,
            )
            if campaign_benefit.source == "campaign"
            else None
        )
        campaign_version_id = None
        campaign_snapshot = None
        if company is not None and company.source is CompanyDiscountSource.CAMPAIGN:
            campaign_snapshot = company.snapshot
            if campaign_snapshot is not None and campaign_snapshot.get("version_id"):
                campaign_version_id = uuid.UUID(
                    str(campaign_snapshot["version_id"])
                )
            layers = OfferPriceLayers(
                cost_price=getattr(product, "cost_price", None),
                regular_price=regular_price,
                website_price=None,
                campaign_price=company.price,
                campaign_name=company.campaign_name,
                campaign_gift_present=item.gift_present,
            )
        elif company is not None and company.source is CompanyDiscountSource.OLIZ:
            layers = OfferPriceLayers(
                cost_price=getattr(product, "cost_price", None),
                regular_price=regular_price,
                website_price=company.price,
            )
        else:
            layers = OfferPriceLayers(
                cost_price=getattr(product, "cost_price", None),
                regular_price=regular_price,
                website_price=None,
            )
        prepared.append(
            _PreparedItem(
                product=product,
                input=item,
                layers=layers,
                pricing=pricing,
                dealer_discount=data.dealer_discount_percent,
                dealer_discount_cash=data.dealer_discount_cash_percent,
                product_group=product_group,
                category_id=getattr(product, "category_id", None),
                campaign_version_id=campaign_version_id,
                campaign_snapshot=campaign_snapshot,
                company=company,
                best_campaign=best_campaign,
                regular_price=regular_price,
                oliz_price=oliz_price,
                cost_price=getattr(product, "cost_price", None),
            )
        )
    payable_total = _totals(prepared, data, Decimal(0)).selected_total
    prepared.extend(
        _prepared_gifts(
            uow,
            data,
            lines,
            campaign_definitions,
            preferences,
            payment_context,
            products,
            payable_total=payable_total,
        )
    )
    return prepared


def _prepared_gifts(
    uow: UnitOfWork,
    data: OfferInput,
    lines: Sequence[BasketLine],
    campaigns: Sequence[BasketCampaign],
    preferences: dict[str, str],
    payment: PaymentContext,
    products: dict[uuid.UUID, object],
    *,
    payable_total: Decimal,
) -> list[_PreparedItem]:
    gifts = eligible_gift_campaigns(
        lines,
        campaigns,
        preferences=preferences,
        payment=payment,
        payable_total=payable_total,
    )
    if not gifts:
        return []
    declined_optional = any(
        item.gift_present is False for item in data.items
    )
    selected = [
        gift
        for gift in gifts
        if not (gift.optional and declined_optional)
    ]
    missing_ids = [
        uuid.UUID(gift.product_id)
        for gift in selected
        if uuid.UUID(gift.product_id) not in products
    ]
    if missing_ids:
        for product in uow.products.get_by_ids(missing_ids):
            products[product.id] = product
    prepared: list[_PreparedItem] = []
    for gift in selected:
        product = products.get(uuid.UUID(gift.product_id))
        if product is None:
            continue
        category = (
            uow.products.get_category(product.category_id)
            if getattr(product, "category_id", None)
            else None
        )
        group_value = (
            getattr(category, "commission_group", "other")
            if category is not None
            else "other"
        )
        try:
            product_group = ProductCommissionGroup(group_value)
        except ValueError:
            product_group = ProductCommissionGroup.OTHER
        regular = getattr(product, "regular_price", None)
        website = normalize_website_price(
            getattr(product, "website_discounted_price", None)
        )
        list_price = (
            quantize_money(regular)
            if regular is not None
            else Decimal("0.00")
        )
        if gift.gift_price is not None:
            final_price = quantize_money(gift.gift_price)
        else:
            final_price = Decimal("0.00")
        final_price = max(final_price, Decimal("0.00"))
        if list_price > 0 and final_price > list_price:
            final_price = list_price
        discount = quantize_money(max(list_price - final_price, Decimal(0)))
        snapshot = {
            "campaign_id": gift.campaign_id,
            "version_id": gift.version_id,
            "version_no": gift.version_no,
            "name": gift.campaign_name,
            "campaign_type": "gift",
            "is_gift": True,
            "gift_description": gift.description,
            "campaign_base_price": str(list_price),
            "campaign_price": str(final_price),
            "campaign_discount_amount": str(discount),
            "final_price": str(final_price),
            "warning": None,
        }
        prepared.append(
            _PreparedItem(
                product=product,
                input=OfferItemInput(
                    product_id=product.id,
                    quantity=gift.quantity,
                    is_gift=True,
                    unit_price_cash=final_price,
                    unit_price_card=final_price,
                ),
                layers=OfferPriceLayers(
                    cost_price=getattr(product, "cost_price", None),
                    regular_price=regular,
                    website_price=None,
                    campaign_price=list_price,
                    campaign_name=gift.campaign_name,
                    campaign_gift_present=True,
                ),
                pricing=None,
                dealer_discount=Decimal(0),
                dealer_discount_cash=Decimal(0),
                product_group=product_group,
                category_id=getattr(product, "category_id", None),
                campaign_version_id=uuid.UUID(gift.version_id),
                campaign_snapshot=snapshot,
                company=CompanyPriceCandidate(
                    source=CompanyDiscountSource.CAMPAIGN,
                    price=list_price,
                    discount_amount=discount,
                    share_amount=discount,
                    campaign_id=gift.campaign_id,
                    campaign_name=gift.campaign_name,
                    campaign_discount_amount=discount,
                    campaign_base_price=list_price,
                    campaign_price=final_price,
                    snapshot=snapshot,
                ),
                best_campaign=None,
                regular_price=regular,
                oliz_price=website,
                cost_price=getattr(product, "cost_price", None),
                is_gift=True,
            )
        )
    return prepared


def _active_basket_campaigns(
    uow: UnitOfWork,
    product_ids: Sequence[str],
    category_ids: Sequence[str],
) -> list[BasketCampaign]:
    parsed_products = [
        uuid.UUID(value) for value in dict.fromkeys(product_ids) if value
    ]
    parsed_categories = [
        uuid.UUID(value) for value in dict.fromkeys(category_ids) if value
    ]
    rows = uow.campaigns.active_for_basket(
        parsed_products,
        parsed_categories,
        as_of=datetime.now(UTC),
    )
    if not rows:
        return []
    links_by_version = uow.campaigns.get_version_products_for_versions(
        [version.id for _campaign, version in rows]
    )
    definitions: list[BasketCampaign] = []
    for campaign, version in rows:
        try:
            contract = _contract_from_row(
                version, links_by_version.get(version.id, ())
            )
        except (TypeError, ValueError):
            continue
        definitions.append(
            BasketCampaign(
                campaign_id=str(campaign.id),
                version_id=str(version.id),
                name=version.name,
                version_no=version.version_no,
                contract=contract,
            )
        )
    return definitions


def _company_from_benefit(
    benefit: object,
    campaign_by_id: dict[str, BasketCampaign],
    product: object,
    item: OfferItemInput,
) -> CompanyPriceCandidate | None:
    source = getattr(benefit, "source", "none")
    if source == "campaign":
        campaign_id = getattr(benefit, "campaign_id", None)
        campaign = campaign_by_id.get(str(campaign_id)) if campaign_id else None
        if campaign is None:
            return regular_candidate(getattr(product, "regular_price", None))
        final_price = getattr(benefit, "final_price", None)
        base_price = getattr(benefit, "base_price", None)
        price = final_price if final_price is not None else base_price
        if price is None:
            return regular_candidate(getattr(product, "regular_price", None))
        return CompanyPriceCandidate(
            source=CompanyDiscountSource.CAMPAIGN,
            price=quantize_money(price),
            discount_amount=quantize_money(
                getattr(benefit, "unit_discount", Decimal(0))
            ),
            share_amount=quantize_money(
                getattr(benefit, "unit_share", Decimal(0))
            ),
            campaign_id=str(campaign_id),
            campaign_name=getattr(benefit, "campaign_name", None),
            campaign_discount_amount=quantize_money(
                getattr(benefit, "unit_discount", Decimal(0))
            ),
            campaign_base_price=getattr(benefit, "campaign_base_price", None),
            campaign_price=getattr(benefit, "campaign_price", None),
            warning=getattr(benefit, "warning", None),
            snapshot=_snapshot_for_benefit(campaign, benefit, item),
        )
    if source == "oliz":
        final_price = getattr(benefit, "final_price", None)
        base_price = getattr(benefit, "base_price", None)
        price = final_price if final_price is not None else base_price
        if price is None:
            return regular_candidate(getattr(product, "regular_price", None))
        return CompanyPriceCandidate(
            source=CompanyDiscountSource.OLIZ,
            price=quantize_money(price),
            discount_amount=quantize_money(
                getattr(benefit, "unit_discount", Decimal(0))
            ),
            share_amount=quantize_money(
                getattr(benefit, "unit_share", Decimal(0))
            ),
        )
    return regular_candidate(getattr(product, "regular_price", None))


def _snapshot_for_benefit(
    campaign: BasketCampaign,
    benefit: object,
    item: OfferItemInput,
) -> dict[str, object]:
    contract = campaign.contract
    discount_value = getattr(benefit, "discount_value", None)
    campaign_base_price = getattr(benefit, "campaign_base_price", None)
    campaign_price = getattr(benefit, "campaign_price", None)
    warning = getattr(benefit, "warning", None)
    return {
        "campaign_id": campaign.campaign_id,
        "version_id": campaign.version_id,
        "version_no": campaign.version_no,
        "name": campaign.name,
        "description": contract.description,
        "gift_description": contract.gift_description,
        "campaign_type": contract.campaign_type.value,
        "base_price_type": contract.base_price_type.value,
        "discount_type": getattr(benefit, "discount_type", None),
        "discount_value": (
            str(discount_value) if discount_value is not None else None
        ),
        "gift_present": bool(item.gift_present),
        "campaign_base_price": (
            str(campaign_base_price)
            if campaign_base_price is not None
            else None
        ),
        "campaign_price": (
            str(campaign_price) if campaign_price is not None else None
        ),
        "campaign_discount_amount": str(
            quantize_money(getattr(benefit, "unit_discount", Decimal(0)))
        ),
        "final_price": (
            str(campaign_price) if campaign_price is not None else None
        ),
        "is_flat_allocation": bool(
            getattr(benefit, "is_flat_allocation", False)
        ),
        "warning": warning,
    }


@dataclass(frozen=True)
class LineCampaignPreview:
    key: str
    source: str
    campaign_id: str | None
    campaign_name: str | None
    price: Decimal
    discount_amount: Decimal
    share_amount: Decimal
    discount_type: str | None = None
    discount_value: Decimal | None = None
    gift_description: str | None = None
    is_basket: bool = False


@dataclass(frozen=True)
class OfferLinePreview:
    product_id: str
    product_name: str
    regular_price: Decimal | None
    oliz_price: Decimal | None
    cost_price: Decimal | None
    previews: dict[str, LineCampaignPreview]


def preview_offer_line(
    uow: UnitOfWork,
    product_id: uuid.UUID,
    *,
    dealer_discount_percent: Decimal,
    dealer_discount_cash_percent: Decimal,
    gift_present: bool | None = None,
) -> OfferLinePreview | None:
    """Return campaign/Oliz previews for one product in the offer basket."""
    del dealer_discount_percent, dealer_discount_cash_percent, gift_present
    with uow:
        product = uow.products.get_by_id(product_id)
        if product is None:
            return None
        product_category_id = getattr(product, "category_id", None)
        regular_price = getattr(product, "regular_price", None)
        oliz_price = normalize_website_price(
            getattr(product, "website_discounted_price", None)
        )
        cost_price = getattr(product, "cost_price", None)
        campaign_definitions = _active_basket_campaigns(
            uow,
            [str(product.id)],
            [str(product_category_id)] if product_category_id else [],
        )
    line = BasketLine(
        key="preview",
        product_id=str(product_id),
        category_id=str(product_category_id) if product_category_id else None,
        quantity=1,
        regular_price=regular_price,
        website_price=oliz_price,
    )
    campaign_by_id = {
        campaign.campaign_id: campaign for campaign in campaign_definitions
    }
    previews: dict[str, LineCampaignPreview] = {}
    none_resolution = resolve_basket(
        [line], campaign_definitions, preferences={"preview": "none"}
    )
    previews["none"] = _line_preview_from_benefit(
        none_resolution.lines["preview"],
        "none",
        campaign_by_id,
    )
    auto_resolution = resolve_basket(
        [line], campaign_definitions, preferences={"preview": "auto"}
    )
    previews["auto"] = _line_preview_from_benefit(
        auto_resolution.lines["preview"],
        "auto",
        campaign_by_id,
    )
    for campaign in campaign_definitions:
        forced_resolution = resolve_basket(
            [line],
            campaign_definitions,
            preferences={"preview": campaign.campaign_id},
            include_oliz=False,
        )
        benefit = forced_resolution.lines["preview"]
        if (
            benefit.source == "campaign"
            and benefit.campaign_id == campaign.campaign_id
        ):
            previews[campaign.campaign_id] = _line_preview_from_benefit(
                benefit,
                campaign.campaign_id,
                campaign_by_id,
            )
        elif campaign.contract.one_time_links and _campaign_reaches_line(
            campaign, line
        ):
            base_price, _warning = _line_base_price(line, campaign.contract)
            previews[campaign.campaign_id] = LineCampaignPreview(
                key=campaign.campaign_id,
                source="campaign",
                campaign_id=campaign.campaign_id,
                campaign_name=campaign.name,
                price=base_price or Decimal(0),
                discount_amount=Decimal(0),
                share_amount=Decimal(0),
                discount_type=(
                    campaign.contract.discount_type.value
                    if campaign.contract.discount_type
                    else None
                ),
                discount_value=campaign.contract.discount_value,
                gift_description=campaign.contract.gift_description,
                is_basket=True,
            )
    return OfferLinePreview(
        product_id=str(product.id),
        product_name=product.name,
        regular_price=regular_price,
        oliz_price=oliz_price,
        cost_price=cost_price,
        previews=previews,
    )


def _line_preview_from_benefit(
    benefit: object,
    key: str,
    campaign_by_id: dict[str, BasketCampaign],
) -> LineCampaignPreview:
    campaign_id = getattr(benefit, "campaign_id", None)
    campaign = campaign_by_id.get(str(campaign_id)) if campaign_id else None
    final_price = getattr(benefit, "final_price", None)
    base_price = getattr(benefit, "base_price", None)
    if final_price is not None:
        price = final_price
    elif base_price is not None:
        price = base_price
    else:
        price = Decimal(0)
    return LineCampaignPreview(
        key=key,
        source=getattr(benefit, "source", "none"),
        campaign_id=campaign_id,
        campaign_name=getattr(benefit, "campaign_name", None),
        price=price,
        discount_amount=getattr(benefit, "unit_discount", Decimal(0)),
        share_amount=getattr(benefit, "unit_share", Decimal(0)),
        discount_type=getattr(benefit, "discount_type", None),
        discount_value=getattr(benefit, "discount_value", None),
        gift_description=(
            campaign.contract.gift_description if campaign is not None else None
        ),
        is_basket=bool(getattr(benefit, "is_flat_allocation", False)),
    )


def _campaign_reaches_line(
    campaign: BasketCampaign, line: BasketLine
) -> bool:
    links = (
        campaign.contract.qualifying_links
        + campaign.contract.explicit_benefit_links
        + campaign.contract.legacy_benefit_links
    )
    for link in links:
        if link.product_id is not None and link.product_id == line.product_id:
            return True
        if link.category_id is not None and link.category_id == line.category_id:
            return True
    return False


def _line_base_price(
    line: BasketLine, contract: object
) -> tuple[Decimal | None, str | None]:
    base_type = getattr(contract, "base_price_type", None)
    if base_type is not None and getattr(base_type, "value", None) == "website_discounted":
        if line.website_price is not None:
            return line.website_price, None
        return line.regular_price, "Oliz fiyatı tanımlı değil; normal fiyat kullanıldı."
    return line.regular_price, None


def _build_items(
    uow: UnitOfWork,
    offer: Offer,
    prepared: list[_PreparedItem],
    data: OfferInput,
    commission_percent: Decimal,
    actor: ActorContext,
    now: datetime,
) -> list[OfferItem]:
    target = uow.commissions.get_profit_target(
        scope_type="global", scope_id=None, as_of=now
    )
    target_type = (
        ProfitTargetType(target.target_type) if target is not None else None
    )
    target_value = target.target_value if target is not None else None
    rows: list[OfferItem] = []
    for position, prepared_item in enumerate(prepared):
        quote = quote_offer_item(
            prepared_item.layers,
            quantity=prepared_item.input.quantity,
            dealer_discount_percent=prepared_item.dealer_discount,
            dealer_discount_cash_percent=prepared_item.dealer_discount_cash,
            commission_percent=commission_percent,
            target_type=target_type,
            target_value=target_value,
            cash_floor=getattr(prepared_item.pricing, "cash_floor_price", None),
            card_floor=getattr(prepared_item.pricing, "card_floor_price", None),
            unit_price_cash=prepared_item.input.unit_price_cash,
            unit_price_card=prepared_item.input.unit_price_card,
        )
        product = prepared_item.product
        company = prepared_item.company
        rows.append(
            OfferItem(
                id=uuid.uuid4(),
                offer_id=offer.id,
                product_id=product.id,
                product_name_snapshot=product.name,
                quantity=prepared_item.input.quantity,
                regular_price_snapshot=prepared_item.regular_price,
                website_price_snapshot=prepared_item.oliz_price,
                cost_price_snapshot=prepared_item.cost_price,
                campaign_version_id=prepared_item.campaign_version_id,
                campaign_name_snapshot=prepared_item.layers.campaign_name,
                campaign_snapshot=prepared_item.campaign_snapshot,
                campaign_gift_present=prepared_item.layers.campaign_gift_present,
                base_price_used=quote.base_price,
                cash_floor_price_snapshot=getattr(
                    prepared_item.pricing, "cash_floor_price", None
                ),
                card_floor_price_snapshot=getattr(
                    prepared_item.pricing, "card_floor_price", None
                ),
                company_discount_source=(
                    company.source.value if company is not None else "none"
                ),
                company_discount_amount=(
                    company.discount_amount if company is not None else Decimal(0)
                ),
                company_share_amount=(
                    company.share_amount if company is not None else Decimal(0)
                ),
                campaign_discount_amount=(
                    company.campaign_discount_amount
                    if company is not None
                    else None
                ),
                campaign_base_price=(
                    company.campaign_base_price if company is not None else None
                ),
                campaign_price=(
                    company.campaign_price if company is not None else None
                ),
                dealer_discount_percent=prepared_item.dealer_discount,
                dealer_discount_cash_percent=prepared_item.dealer_discount_cash,
                suggested_cash_price=quote.suggested_cash_price,
                suggested_card_price=quote.suggested_card_price,
                unit_price_cash=quote.unit_price_cash,
                unit_price_card=quote.unit_price_card,
                line_total_cash=quote.line_total_cash,
                line_total_card=quote.line_total_card,
                warning_text=(
                    "Hediye ürün"
                    if prepared_item.is_gift
                    else (
                        "; ".join(
                            dict.fromkeys(
                                [
                                    *quote.warnings,
                                    *(
                                        [company.warning]
                                        if company is not None
                                        and company.warning
                                        else []
                                    ),
                                ]
                            )
                        )
                        or None
                    )
                ),
                position=position,
            )
        )
    return rows


def _totals(
    prepared: list[_PreparedItem],
    data: OfferInput,
    commission_percent: Decimal,
) -> object:
    quotes = []
    for item in prepared:
        quotes.append(
            quote_offer_item(
                item.layers,
                quantity=item.input.quantity,
                dealer_discount_percent=item.dealer_discount,
                dealer_discount_cash_percent=item.dealer_discount_cash,
                commission_percent=commission_percent,
                target_type=None,
                target_value=None,
                cash_floor=getattr(item.pricing, "cash_floor_price", None),
                card_floor=getattr(item.pricing, "card_floor_price", None),
                unit_price_cash=item.input.unit_price_cash,
                unit_price_card=item.input.unit_price_card,
            )
        )
    computed = summarize_offer(quotes, data.payment_type)
    cash_total = (
        quantize_money(data.cash_total_override)
        if data.cash_total_override is not None
        else computed.cash_total
    )
    card_total = (
        quantize_money(data.card_total_override)
        if data.card_total_override is not None
        else computed.card_total
    )
    selected_total = (
        cash_total
        if data.payment_type is PaymentType.CASH
        else card_total
    )
    return OfferTotals(
        cash_total=cash_total,
        card_total=card_total,
        selected_total=selected_total,
    )


@dataclass(frozen=True)
class _OfferTotals:
    regular_total: Decimal
    oliz_total: Decimal
    company_discount_total: Decimal
    cost_total: Decimal


def _offer_totals(prepared: list[_PreparedItem]) -> _OfferTotals:
    regular_total = Decimal(0)
    oliz_total = Decimal(0)
    company_discount_total = Decimal(0)
    cost_total = Decimal(0)
    for item in prepared:
        quantity = item.input.quantity
        if item.regular_price is not None:
            regular_total += item.regular_price * quantity
        if item.oliz_price is not None:
            oliz_total += item.oliz_price * quantity
        if item.company is not None:
            company_discount_total += item.company.discount_amount * quantity
        if item.cost_price is not None:
            cost_total += item.cost_price * quantity
    return _OfferTotals(
        regular_total=quantize_money(regular_total),
        oliz_total=quantize_money(oliz_total),
        company_discount_total=quantize_money(company_discount_total),
        cost_total=quantize_money(cost_total),
    )


def _product_group_for(product: object) -> ProductCommissionGroup:
    group = getattr(product, "commission_group", None)
    if group is None:
        category = getattr(product, "category", None)
        group = getattr(category, "commission_group", "other") if category else "other"
    try:
        return ProductCommissionGroup(group)
    except ValueError:
        return ProductCommissionGroup.OTHER


def _require_single_commission_group(
    prepared: list[_PreparedItem],
) -> ProductCommissionGroup:
    """Return the single commission group for a card basket.

    A card offer stores one commission_percent_snapshot, so a basket that
    mixes product groups (for example a klima and a TV) cannot be charged
    with a single rate. Reject it instead of pricing every line with the
    first line's group.
    """
    groups = tuple(
        dict.fromkeys(
            item.product_group for item in prepared if not item.is_gift
        )
    )
    if len(groups) > 1:
        raise ValidationError(
            "Bu sepet farklı komisyon gruplarında ürünler içerdiği için "
            "tek komisyon oranı hesaplanamaz. Sepeti tek ürün grubuna göre ayırın."
        )
    return groups[0]


def _validate_totals_overrides(data: OfferInput) -> None:
    for label, value in (
        ("Nakit toplam", data.cash_total_override),
        ("Kart toplam", data.card_total_override),
    ):
        if value is not None and value < 0:
            raise ValidationError(f"{label} negatif olamaz.")


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None
