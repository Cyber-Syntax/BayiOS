from __future__ import annotations

import json
import math
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated
from urllib.parse import urlencode, urlparse

from fastapi import APIRouter, Form, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from bayios.application.campaigns import (
    CampaignInput,
    CampaignProductInput,
    archive_campaign,
    create_campaign,
    get_campaign_detail,
    list_campaigns,
    update_campaign,
)
from bayios.application.campaigns.io import (
    export_campaign_products_xlsx,
    export_campaigns_xlsx,
)
from bayios.application.campaigns.json_io import (
    export_campaign_detail_json,
    export_campaigns_json,
)
from bayios.application.dealer_pricing import (
    get_default_dealer_discount,
    update_default_dealer_discount,
)
from bayios.application.errors import NotFoundError, ValidationError
from bayios.application.products import get_product, search_products
from bayios.application.products.codes import resolve_product_codes
from bayios.application.tabular import parse_decimal
from bayios.domain.campaigns import (
    BASE_PRICE_TYPE_LABELS,
    CAMPAIGN_TYPE_LABELS,
    DISCOUNT_TYPE_LABELS,
    PRODUCT_RELATION_TYPE_LABELS,
    BasePriceType,
    CampaignPaymentCondition,
    CampaignType,
    DiscountType,
    ProductRelationType,
)
from bayios.domain.commissions import (
    CARD_NETWORKS,
    CARD_TYPE_LABELS,
    CHANNEL_LABELS,
    CardType,
    PaymentChannel,
)
from bayios.web.deps import ActorDep, UnitOfWorkDep
from bayios.web.downloads import attachment_headers
from bayios.web.templating import templates

router = APIRouter(prefix="/campaigns", tags=["campaigns"])

TYPE_FILTERS = (("", "Tümü"),) + tuple(
    (campaign_type.value, CAMPAIGN_TYPE_LABELS[campaign_type])
    for campaign_type in CampaignType
)
STATE_FILTERS = (
    ("active", "Aktif / Yaklaşan"),
    ("history", "Geçmiş"),
    ("", "Tümü"),
)
TYPE_OPTIONS = tuple(
    (campaign_type.value, CAMPAIGN_TYPE_LABELS[campaign_type])
    for campaign_type in CampaignType
)
BASE_PRICE_OPTIONS = tuple(
    (base.value, BASE_PRICE_TYPE_LABELS[base]) for base in BasePriceType
)
DISCOUNT_TYPE_OPTIONS = tuple(
    (discount.value, DISCOUNT_TYPE_LABELS[discount]) for discount in DiscountType
)
RELATION_TYPE_OPTIONS = tuple(
    (relation.value, PRODUCT_RELATION_TYPE_LABELS[relation])
    for relation in ProductRelationType
)
GIFT_BASE_PRICE_OPTIONS = (("", "Varsayılan"),) + BASE_PRICE_OPTIONS
MAX_FORM_FIELDS = 30_000
MAX_CAMPAIGN_PRODUCTS = 2_000
TEXT_FIELDS = (
    "name",
    "description",
    "campaign_type",
    "starts_at",
    "ends_at",
    "base_price_type",
    "discount_type",
    "discount_value",
    "gift_description",
    "gift_yes_base_price_type",
    "gift_no_base_price_type",
    "employee_note",
    "exclusion_group",
    "min_basket_total",
    "payment_channel",
    "payment_card_type",
    "payment_card_network",
    "payment_installment_count",
)
_DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%d-%m-%Y", "%d.%m.%y", "%d-%m-%y")


@router.get("", response_class=HTMLResponse)
def list_campaigns_route(
    request: Request,
    uow: UnitOfWorkDep,
    q: Annotated[str | None, Query()] = None,
    campaign_type: Annotated[str, Query()] = "",
    state: Annotated[str, Query()] = "active",
    date_from: Annotated[str | None, Query()] = None,
    date_to: Annotated[str | None, Query()] = None,
    page: Annotated[int, Query()] = 1,
    limit: Annotated[int, Query()] = 25,
) -> HTMLResponse:
    page = max(1, page)
    limit = max(1, limit)
    selected_type = (
        campaign_type
        if campaign_type in {value for value, _ in TYPE_FILTERS}
        else ""
    )
    selected_state = (
        state if state in {value for value, _ in STATE_FILTERS} else "active"
    )
    error = None
    try:
        from_moment = _parse_date(date_from)
        to_moment = _parse_date(date_to)
    except ValidationError as exc:
        error = str(exc)
        from_moment = None
        to_moment = None

    offset = (page - 1) * limit
    rows, total_count = list_campaigns(
        uow,
        query=q,
        campaign_type=selected_type or None,
        state=selected_state or None,
        date_from=from_moment,
        date_to=to_moment,
        limit=limit,
        offset=offset,
    )
    total_pages = max(1, math.ceil(total_count / limit))
    if page > total_pages:
        params = dict(request.query_params)
        params["page"] = str(total_pages)
        return RedirectResponse(
            url=f"{request.url.path}?{urlencode(params)}", status_code=303
        )

    list_query = urlencode(
        {
            key: value
            for key, value in {
                "q": q or "",
                "campaign_type": selected_type,
                "state": selected_state,
                "date_from": date_from or "",
                "date_to": date_to or "",
                "page": page,
                "limit": limit,
            }.items()
            if value
        }
    )
    context = {
        "active_nav": "campaigns",
        "rows": rows,
        "q": q or "",
        "campaign_type": selected_type,
        "state": selected_state,
        "date_from": date_from or "",
        "date_to": date_to or "",
        "type_filters": TYPE_FILTERS,
        "state_filters": STATE_FILTERS,
        "page": page,
        "limit": limit,
        "total_pages": total_pages,
        "total_count": total_count,
        "error": error,
        "dealer_setting": get_default_dealer_discount(uow),
        "list_url": f"/campaigns?{list_query}",
    }
    if request.headers.get("HX-Request") and not request.headers.get("HX-Boosted"):
        return templates.TemplateResponse(
            request, "campaigns/_results.html", context
        )
    return templates.TemplateResponse(request, "campaigns/list.html", context)


