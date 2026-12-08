from __future__ import annotations

from bayios.application.tabular import ColumnSpec, SheetSpec, write_xlsx
from bayios.domain.offers import OFFER_STATUS_LABELS, PAYMENT_TYPE_LABELS

from .reporting import ISTANBUL, FeasibilityReport


def export_feasibility_xlsx(
    report: FeasibilityReport,
    *,
    period_label: str,
    status_label: str,
) -> bytes:
    generated = report.generated_at.astimezone(ISTANBUL).strftime("%d.%m.%Y %H:%M")
    group_label = "Aylık" if report.group_by == "month" else "Günlük"
    info = SheetSpec(
        title="Bilgi",
        columns=(
            ColumnSpec("Alan", "field", "text", 24),
            ColumnSpec("Değer", "value", "text", 60),
        ),
        rows=(
            {"field": "Rapor", "value": "Teklif Fizibilitesi"},
            {"field": "Dönem", "value": period_label},
            {"field": "Durum", "value": status_label},
            {"field": "Gruplama", "value": group_label},
            {"field": "Oluşturma", "value": generated},
        ),
    )
    summary_rows: list[dict[str, object]] = []
    for group in report.groups:
        summary_rows.append(
            {
                "period": group.label,
                "offer_count": group.totals.offer_count,
                "sale": group.totals.total_sale,
                "commission": group.totals.total_commission,
                "campaign_share": group.totals.total_campaign_share,
                "oliz_share": group.totals.total_oliz_share,
                "extra_share": group.totals.total_extra_share,
                "cost": group.totals.total_cost,
                "profit": group.totals.total_profit,
                "margin": group.totals.margin_percent,
                "missing_cost": group.totals.missing_cost_count,
                "manual_adjustment": group.totals.manual_adjustment,
            }
        )
    summary_rows.append(
        {
            "period": "TOPLAM",
            "offer_count": report.totals.offer_count,
            "sale": report.totals.total_sale,
            "commission": report.totals.total_commission,
            "campaign_share": report.totals.total_campaign_share,
            "oliz_share": report.totals.total_oliz_share,
            "extra_share": report.totals.total_extra_share,
            "cost": report.totals.total_cost,
            "profit": report.totals.total_profit,
            "margin": report.totals.margin_percent,
            "missing_cost": report.totals.missing_cost_count,
            "manual_adjustment": report.totals.manual_adjustment,
        }
    )
    summary = SheetSpec(
        title="Özet",
        columns=(
            ColumnSpec("Dönem", "period", "text", 16),
            ColumnSpec("Teklif", "offer_count", "int", 10),
            ColumnSpec("Satış", "sale", "money", 16),
            ColumnSpec("Komisyon", "commission", "money", 14),
            ColumnSpec("Kampanya Hakedişi", "campaign_share", "money", 18),
            ColumnSpec("Oliz Hakedişi", "oliz_share", "money", 14),
            ColumnSpec("Ek Hakediş", "extra_share", "money", 14),
            ColumnSpec("Maliyet", "cost", "money", 14),
            ColumnSpec("Kâr", "profit", "money", 14),
            ColumnSpec("Marj %", "margin", "percent", 12),
            ColumnSpec("Eksik Maliyet", "missing_cost", "int", 14),
            ColumnSpec("Manuel Fark", "manual_adjustment", "money", 14),
        ),
        rows=summary_rows,
    )
    detail_rows = [
        {
            "date": row.local_date,
            "offer_number": row.offer.offer_number,
            "customer": row.offer.customer_name or "",
            "status": OFFER_STATUS_LABELS.get(
                row.offer.status, row.offer.status
            ),
            "payment": PAYMENT_TYPE_LABELS.get(
                row.offer.payment_type, row.offer.payment_type
            ),
            "sale": row.offer.selected_total,
            "commission": row.summary.total_commission_amount,
            "campaign_share": row.summary.total_campaign_share,
            "oliz_share": row.summary.total_oliz_share,
            "extra_share": row.summary.extra_share,
            "extra_share_note": row.offer.extra_share_note or "",
            "cost": row.summary.total_cost,
            "revenue": row.summary.total_revenue,
            "profit": row.summary.total_profit,
            "margin": row.summary.margin_percent,
            "manual_adjustment": row.summary.manual_adjustment,
            "warning": "Maliyet eksik" if row.summary.has_missing_cost else "",
        }
        for row in report.rows
    ]
    details = SheetSpec(
        title="Teklifler",
        columns=(
            ColumnSpec("Tarih", "date", "date", 12),
            ColumnSpec("Teklif No", "offer_number", "int", 12),
            ColumnSpec("Müşteri", "customer", "text", 26),
            ColumnSpec("Durum", "status", "text", 14),
            ColumnSpec("Ödeme", "payment", "text", 12),
            ColumnSpec("Satış", "sale", "money", 16),
            ColumnSpec("Komisyon", "commission", "money", 14),
            ColumnSpec("Kampanya Hakedişi", "campaign_share", "money", 18),
            ColumnSpec("Oliz Hakedişi", "oliz_share", "money", 14),
            ColumnSpec("Ek Hakediş", "extra_share", "money", 14),
            ColumnSpec("Ek Hakediş Notu", "extra_share_note", "text", 24),
            ColumnSpec("Maliyet", "cost", "money", 14),
            ColumnSpec("Gelir", "revenue", "money", 14),
            ColumnSpec("Kâr", "profit", "money", 14),
            ColumnSpec("Marj %", "margin", "percent", 12),
            ColumnSpec("Manuel Fark", "manual_adjustment", "money", 14),
            ColumnSpec("Uyarı", "warning", "text", 20),
        ),
        rows=detail_rows,
    )
    return write_xlsx((info, summary, details), include_instructions=False)