@router.get("/print", response_class=HTMLResponse)
def print_list_route(
    request: Request,
    uow: UnitOfWorkDep,
    q: Annotated[str | None, Query()] = None,
    campaign_type: Annotated[str, Query()] = "",
    state: Annotated[str, Query()] = "active",
    date_from: Annotated[str | None, Query()] = None,
    date_to: Annotated[str | None, Query()] = None,
) -> HTMLResponse:
    selected_type = (
        campaign_type
        if campaign_type in {value for value, _ in TYPE_FILTERS}
        else ""
    )
    selected_state = (
        state if state in {value for value, _ in STATE_FILTERS} else "active"
    )
    try:
        from_moment = _parse_date(date_from)
        to_moment = _parse_date(date_to)
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    rows, _ = list_campaigns(
        uow,
        query=q,
        campaign_type=selected_type or None,
        state=selected_state or None,
        date_from=from_moment,
        date_to=to_moment,
        limit=10_000,
        offset=0,
    )
    return templates.TemplateResponse(
        request,
        "campaigns/print_list.html",
        {
            "active_nav": "campaigns",
            "rows": rows,
            "q": q or "",
            "campaign_type": selected_type,
            "state": selected_state,
            "date_from": date_from or "",
            "date_to": date_to or "",
            "generated_at": datetime.now(UTC),
        },
    )


@router.get("/export/xlsx")
def export_campaigns_route(
    uow: UnitOfWorkDep,
    q: Annotated[str | None, Query()] = None,
    campaign_type: Annotated[str, Query()] = "",
    state: Annotated[str, Query()] = "active",
    date_from: Annotated[str | None, Query()] = None,
    date_to: Annotated[str | None, Query()] = None,
) -> Response:
    selected_type = (
        campaign_type
        if campaign_type in {value for value, _ in TYPE_FILTERS}
        else ""
    )
    selected_state = (
        state if state in {value for value, _ in STATE_FILTERS} else "active"
    )
    try:
        from_moment = _parse_date(date_from)
        to_moment = _parse_date(date_to)
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    content = export_campaigns_xlsx(
        uow,
        query=q,
        campaign_type=selected_type or None,
        state=selected_state or None,
        date_from=from_moment,
        date_to=to_moment,
    )
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=attachment_headers("bayios-kampanyalar", "xlsx"),
    )


@router.get("/export/json")
def export_campaigns_json_route(
    uow: UnitOfWorkDep,
    q: Annotated[str | None, Query()] = None,
    campaign_type: Annotated[str, Query()] = "",
    state: Annotated[str, Query()] = "active",
    date_from: Annotated[str | None, Query()] = None,
    date_to: Annotated[str | None, Query()] = None,
) -> Response:
    selected_type = (
        campaign_type
        if campaign_type in {value for value, _ in TYPE_FILTERS}
        else ""
    )
    selected_state = (
        state if state in {value for value, _ in STATE_FILTERS} else "active"
    )
    try:
        from_moment = _parse_date(date_from)
        to_moment = _parse_date(date_to)
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    content = export_campaigns_json(
        uow,
        query=q,
        campaign_type=selected_type or None,
        state=selected_state or None,
        date_from=from_moment,
        date_to=to_moment,
    )
    return Response(
        content=content,
        media_type="application/json",
        headers=attachment_headers("bayios-kampanyalar", "json"),
    )


@router.get("/{campaign_id}/export/json")
def export_campaign_detail_json_route(
    campaign_id: uuid.UUID,
    uow: UnitOfWorkDep,
) -> Response:
    try:
        content = export_campaign_detail_json(uow, campaign_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(
        content=content,
        media_type="application/json",
        headers=attachment_headers(f"bayios-kampanya-{campaign_id}", "json"),
    )


@router.get("/{campaign_id}/export/xlsx")
def export_campaign_detail_route(
    campaign_id: uuid.UUID,
    uow: UnitOfWorkDep,
) -> Response:
    try:
        content = export_campaign_products_xlsx(uow, campaign_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=attachment_headers(f"bayios-kampanya-{campaign_id}", "xlsx"),
    )


@router.post("/dealer-discount")
def update_dealer_discount_route(
    uow: UnitOfWorkDep,
    default_percent: Annotated[str, Form()],
    note: Annotated[str | None, Form()] = None,
) -> RedirectResponse:
    try:
        percent = _parse_decimal(default_percent)
        if percent is None:
            raise ValidationError("Varsayılan oran zorunludur.")
        update_default_dealer_discount(uow, percent, note=note)
    except (ValidationError, ValueError) as exc:
        query = urlencode({"msg": f"error:{exc}"})
        return RedirectResponse(url=f"/campaigns?{query}", status_code=303)
    query = urlencode({"msg": "dealer_discount_updated"})
    return RedirectResponse(url=f"/campaigns?{query}", status_code=303)


@router.get("/new", response_class=HTMLResponse)
def new_campaign_page(
    request: Request,
    uow: UnitOfWorkDep,
    q: Annotated[str | None, Query()] = None,
    product_id: Annotated[str | None, Query()] = None,
) -> HTMLResponse:
    selected: list[dict[str, object]] = []
    parsed_product = _optional_uuid(product_id)
    if parsed_product is not None:
        product = get_product(uow, parsed_product)
        if product is not None:
            selected.append(
                {
                    "product_id": str(product.id),
                    "external_id": product.external_id or "",
                    "product_name": product.name,
                    "relation_type": ProductRelationType.RELATED.value,
                    "quantity_required": "",
                }
            )
    return _render_form(
        request,
        uow,
        campaign_id=None,
        selected_products=selected,
        q=q,
    )


@router.get("/picker", response_class=HTMLResponse)
def product_picker(
    request: Request,
    uow: UnitOfWorkDep,
    q: Annotated[str | None, Query()] = None,
) -> HTMLResponse:
    products, _ = search_products(uow, query=q, limit=20, offset=0)
    return templates.TemplateResponse(
        request,
        "campaigns/_product_picker.html",
        {"products": products, "q": q or ""},
    )


@router.post("/products/resolve")
async def resolve_campaign_products_route(
    request: Request,
    uow: UnitOfWorkDep,
) -> JSONResponse:
    try:
        payload = await request.json()
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Geçersiz istek.") from exc
    codes = payload.get("codes") if isinstance(payload, dict) else None
    if not isinstance(codes, str):
        raise HTTPException(
            status_code=400, detail="Ürün ID listesi gerekli."
        )
    try:
        resolution = resolve_product_codes(uow, codes)
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse(
        {
            "input_count": resolution.input_count,
            "items": [
                {
                    "product_id": str(item.product_id),
                    "product_name": item.product_name,
                    "external_id": item.external_id,
                    "is_archived": item.is_archived,
                    "input_code": item.input_code,
                    "line_number": item.line_number,
                    "matched_via": item.matched_via,
                }
                for item in resolution.items
            ],
            "missing": [
                {"code": line.code, "line_number": line.line_number}
                for line in resolution.missing
            ],
            "duplicate_lines": [
                {"code": line.code, "line_number": line.line_number}
                for line in resolution.duplicate_lines
            ],
        }
    )


@router.post("")
async def create_campaign_route(
    request: Request,
    uow: UnitOfWorkDep,
    actor: ActorDep,
) -> Response:
    form = await request.form(max_fields=MAX_FORM_FIELDS)
    try:
        data = _campaign_input_from_form(form)
        campaign_id = create_campaign(uow, data, actor)
    except (ValidationError, ValueError) as exc:
        values, selected, selected_categories = _form_state_from_form(uow, form)
        return _render_form(
            request,
            uow,
            campaign_id=None,
            values=values,
            selected_products=selected,
            selected_categories=selected_categories,
            error=str(exc),
            status_code=400,
        )
    return _redirect(campaign_id, "created")


@router.get("/{campaign_id}", response_class=HTMLResponse)
def campaign_detail_page(
    request: Request,
    campaign_id: uuid.UUID,
    uow: UnitOfWorkDep,
    product_id: Annotated[str | None, Query()] = None,
    dealer_percent: Annotated[str | None, Query()] = None,
    msg: Annotated[str | None, Query()] = None,
) -> HTMLResponse:
    return _render_detail(
        request,
        uow,
        campaign_id,
        product_id=_optional_uuid(product_id),
        dealer_percent=_parse_decimal(dealer_percent),
        msg=msg,
    )


@router.get("/{campaign_id}/scenario", response_class=HTMLResponse)
def scenario_panel(
    request: Request,
    campaign_id: uuid.UUID,
    uow: UnitOfWorkDep,
    product_id: Annotated[str | None, Query()] = None,
    dealer_percent: Annotated[str | None, Query()] = None,
) -> HTMLResponse:
    parsed_product = _optional_uuid(product_id)
    parsed_percent = _parse_decimal(dealer_percent)
    error = None
    try:
        detail = get_campaign_detail(
            uow,
            campaign_id,
            product_id=parsed_product,
            dealer_percent=parsed_percent,
        )
    except ValidationError as exc:
        detail = get_campaign_detail(
            uow, campaign_id, product_id=parsed_product
        )
        error = str(exc)
    if detail is None:
        raise HTTPException(status_code=404, detail="Kampanya bulunamadı.")
    return templates.TemplateResponse(
        request,
        "campaigns/_scenario_panel.html",
        {
            "campaign": detail,
            "dealer_percent_input": f"{detail.dealer_percent:.2f}",
            "base_price_labels": BASE_PRICE_TYPE_LABELS,
            "error": error,
        },
    )


@router.get("/{campaign_id}/print", response_class=HTMLResponse)
def print_detail_route(
    request: Request,
    campaign_id: uuid.UUID,
    uow: UnitOfWorkDep,
) -> HTMLResponse:
    detail = get_campaign_detail(uow, campaign_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Kampanya bulunamadı.")
    return templates.TemplateResponse(
        request,
        "campaigns/print_detail.html",
        {
            "active_nav": "campaigns",
            "campaign": detail,
            "base_price_labels": BASE_PRICE_TYPE_LABELS,
            "generated_at": datetime.now(UTC),
        },
    )


@router.get("/{campaign_id}/edit", response_class=HTMLResponse)
def edit_campaign_page(
    request: Request,
    campaign_id: uuid.UUID,
    uow: UnitOfWorkDep,
) -> HTMLResponse:
    detail = get_campaign_detail(uow, campaign_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Kampanya bulunamadı.")
    values, selected, selected_categories = _edit_form_state(uow, detail)
    return _render_form(
        request,
        uow,
        campaign_id=campaign_id,
        values=values,
        selected_products=selected,
        selected_categories=selected_categories,
    )


@router.post("/{campaign_id}/edit")
async def update_campaign_route(
    request: Request,
    campaign_id: uuid.UUID,
    uow: UnitOfWorkDep,
    actor: ActorDep,
) -> Response:
    form = await request.form(max_fields=MAX_FORM_FIELDS)
    try:
        data = _campaign_input_from_form(form)
        update_campaign(uow, campaign_id, data, actor)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValidationError, ValueError) as exc:
        values, selected, selected_categories = _form_state_from_form(uow, form)
        return _render_form(
            request,
            uow,
            campaign_id=campaign_id,
            values=values,
            selected_products=selected,
            selected_categories=selected_categories,
            error=str(exc),
            status_code=400,
        )
    return _redirect(campaign_id, "updated")


@router.post("/{campaign_id}/archive")
def archive_campaign_route(
    campaign_id: uuid.UUID,
    uow: UnitOfWorkDep,
    return_to: Annotated[str | None, Form()] = None,
) -> RedirectResponse:
    try:
        archive_campaign(uow, campaign_id, archived=True)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    target = _safe_campaign_return_to(return_to)
    if target is not None:
        return RedirectResponse(url=_with_msg(target, "archived"), status_code=303)
    return _redirect(campaign_id, "archived")


@router.post("/{campaign_id}/restore")
def restore_campaign_route(
    campaign_id: uuid.UUID,
    uow: UnitOfWorkDep,
    return_to: Annotated[str | None, Form()] = None,
) -> RedirectResponse:
    try:
        archive_campaign(uow, campaign_id, archived=False)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    target = _safe_campaign_return_to(return_to)
    if target is not None:
        return RedirectResponse(url=_with_msg(target, "restored"), status_code=303)
    return _redirect(campaign_id, "restored")


def _campaign_input_from_form(form: object) -> CampaignInput:
    get = form.get  # type: ignore[attr-defined]
    name = str(get("name") or "")
    campaign_type = _parse_enum(
        CampaignType,
        str(get("campaign_type") or ""),
        CampaignType.GENERAL,
        "kampanya tipi",
    )
    starts_at = _require_date(get("starts_at"), "Başlangıç tarihi")
    ends_at = _require_date(get("ends_at"), "Bitiş tarihi")
    base_price_type = _parse_enum(
        BasePriceType,
        str(get("base_price_type") or ""),
        BasePriceType.REGULAR,
        "fiyat tabanı",
    )
    discount_type = _parse_enum(
        DiscountType,
        str(get("discount_type") or ""),
        DiscountType.INFO_ONLY,
        "indirim türü",
    )
    products = _parse_product_inputs(form) + _parse_category_inputs(form)
    if len(products) > MAX_CAMPAIGN_PRODUCTS:
        raise ValidationError(
            "Bir kampanyada en fazla 2.000 ürün ilişkisi olabilir."
        )
    return CampaignInput(
        name=name,
        campaign_type=campaign_type,
        starts_at=starts_at,
        ends_at=ends_at,
        base_price_type=base_price_type,
        description=str(get("description") or "") or None,
        discount_type=discount_type,
        discount_value=_parse_decimal(get("discount_value")),
        gift_description=str(get("gift_description") or "") or None,
        gift_optional=_parse_bool(get("gift_optional")),
        gift_yes_base_price_type=_parse_optional_enum(
            BasePriceType, get("gift_yes_base_price_type")
        ),
        gift_no_base_price_type=_parse_optional_enum(
            BasePriceType, get("gift_no_base_price_type")
        ),
        employee_note=str(get("employee_note") or "") or None,
        combines_with_others=_parse_bool(get("combines_with_others")),
        exclusion_group=str(get("exclusion_group") or "") or None,
        min_basket_total=_parse_decimal(get("min_basket_total")),
        payment_conditions=_parse_payment_conditions(form),
        products=products,
    )


def _product_rows_from_form(form: object) -> list[dict[str, str]]:
    payload = form.get("products_json")  # type: ignore[attr-defined]
    if payload:
        try:
            decoded = json.loads(str(payload))
        except (TypeError, ValueError) as exc:
            raise ValidationError("Ürün listesi okunamadı.") from exc
        if not isinstance(decoded, list):
            raise ValidationError("Ürün listesi okunamadı.")
        rows: list[dict[str, str]] = []
        for item in decoded:
            if not isinstance(item, dict):
                continue
            rows.append(
                {
                    "product_id": str(item.get("product_id") or ""),
                    "relation_type": str(item.get("relation_type") or ""),
                    "quantity_required": str(
                        item.get("quantity_required") or ""
                    ),
                    "discount_type": str(item.get("discount_type") or ""),
                    "discount_value": str(item.get("discount_value") or ""),
                    "base_price_type": str(
                        item.get("base_price_type") or ""
                    ),
                    "applies_per_unit": str(
                        item.get("applies_per_unit") or ""
                    ),
                    "gift_price": str(item.get("gift_price") or ""),
                }
            )
        return rows

    product_ids = [
        str(value)
        for value in form.getlist("product_id")  # type: ignore[attr-defined]
    ]
    relations = [
        str(value)
        for value in form.getlist("relation_type")  # type: ignore[attr-defined]
    ]
    quantities = [
        str(value)
        for value in form.getlist("quantity_required")  # type: ignore[attr-defined]
    ]
    discount_types = [
        str(value)
        for value in form.getlist("product_discount_type")  # type: ignore[attr-defined]
    ]
    discount_values = [
        str(value)
        for value in form.getlist("product_discount_value")  # type: ignore[attr-defined]
    ]
    base_types = [
        str(value)
        for value in form.getlist("product_base_price_type")  # type: ignore[attr-defined]
    ]
    applies = [
        str(value)
        for value in form.getlist("product_applies_per_unit")  # type: ignore[attr-defined]
    ]
    gift_prices = [
        str(value)
        for value in form.getlist("product_gift_price")  # type: ignore[attr-defined]
    ]
    return [
        {
            "product_id": raw_id,
            "relation_type": (
                relations[index] if index < len(relations) else ""
            ),
            "quantity_required": (
                quantities[index] if index < len(quantities) else ""
            ),
            "discount_type": (
                discount_types[index] if index < len(discount_types) else ""
            ),
            "discount_value": (
                discount_values[index] if index < len(discount_values) else ""
            ),
            "base_price_type": (
                base_types[index] if index < len(base_types) else ""
            ),
            "applies_per_unit": (
                applies[index] if index < len(applies) else ""
            ),
            "gift_price": (
                gift_prices[index] if index < len(gift_prices) else ""
            ),
        }
        for index, raw_id in enumerate(product_ids)
    ]


def _parse_product_inputs(form: object) -> tuple[CampaignProductInput, ...]:
    items: list[CampaignProductInput] = []
    seen: set[tuple[uuid.UUID, ProductRelationType]] = set()
    for index, row in enumerate(_product_rows_from_form(form)):
        raw_id = row["product_id"]
        if not raw_id.strip():
            continue
        product_id = _optional_uuid(raw_id)
        if product_id is None:
            raise ValidationError("Geçersiz ürün seçimi.")
        relation = _parse_enum(
            ProductRelationType,
            row["relation_type"],
            ProductRelationType.RELATED,
            "ürün ilişkisi",
        )
        duplicate_key = (product_id, relation)
        if duplicate_key in seen:
            raise ValidationError(
                "Aynı ürün aynı ilişki türüyle birden fazla eklenemez."
            )
        seen.add(duplicate_key)
        quantity = _parse_optional_int(row["quantity_required"] or None)
        discount_type, discount_value, base_type, applies_per_unit = (
            _parse_rule_fields(
                0,
                [row["discount_type"]],
                [row["discount_value"]],
                [row["base_price_type"]],
                [row["applies_per_unit"]],
            )
        )
        items.append(
            CampaignProductInput(
                product_id=product_id,
                relation_type=relation,
                quantity_required=quantity,
                discount_type=discount_type,
                discount_value=discount_value,
                base_price_type=base_type,
                applies_per_unit=applies_per_unit,
                gift_price=_parse_decimal(row["gift_price"] or None),
            )
        )
    return tuple(items)


def _parse_category_inputs(form: object) -> tuple[CampaignProductInput, ...]:
    category_ids = [
        str(value) for value in form.getlist("category_id")  # type: ignore[attr-defined]
    ]
    relations = [
        str(value)
        for value in form.getlist("category_relation_type")  # type: ignore[attr-defined]
    ]
    discount_types = [
        str(value)
        for value in form.getlist("category_discount_type")  # type: ignore[attr-defined]
    ]
    discount_values = [
        str(value)
        for value in form.getlist("category_discount_value")  # type: ignore[attr-defined]
    ]
    base_types = [
        str(value)
        for value in form.getlist("category_base_price_type")  # type: ignore[attr-defined]
    ]
    applies = [
        str(value)
        for value in form.getlist("category_applies_per_unit")  # type: ignore[attr-defined]
    ]
    gift_prices = [
        str(value)
        for value in form.getlist("category_gift_price")  # type: ignore[attr-defined]
    ]
    items: list[CampaignProductInput] = []
    seen: set[tuple[uuid.UUID, ProductRelationType]] = set()
    for index, raw_id in enumerate(category_ids):
        if not raw_id.strip():
            continue
        category_id = _optional_uuid(raw_id)
        if category_id is None:
            raise ValidationError("Geçersiz kategori seçimi.")
        relation = _parse_enum(
            ProductRelationType,
            relations[index] if index < len(relations) else "",
            ProductRelationType.BENEFIT,
            "kategori ilişkisi",
        )
        duplicate_key = (category_id, relation)
        if duplicate_key in seen:
            raise ValidationError(
                "Aynı kategori aynı ilişki türüyle birden fazla eklenemez."
            )
        seen.add(duplicate_key)
        discount_type, discount_value, base_type, applies_per_unit = (
            _parse_rule_fields(
                index,
                discount_types,
                discount_values,
                base_types,
                applies,
            )
        )
        items.append(
            CampaignProductInput(
                category_id=category_id,
                relation_type=relation,
                discount_type=discount_type,
                discount_value=discount_value,
                base_price_type=base_type,
                applies_per_unit=applies_per_unit,
                gift_price=_parse_decimal(
                    gift_prices[index] if index < len(gift_prices) else None
                ),
            )
        )
    return tuple(items)


def _parse_payment_conditions(
    form: object,
) -> tuple[CampaignPaymentCondition, ...]:
    get = form.get  # type: ignore[attr-defined]
    channel = _parse_optional_enum(
        PaymentChannel, get("payment_channel")
    )
    card_type = _parse_optional_enum(CardType, get("payment_card_type"))
    card_network = str(get("payment_card_network") or "").strip() or None
    installment_count = _parse_optional_int(
        str(get("payment_installment_count") or "")
    )
    bank_ids: list[str] = []
    for raw_id in form.getlist("payment_bank_id"):  # type: ignore[attr-defined]
        value = str(raw_id).strip()
        if not value:
            continue
        try:
            bank_ids.append(str(uuid.UUID(value)))
        except ValueError as exc:
            raise ValidationError("Ödeme koşulundaki banka geçersiz.") from exc
    if (
        not bank_ids
        and channel is None
        and card_type is None
        and card_network is None
        and installment_count is None
    ):
        return ()
    return (
        CampaignPaymentCondition(
            channel=channel.value if channel is not None else None,
            bank_ids=tuple(dict.fromkeys(bank_ids)),
            card_type=card_type.value if card_type is not None else None,
            card_network=card_network,
            installment_count=installment_count,
        ),
    )


def _parse_rule_fields(
    index: int,
    discount_types: list[str],
    discount_values: list[str],
    base_types: list[str],
    applies: list[str],
) -> tuple[DiscountType | None, Decimal | None, BasePriceType | None, bool | None]:
    raw_type = discount_types[index] if index < len(discount_types) else ""
    discount_type = _parse_optional_enum(DiscountType, raw_type)
    discount_value = _parse_decimal(
        discount_values[index] if index < len(discount_values) else None
    )
    base_type = _parse_optional_enum(
        BasePriceType,
        base_types[index] if index < len(base_types) else None,
    )
    raw_applies = applies[index] if index < len(applies) else ""
    applies_per_unit = raw_applies in ("", "1", "true", "on")
    if discount_type is None:
        return None, None, None, None
    return discount_type, discount_value, base_type, applies_per_unit


def _form_state_from_form(
    uow: UnitOfWorkDep, form: object
) -> tuple[
    dict[str, object],
    list[dict[str, object]],
    list[dict[str, object]],
]:
    values = _empty_form_values()
    for field in TEXT_FIELDS:
        values[field] = str(form.get(field) or "")  # type: ignore[attr-defined]
    values["gift_optional"] = _parse_bool(
        form.get("gift_optional")  # type: ignore[attr-defined]
    )
    values["combines_with_others"] = _parse_bool(
        form.get("combines_with_others")  # type: ignore[attr-defined]
    )
    values["payment_bank_ids"] = [
        str(value)
        for value in form.getlist("payment_bank_id")  # type: ignore[attr-defined]
        if str(value).strip()
    ]
    return (
        values,
        _selected_products_from_form(uow, form),
        _selected_categories_from_form(uow, form),
    )


def _selected_products_from_form(
    uow: UnitOfWorkDep, form: object
) -> list[dict[str, object]]:
    try:
        rows = _product_rows_from_form(form)
    except ValidationError:
        rows = []
    product_id_values = [
        product_id
        for row in rows
        if (product_id := _optional_uuid(row["product_id"])) is not None
    ]
    with uow:
        products_by_id = {
            product.id: product
            for product in uow.products.get_by_ids(product_id_values)
        }
    selected: list[dict[str, object]] = []
    for row in rows:
        product_id = _optional_uuid(row["product_id"])
        if product_id is None:
            continue
        product = products_by_id.get(product_id)
        selected.append(
            {
                "product_id": str(product_id),
                "external_id": (
                    product.external_id if product is not None else ""
                ),
                "category_id": "",
                "target_type": "product",
                "product_name": (
                    product.name if product is not None else row["product_id"]
                ),
                "relation_type": (
                    row["relation_type"]
                    or ProductRelationType.RELATED.value
                ),
                "quantity_required": row["quantity_required"],
                "discount_type": row["discount_type"],
                "discount_value": row["discount_value"],
                "base_price_type": row["base_price_type"],
                "applies_per_unit": row["applies_per_unit"] or "1",
                "gift_price": row["gift_price"],
            }
        )
    return selected


def _selected_categories_from_form(
    uow: UnitOfWorkDep, form: object
) -> list[dict[str, object]]:
    category_ids = [
        str(value) for value in form.getlist("category_id")  # type: ignore[attr-defined]
    ]
    relations = [
        str(value)
        for value in form.getlist("category_relation_type")  # type: ignore[attr-defined]
    ]
    discount_types = [
        str(value)
        for value in form.getlist("category_discount_type")  # type: ignore[attr-defined]
    ]
    discount_values = [
        str(value)
        for value in form.getlist("category_discount_value")  # type: ignore[attr-defined]
    ]
    base_types = [
        str(value)
        for value in form.getlist("category_base_price_type")  # type: ignore[attr-defined]
    ]
    applies = [
        str(value)
        for value in form.getlist("category_applies_per_unit")  # type: ignore[attr-defined]
    ]
    gift_prices = [
        str(value)
        for value in form.getlist("category_gift_price")  # type: ignore[attr-defined]
    ]
    with uow:
        categories = {
            category.id: category for category in uow.products.get_categories()
        }
    selected: list[dict[str, object]] = []
    for index, raw_id in enumerate(category_ids):
        category_id = _optional_uuid(raw_id)
        if category_id is None:
            continue
        category = categories.get(category_id)
        selected.append(
            {
                "product_id": "",
                "category_id": str(category_id),
                "target_type": "category",
                "product_name": (
                    category.name if category is not None else raw_id
                ),
                "relation_type": (
                    relations[index]
                    if index < len(relations)
                    else ProductRelationType.BENEFIT.value
                ),
                "quantity_required": "",
                "discount_type": (
                    discount_types[index] if index < len(discount_types) else ""
                ),
                "discount_value": (
                    discount_values[index] if index < len(discount_values) else ""
                ),
                "base_price_type": (
                    base_types[index] if index < len(base_types) else ""
                ),
                "applies_per_unit": (
                    applies[index] if index < len(applies) else "1"
                ),
                "gift_price": (
                    gift_prices[index] if index < len(gift_prices) else ""
                ),
            }
        )
    return selected


def _edit_form_state(
    uow: UnitOfWorkDep,
    detail: object,
) -> tuple[
    dict[str, object],
    list[dict[str, object]],
    list[dict[str, object]],
]:
    version = detail.current_version  # type: ignore[attr-defined]
    values: dict[str, object] = {
        "name": version.name,
        "description": version.description or "",
        "campaign_type": version.campaign_type,
        "starts_at": _iso_input(version.starts_at),
        "ends_at": _iso_input(version.ends_at),
        "base_price_type": version.base_price_type,
        "discount_type": version.discount_type,
        "discount_value": (
            str(version.discount_value)
            if version.discount_value is not None
            else ""
        ),
        "gift_description": version.gift_description or "",
        "gift_optional": version.gift_optional,
        "gift_yes_base_price_type": version.gift_yes_base_price_type or "",
        "gift_no_base_price_type": version.gift_no_base_price_type or "",
        "employee_note": version.employee_note or "",
        "combines_with_others": version.combines_with_others,
        "exclusion_group": version.exclusion_group or "",
        "min_basket_total": (
            str(version.min_basket_total)
            if version.min_basket_total is not None
            else ""
        ),
        "payment_channel": (
            str(version.payment_conditions[0].get("channel") or "")
            if version.payment_conditions
            else ""
        ),
        "payment_bank_ids": (
            list(version.payment_conditions[0].get("bank_ids") or ())
            if version.payment_conditions
            else []
        ),
        "payment_card_type": (
            str(version.payment_conditions[0].get("card_type") or "")
            if version.payment_conditions
            else ""
        ),
        "payment_card_network": (
            str(version.payment_conditions[0].get("card_network") or "")
            if version.payment_conditions
            else ""
        ),
        "payment_installment_count": (
            str(
                version.payment_conditions[0].get("installment_count")
                or ""
            )
            if version.payment_conditions
            else ""
        ),
    }
    product_ids = [
        product.product_id
        for product in version.products
        if product.target_type == "product" and product.product_id
    ]
    with uow:
        products_by_id = {
            product.id: product
            for product in uow.products.get_by_ids(product_ids)
        }
    selected = [
        _form_link_state(
            product,
            products_by_id.get(product.product_id)
            if product.product_id
            else None,
        )
        for product in version.products
        if product.target_type == "product"
    ]
    selected_categories = [
        _form_link_state(product)
        for product in version.products
        if product.target_type == "category"
    ]
    return values, selected, selected_categories


def _form_link_state(
    product: object,
    product_row: object | None = None,
) -> dict[str, object]:
    return {
        "external_id": (
            getattr(product_row, "external_id", None) or ""
        ),
        "product_id": (
            str(product.product_id)  # type: ignore[attr-defined]
            if product.product_id  # type: ignore[attr-defined]
            else ""
        ),
        "category_id": (
            str(product.category_id)  # type: ignore[attr-defined]
            if getattr(product, "category_id", None)
            else ""
        ),
        "target_type": getattr(product, "target_type", "product"),
        "product_name": product.product_name,  # type: ignore[attr-defined]
        "relation_type": product.relation_type,  # type: ignore[attr-defined]
        "quantity_required": (
            product.quantity_required  # type: ignore[attr-defined]
            if product.quantity_required is not None  # type: ignore[attr-defined]
            else ""
        ),
        "discount_type": getattr(product, "discount_type", None) or "",
        "discount_value": (
            str(product.discount_value)  # type: ignore[attr-defined]
            if getattr(product, "discount_value", None) is not None
            else ""
        ),
        "base_price_type": getattr(product, "base_price_type", None) or "",
        "applies_per_unit": (
            "1" if getattr(product, "applies_per_unit", None) is not False else "0"
        ),
        "gift_price": (
            str(getattr(product, "gift_price", None))
            if getattr(product, "gift_price", None) is not None
            else ""
        ),
    }


def _empty_form_values() -> dict[str, object]:
    return {
        "name": "",
        "description": "",
        "campaign_type": CampaignType.GENERAL.value,
        "starts_at": "",
        "ends_at": "",
        "base_price_type": BasePriceType.REGULAR.value,
        "discount_type": DiscountType.INFO_ONLY.value,
        "discount_value": "",
        "gift_description": "",
        "gift_optional": False,
        "gift_yes_base_price_type": "",
        "gift_no_base_price_type": "",
        "employee_note": "",
        "combines_with_others": True,
        "exclusion_group": "",
        "min_basket_total": "",
        "payment_channel": "",
        "payment_bank_ids": [],
        "payment_card_type": "",
        "payment_card_network": "",
        "payment_installment_count": "",
    }


def _render_form(
    request: Request,
    uow: UnitOfWorkDep,
    *,
    campaign_id: uuid.UUID | None,
    values: dict[str, object] | None = None,
    selected_products: list[dict[str, object]] | None = None,
    selected_categories: list[dict[str, object]] | None = None,
    q: str | None = None,
    error: str | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    products, _ = search_products(uow, query=q, limit=20, offset=0)
    with uow:
        category_options = [
            {"id": str(category.id), "name": category.name}
            for category in uow.products.get_categories()
        ]
        banks = list(uow.commissions.get_banks(active_only=True))
        bank_options = [
            {"id": str(bank.id), "name": bank.name}
            for bank in banks
        ]
        card_network_options = tuple(
            dict.fromkeys(
                [
                    *CARD_NETWORKS,
                    *(
                        network
                        for bank in banks
                        for network in (getattr(bank, "card_networks", None) or ())
                    ),
                ]
            )
        )
    return templates.TemplateResponse(
        request,
        "campaigns/form.html",
        {
            "active_nav": "campaigns",
            "mode": "edit" if campaign_id is not None else "new",
            "campaign_id": campaign_id,
            "values": values or _empty_form_values(),
            "selected_products": selected_products or [],
            "selected_categories": selected_categories or [],
            "products": products,
            "category_options": category_options,
            "bank_options": bank_options,
            "card_network_options": card_network_options,
            "channel_options": [
                (channel.value, CHANNEL_LABELS[channel])
                for channel in PaymentChannel
            ],
            "card_type_options": [
                (card_type.value, CARD_TYPE_LABELS[card_type])
                for card_type in CardType
            ],
            "q": q or "",
            "type_options": TYPE_OPTIONS,
            "base_price_options": BASE_PRICE_OPTIONS,
            "discount_type_options": DISCOUNT_TYPE_OPTIONS,
            "relation_type_options": RELATION_TYPE_OPTIONS,
            "gift_base_price_options": GIFT_BASE_PRICE_OPTIONS,
            "error": error,
        },
        status_code=status_code,
    )


def _render_detail(
    request: Request,
    uow: UnitOfWorkDep,
    campaign_id: uuid.UUID,
    *,
    product_id: uuid.UUID | None = None,
    dealer_percent: Decimal | None = None,
    msg: str | None = None,
) -> HTMLResponse:
    error = None
    try:
        detail = get_campaign_detail(
            uow,
            campaign_id,
            product_id=product_id,
            dealer_percent=dealer_percent,
        )
    except ValidationError as exc:
        detail = get_campaign_detail(
            uow, campaign_id, product_id=product_id
        )
        error = str(exc)
    if detail is None:
        raise HTTPException(status_code=404, detail="Kampanya bulunamadı.")
    return templates.TemplateResponse(
        request,
        "campaigns/detail.html",
        {
            "active_nav": "campaigns",
            "campaign": detail,
            "dealer_percent_input": f"{detail.dealer_percent:.2f}",
            "base_price_labels": BASE_PRICE_TYPE_LABELS,
            "msg": msg,
            "error": error,
            "today": datetime.now(UTC).date().isoformat(),
        },
    )


def _safe_campaign_return_to(value: str | None) -> str | None:
    if not value:
        return None
    parsed = urlparse(value)
    if parsed.scheme or parsed.netloc or not parsed.path.startswith(
        "/campaigns"
    ):
        return None
    return value


def _with_msg(url: str, message: str) -> str:
    separator = "&" if "?" in url else "?"
    return f"{url}{separator}{urlencode({'msg': message})}"


def _redirect(campaign_id: uuid.UUID, msg: str) -> RedirectResponse:
    query = urlencode({"msg": msg})
    return RedirectResponse(
        url=f"/campaigns/{campaign_id}?{query}", status_code=303
    )


def _parse_date(value: str | None) -> datetime | None:
    if not value or not value.strip():
        return None
    text = value.strip()
    for date_format in _DATE_FORMATS:
        try:
            return datetime.strptime(text, date_format).replace(tzinfo=UTC)
        except ValueError:
            continue
    raise ValidationError("Tarih GG.AA.YYYY biçiminde olmalıdır.")


def _require_date(value: str | None, label: str) -> datetime:
    parsed = _parse_date(value)
    if parsed is None:
        raise ValidationError(f"{label} zorunludur.")
    return parsed


def _parse_decimal(value: object) -> Decimal | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return parse_decimal(value, "Sayısal değer")
    except (TypeError, ValueError) as exc:
        raise ValidationError("Sayısal değer geçersiz.") from exc


def _parse_optional_int(value: str | None) -> int | None:
    if value is None or not value.strip():
        return None
    try:
        parsed = int(value.strip())
    except ValueError as exc:
        raise ValidationError("Miktar tam sayı olmalıdır.") from exc
    if parsed <= 0:
        raise ValidationError("Miktar sıfırdan büyük olmalıdır.")
    return parsed


def _parse_bool(value: object) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "on", "yes"}


def _parse_enum[E: StrEnum](
    enum_type: type[E],
    value: str,
    default: E,
    label: str,
) -> E:
    if not value:
        return default
    try:
        return enum_type(value)
    except ValueError as exc:
        raise ValidationError(f"Geçersiz {label}.") from exc


def _parse_optional_enum[E: StrEnum](
    enum_type: type[E], value: object
) -> E | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return enum_type(text)
    except ValueError as exc:
        raise ValidationError("Geçersiz fiyat tabanı.") from exc


def _optional_uuid(value: str | None) -> uuid.UUID | None:
    if not value or not value.strip():
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


def _iso_input(value: datetime) -> str:
    if value.tzinfo is None:
        return value.strftime("%Y-%m-%d")
    return value.astimezone(UTC).strftime("%Y-%m-%d")
