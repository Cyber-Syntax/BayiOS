from __future__ import annotations

import math
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, Form, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse

from bayios.application.campaigns import list_active_campaigns_for_product
from bayios.application.date_filters import resolve_date_filter
from bayios.application.dealer_pricing import get_dealer_pricing
from bayios.application.errors import (
    ConflictError,
    NotFoundError,
    ProductAlreadyExistsError,
    ProductHasOpenReservationsError,
    ValidationError,
)
from bayios.application.imports import _normalize_decimal
from bayios.application.inventory import list_categories
from bayios.application.products import (
    DealerPricingInput,
    adjust_product_stock,
    archive_products,
    assign_products_category,
    create_manual_product,
    delete_products,
    export_products_csv,
    export_products_xlsx,
    get_product_detail,
    search_products,
    update_product,
)
from bayios.application.reservations import get_open_reservation_totals
from bayios.domain.commissions import PRODUCT_GROUP_LABELS, ProductCommissionGroup
from bayios.domain.products import calculate_oliz_discount
from bayios.domain.products.details import ProductDetails
from bayios.web.deps import ActorDep, UnitOfWorkDep
from bayios.web.downloads import attachment_headers
from bayios.web.templating import templates

router = APIRouter(prefix="/products", tags=["products"])

PAGE_SIZE_OPTIONS: tuple[int, ...] = (25, 50, 100, 150, 200, 250, 350)
DEFAULT_PAGE_SIZE = PAGE_SIZE_OPTIONS[0]
# 1000 rows measured 2.9 MB HTML and p95 ~327 ms on the 3.5k-product dev catalog
# (29.11.2026), above the 300 ms product-search target, so the planned fallback
# caps the list at 350 rows (p95 ~264 ms).
MAX_PAGE_SIZE = PAGE_SIZE_OPTIONS[-1]

LIST_PATH = "/products"
RETURN_TO_PARAMS: tuple[str, ...] = (
    "q",
    "status",
    "category_id",
    "price_changed",
    "stock_status",
    "sort",
    "page",
    "limit",
)

PRICE_CHANGED_FILTERS: tuple[tuple[str, str], ...] = (
    ("", "Son Fiyat: Tümü"),
    ("today", "Bugün"),
    ("7d", "Son 7 Gün"),
    ("30d", "Son 30 Gün"),
    ("latest", "En Son Değişenler"),
)
STOCK_STATUS_FILTERS: tuple[tuple[str, str], ...] = (
    ("", "Stok: Tümü"),
    ("in_stock", "Stokta"),
    ("out_of_stock", "Stok yok"),
    ("negative", "Negatif"),
)
PRICE_CHANGED_VALUES = frozenset(
    value for value, _label in PRICE_CHANGED_FILTERS if value
)
STOCK_STATUS_VALUES = frozenset(
    value for value, _label in STOCK_STATUS_FILTERS if value
)
SORT_VALUES = frozenset({"price_changed_desc", "price_changed_asc"})


def _price_changed_since(preset: str) -> datetime | None:
    if preset not in {"today", "7d", "30d"}:
        return None
    window = resolve_date_filter(preset)
    return window.start_at if window is not None else None


def _archive_filters(status: str) -> tuple[bool, bool]:
    """Map the list status filter to (include_archived, only_archived)."""
    if status == "archived":
        return False, True
    if status == "all":
        return True, False
    return False, False


def _parse_decimal_form(val: str | None) -> Decimal | None:
    if not val or not val.strip():
        return None
    normalized = _normalize_decimal(val)
    if normalized is None:
        raise HTTPException(status_code=400, detail="Geçersiz fiyat formatı")
    return Decimal(normalized)


def _parse_uuid_form(val: str | None) -> uuid.UUID | None:
    if not val or not val.strip():
        return None
    try:
        return uuid.UUID(val)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Geçersiz kategori") from exc


def _parse_uuid_query(val: str | None) -> uuid.UUID | None:
    if not val or not val.strip():
        return None
    try:
        return uuid.UUID(val)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Geçersiz kategori") from exc


def _normalize_page_size(raw: str | None) -> int:
    """Clamp a requested page size onto a supported option.

    Unparsable or non-positive values fall back to the default, values above the
    cap clamp to the cap, and values between options round down so the list never
    renders more rows than requested.
    """
    if not raw or not raw.strip():
        return DEFAULT_PAGE_SIZE
    try:
        requested = int(raw.strip())
    except (TypeError, ValueError):
        return DEFAULT_PAGE_SIZE
    if requested <= 0:
        return DEFAULT_PAGE_SIZE
    if requested >= MAX_PAGE_SIZE:
        return MAX_PAGE_SIZE
    selected = DEFAULT_PAGE_SIZE
    for option in PAGE_SIZE_OPTIONS:
        if option <= requested:
            selected = option
    return selected


def _list_url(
    *,
    query: str | None,
    status: str,
    category_id: uuid.UUID | None,
    price_changed: str = "",
    stock_status: str = "",
    sort: str = "",
    page: int,
    limit: int,
) -> str:
    """Canonical filtered product list URL for links and return navigation."""
    params: list[tuple[str, str]] = []
    if query:
        params.append(("q", query))
    if status != "active":
        params.append(("status", status))
    if category_id is not None:
        params.append(("category_id", str(category_id)))
    if price_changed:
        params.append(("price_changed", price_changed))
    if stock_status:
        params.append(("stock_status", stock_status))
    if sort:
        params.append(("sort", sort))
    if page > 1:
        params.append(("page", str(page)))
    if limit != DEFAULT_PAGE_SIZE:
        params.append(("limit", str(limit)))
    query_string = urlencode(params)
    return f"{LIST_PATH}?{query_string}" if query_string else LIST_PATH


def _positive_int(value: str) -> int | None:
    if not value.isascii() or not value.isdigit():
        return None
    number = int(value)
    return number if number >= 1 else None


def _clean_return_param(key: str, value: str) -> str | None:
    if key == "status":
        return value if value in {"active", "archived", "all"} else None
    if key == "price_changed":
        return value if value in PRICE_CHANGED_VALUES else None
    if key == "stock_status":
        return value if value in STOCK_STATUS_VALUES else None
    if key == "sort":
        return value if value in SORT_VALUES else None
    if key == "category_id":
        try:
            uuid.UUID(value)
        except ValueError:
            return None
        return value
    if key == "page":
        number = _positive_int(value)
        return None if number is None else str(number)
    if key == "limit":
        number = _positive_int(value)
        return None if number is None else str(_normalize_page_size(str(number)))
    return value


def _sanitize_return_to(value: str | None) -> str | None:
    """Accept only the product list path with its allowed filter parameters.

    Anything else (absolute URLs, protocol-relative URLs, other paths,
    fragments or unknown parameters) is dropped so a crafted link cannot turn
    into an open redirect, an error page or leak unrelated query state.
    """
    if not value:
        return None
    parsed = urlsplit(value)
    if parsed.scheme or parsed.netloc or parsed.fragment:
        return None
    if parsed.path.rstrip("/") != LIST_PATH:
        return None
    incoming = parse_qs(parsed.query, keep_blank_values=True)
    params: list[tuple[str, str]] = []
    for key in RETURN_TO_PARAMS:
        for item in incoming.get(key, []):
            cleaned = _clean_return_param(key, item)
            if cleaned is not None:
                params.append((key, cleaned))
    query_string = urlencode(params)
    return f"{LIST_PATH}?{query_string}" if query_string else LIST_PATH


def _with_msg(url: str, msg: str, **extra: str) -> str:
    parsed = urlsplit(url)
    query = parse_qs(parsed.query, keep_blank_values=True)
    query["msg"] = [msg]
    for key, value in extra.items():
        query[key] = [value]
    return urlunsplit(parsed._replace(query=urlencode(query, doseq=True)))


def _detail_url(product_id: uuid.UUID, return_to: str | None) -> str:
    target = _sanitize_return_to(return_to)
    if target is None:
        return f"{LIST_PATH}/{product_id}"
    return f"{LIST_PATH}/{product_id}?{urlencode({'return_to': target})}"


def _product_edit_return_url(product_id: uuid.UUID, return_to: str | None) -> str:
    """Keep the offer page as the return target for its shared edit modal."""
    if return_to:
        parsed = urlsplit(return_to)
        if not parsed.scheme and not parsed.netloc and not parsed.fragment:
            parts = parsed.path.strip("/").split("/")
            if len(parts) == 2 and parts[0] == "offers":
                try:
                    offer_id = uuid.UUID(parts[1])
                except ValueError:
                    pass
                else:
                    return f"/offers/{offer_id}"
    return _detail_url(product_id, return_to)


def _error_redirect(url: str, message: str) -> RedirectResponse:
    return RedirectResponse(url=_with_msg(url, f"error:{message}"), status_code=303)


@router.get("", response_class=HTMLResponse)
def list_products(
    request: Request,
    uow: UnitOfWorkDep,
    q: Annotated[str | None, Query()] = None,
    status: Annotated[str, Query()] = "active",
    category_id: Annotated[str | None, Query()] = None,
    price_changed: Annotated[str, Query()] = "",
    stock_status: Annotated[str, Query()] = "",
    sort: Annotated[str, Query()] = "",
    page: int = 1,
    limit: Annotated[str | None, Query()] = None,
) -> HTMLResponse:
    page = max(1, page)
    limit = _normalize_page_size(limit)
    offset = (page - 1) * limit
    if status not in {"active", "archived", "all"}:
        status = "active"
    selected_price = price_changed if price_changed in PRICE_CHANGED_VALUES else ""
    selected_stock = stock_status if stock_status in STOCK_STATUS_VALUES else ""
    selected_sort = sort if sort in SORT_VALUES else ""
    if not selected_sort and selected_price == "latest":
        selected_sort = "price_changed_desc"
    price_since = _price_changed_since(selected_price)
    # The status filter is exclusive: active hides archived, archived shows only
    # archived, and "all" is the only view that mixes both.
    only_archived = status == "archived"
    include_archived = status == "all"
    selected_category = _parse_uuid_query(category_id)

    products, total_count = search_products(
        uow,
        query=q,
        category_id=selected_category,
        limit=limit,
        offset=offset,
        include_archived=include_archived,
        only_archived=only_archived,
        price_changed_since=price_since,
        stock_status=selected_stock or None,
        sort=selected_sort or None,
    )

    total_pages = max(1, math.ceil(total_count / limit))
    if page > total_pages:
        params = dict(request.query_params)
        params["page"] = str(total_pages)
        return RedirectResponse(
            url=f"{request.url.path}?{urlencode(params)}", status_code=303
        )

    categories = list_categories(uow)
    list_url = _list_url(
        query=q,
        status=status,
        category_id=selected_category,
        price_changed=selected_price,
        stock_status=selected_stock,
        sort=selected_sort,
        page=page,
        limit=limit,
    )
    next_sort = (
        "price_changed_asc"
        if selected_sort != "price_changed_asc"
        else "price_changed_desc"
    )
    sort_url = _list_url(
        query=q,
        status=status,
        category_id=selected_category,
        price_changed=selected_price,
        stock_status=selected_stock,
        sort=next_sort,
        page=page,
        limit=limit,
    )
    has_filters = (
        bool(q)
        or status != "active"
        or selected_category is not None
        or bool(selected_price)
        or bool(selected_stock)
    )
    export_query = urlencode(
        {
            key: value
            for key, value in {
                "q": q or "",
                "status": status,
                "category_id": (
                    str(selected_category) if selected_category is not None else ""
                ),
                "price_changed": selected_price,
                "stock_status": selected_stock,
            }.items()
            if value
        }
    )
    context = {
        "active_nav": "products",
        "products": products,
        "categories": categories,
        "category_names": {category.id: category.name for category in categories},
        "total_count": total_count,
        "q": q or "",
        "status": status,
        "selected_category": selected_category,
        "page": page,
        "limit": limit,
        "page_size_options": PAGE_SIZE_OPTIONS,
        "total_pages": total_pages,
        "list_url": list_url,
        "has_filters": has_filters,
        "price_changed": selected_price,
        "stock_status": selected_stock,
        "sort": selected_sort,
        "sort_url": sort_url,
        "price_changed_options": PRICE_CHANGED_FILTERS,
        "stock_status_options": STOCK_STATUS_FILTERS,
        "export_query": export_query,
    }

    # If requested by HTMX search input, render only the table fragment
    if request.headers.get("HX-Request") and not request.headers.get("HX-Boosted"):
        return templates.TemplateResponse(request, "products/_htmx_results.html", context)

    return templates.TemplateResponse(request, "products/list.html", context)


@router.post("", response_class=HTMLResponse)
def create_product_route(
    request: Request,
    uow: UnitOfWorkDep,
    actor: ActorDep,
    name: Annotated[str, Form()],
    regular_price: Annotated[str | None, Form()] = None,
    website_discounted_price: Annotated[str | None, Form()] = None,
    cost_price: Annotated[str | None, Form()] = None,
    physical_stock: Annotated[int, Form()] = 0,
    category_id: Annotated[str | None, Form()] = None,
    external_id: Annotated[str | None, Form()] = None,
    cash_floor_price: Annotated[str | None, Form()] = None,
    card_floor_price: Annotated[str | None, Form()] = None,
    dealer_note: Annotated[str | None, Form()] = None,
    return_to: Annotated[str | None, Form()] = None,
) -> Response:
    target = _sanitize_return_to(return_to) or LIST_PATH
    try:
        reg = _parse_decimal_form(regular_price)
        disc = _parse_decimal_form(website_discounted_price)
        cost = _parse_decimal_form(cost_price)
        create_manual_product(
            uow=uow,
            name=name,
            regular_price=reg,
            website_discounted_price=disc,
            cost_price=cost,
            physical_stock=physical_stock,
            category_id=_parse_uuid_form(category_id),
            actor=actor,
            external_id=external_id,
            dealer_pricing=DealerPricingInput(
                cash_floor_price=_parse_decimal_form(cash_floor_price),
                card_floor_price=_parse_decimal_form(card_floor_price),
                note=dealer_note,
            ),
        )
    except ProductAlreadyExistsError as exc:
        return _error_redirect(target, str(exc))
    except HTTPException as exc:
        return _error_redirect(target, str(exc.detail))
    except (ValueError, ValidationError) as exc:
        return _error_redirect(target, str(exc))

    return RedirectResponse(
        url=_with_msg(target, "product_created"), status_code=303
    )


@router.post("/bulk-archive")
def bulk_archive_route(
    uow: UnitOfWorkDep,
    product_ids: Annotated[list[str], Form()],
    action: Annotated[str, Form()] = "archive",
    return_to: Annotated[str | None, Form()] = None,
) -> Response:
    if action not in {"archive", "unarchive"}:
        raise HTTPException(status_code=400, detail="Geçersiz arşiv işlemi.")
    uuids = [uuid.UUID(pid) for pid in product_ids if pid]
    should_archive = action == "archive"
    archive_products(uow, uuids, archive=should_archive)
    msg = "archived" if should_archive else "unarchived"
    target = _sanitize_return_to(return_to) or LIST_PATH
    return RedirectResponse(
        url=_with_msg(target, msg, count=str(len(uuids))), status_code=303
    )


@router.post("/bulk-delete")
def bulk_delete_route(
    uow: UnitOfWorkDep,
    product_ids: Annotated[list[str], Form()],
    confirmed: Annotated[str, Form()] = "",
    return_to: Annotated[str | None, Form()] = None,
) -> Response:
    if confirmed != "yes_delete_permanently":
        raise HTTPException(
            status_code=400, detail="Silme işlemi iki aşamalı doğrulama gerektirir."
        )
    target = _sanitize_return_to(return_to) or LIST_PATH
    uuids = [uuid.UUID(pid) for pid in product_ids if pid]
    try:
        delete_products(uow, uuids)
    except ProductHasOpenReservationsError:
        return RedirectResponse(
            url=_with_msg(target, "delete_blocked"), status_code=303
        )
    return RedirectResponse(
        url=_with_msg(target, "deleted", count=str(len(uuids))), status_code=303
    )


@router.post("/bulk-category")
def bulk_category_route(
    uow: UnitOfWorkDep,
    product_ids: Annotated[list[str], Form()],
    category_id: Annotated[str | None, Form()] = None,
    return_to: Annotated[str | None, Form()] = None,
) -> Response:
    uuids = [uuid.UUID(pid) for pid in product_ids if pid]
    try:
        count = assign_products_category(
            uow, uuids, category_id=_parse_uuid_form(category_id)
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    target = _sanitize_return_to(return_to) or LIST_PATH
    return RedirectResponse(
        url=_with_msg(target, "category_assigned", count=str(count)), status_code=303
    )


@router.post("/{product_id}/stock")
def update_product_stock_route(
    product_id: uuid.UUID,
    uow: UnitOfWorkDep,
    actor: ActorDep,
    physical_stock: Annotated[int, Form()],
    note: Annotated[str | None, Form()] = None,
    redirect_to: Annotated[str | None, Form()] = None,
    return_to: Annotated[str | None, Form()] = None,
) -> Response:
    if physical_stock < 0:
        raise HTTPException(status_code=400, detail="Fiziksel stok negatif olamaz.")
    try:
        adjust_product_stock(
            uow=uow,
            product_id=product_id,
            new_physical_stock=physical_stock,
            note=note,
            actor=actor,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    target = (
        _sanitize_return_to(return_to)
        or _sanitize_return_to(redirect_to)
        or f"{LIST_PATH}/{product_id}"
    )
    return RedirectResponse(url=_with_msg(target, "stock_updated"), status_code=303)


@router.post("/{product_id}/edit")
def update_product_route(
    product_id: uuid.UUID,
    uow: UnitOfWorkDep,
    actor: ActorDep,
    name: Annotated[str, Form()],
    regular_price: Annotated[str | None, Form()] = None,
    website_discounted_price: Annotated[str | None, Form()] = None,
    cost_price: Annotated[str | None, Form()] = None,
    category_id: Annotated[str | None, Form()] = None,
    new_category_name: Annotated[str | None, Form()] = None,
    external_id: Annotated[str | None, Form()] = None,
    cash_floor_price: Annotated[str | None, Form()] = None,
    card_floor_price: Annotated[str | None, Form()] = None,
    dealer_note: Annotated[str | None, Form()] = None,
    physical_stock: Annotated[int | None, Form()] = None,
    return_to: Annotated[str | None, Form()] = None,
    expected_updated_at: Annotated[str | None, Form()] = None,
    expected_dealer_pricing_updated_at: Annotated[str | None, Form()] = None,
) -> Response:
    detail_url = _product_edit_return_url(product_id, return_to)
    try:
        if expected_updated_at is None or expected_dealer_pricing_updated_at is None:
            raise ConflictError(
                "Ürün düzenleme bilgisi eksik veya güncel değil. "
                "Sayfayı yenileyip tekrar deneyin."
            )
        update_product(
            uow=uow,
            product_id=product_id,
            name=name,
            regular_price=_parse_decimal_form(regular_price),
            website_discounted_price=_parse_decimal_form(website_discounted_price),
            cost_price=_parse_decimal_form(cost_price),
            category_id=_parse_uuid_form(category_id),
            actor=actor,
            external_id=external_id,
            new_category_name=new_category_name,
            dealer_pricing=DealerPricingInput(
                cash_floor_price=_parse_decimal_form(cash_floor_price),
                card_floor_price=_parse_decimal_form(card_floor_price),
                note=dealer_note,
            ),
            physical_stock=physical_stock,
            expected_updated_at=expected_updated_at,
            expected_dealer_pricing_updated_at=expected_dealer_pricing_updated_at,
        )
    except ConflictError as exc:
        return _error_redirect(detail_url, str(exc))
    except HTTPException as exc:
        return _error_redirect(detail_url, str(exc.detail))
    except ProductAlreadyExistsError as exc:
        return _error_redirect(detail_url, str(exc))
    except (ValueError, ValidationError, NotFoundError) as exc:
        return _error_redirect(detail_url, str(exc))

    return RedirectResponse(
        url=_with_msg(detail_url, "product_updated"), status_code=303
    )


@router.post("/{product_id}/archive")
def archive_single_product_route(
    product_id: uuid.UUID,
    uow: UnitOfWorkDep,
    action: Annotated[str, Form()] = "archive",
    return_to: Annotated[str | None, Form()] = None,
) -> Response:
    if action not in {"archive", "unarchive"}:
        raise HTTPException(status_code=400, detail="Geçersiz arşiv işlemi.")
    should_archive = action == "archive"
    archive_products(uow, [product_id], archive=should_archive)
    msg = "archived" if should_archive else "unarchived"
    target = _detail_url(product_id, return_to)
    return RedirectResponse(url=_with_msg(target, msg), status_code=303)


@router.post("/{product_id}/delete")
def delete_single_product_route(
    product_id: uuid.UUID,
    uow: UnitOfWorkDep,
    confirmed: Annotated[str, Form()] = "",
    return_to: Annotated[str | None, Form()] = None,
) -> Response:
    if confirmed != "yes_delete_permanently":
        raise HTTPException(
            status_code=400, detail="Silme işlemi iki aşamalı doğrulama gerektirir."
        )
    target = _sanitize_return_to(return_to) or LIST_PATH
    try:
        delete_products(uow, [product_id])
    except ProductHasOpenReservationsError:
        return RedirectResponse(
            url=_with_msg(target, "delete_blocked"), status_code=303
        )
    return RedirectResponse(
        url=_with_msg(target, "deleted", count="1"), status_code=303
    )


@router.get("/export/csv")
def export_csv(
    uow: UnitOfWorkDep,
    q: Annotated[str | None, Query()] = None,
    status: Annotated[str, Query()] = "all",
    category_id: Annotated[str | None, Query()] = None,
    price_changed: Annotated[str, Query()] = "",
    stock_status: Annotated[str, Query()] = "",
) -> Response:
    include_archived, only_archived = _archive_filters(status)
    selected_price = price_changed if price_changed in PRICE_CHANGED_VALUES else ""
    selected_stock = stock_status if stock_status in STOCK_STATUS_VALUES else ""
    csv_bytes = export_products_csv(
        uow,
        query=q,
        category_id=_parse_uuid_query(category_id),
        include_archived=include_archived,
        only_archived=only_archived,
        price_changed_since=_price_changed_since(selected_price),
        stock_status=selected_stock or None,
    )
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers=attachment_headers("bayios-urunler", "csv"),
    )


@router.get("/export/xlsx")
def export_xlsx(
    uow: UnitOfWorkDep,
    q: Annotated[str | None, Query()] = None,
    status: Annotated[str, Query()] = "all",
    category_id: Annotated[str | None, Query()] = None,
    price_changed: Annotated[str, Query()] = "",
    stock_status: Annotated[str, Query()] = "",
) -> Response:
    include_archived, only_archived = _archive_filters(status)
    selected_price = price_changed if price_changed in PRICE_CHANGED_VALUES else ""
    selected_stock = stock_status if stock_status in STOCK_STATUS_VALUES else ""
    xlsx_bytes = export_products_xlsx(
        uow,
        query=q,
        category_id=_parse_uuid_query(category_id),
        include_archived=include_archived,
        only_archived=only_archived,
        price_changed_since=_price_changed_since(selected_price),
        stock_status=selected_stock or None,
    )
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=attachment_headers("bayios-urunler", "xlsx"),
    )



@router.get("/{product_id}", response_class=HTMLResponse)
def product_detail(
    request: Request,
    product_id: uuid.UUID,
    uow: UnitOfWorkDep,
    return_to: Annotated[str | None, Query()] = None,
) -> HTMLResponse:
    detail = get_product_detail(
        uow,
        product_id,
        open_reservations=get_open_reservation_totals(uow, [product_id]),
    )
    if detail is None:
        raise HTTPException(status_code=404, detail="Ürün bulunamadı")

    categories = list_categories(uow)
    category_names = {category.id: category.name for category in categories}
    selected_category = next(
        (
            category
            for category in categories
            if category.id == detail.product.category_id
        ),
        None,
    )
    selected_category_group = (
        getattr(selected_category, "commission_group", "other")
        if selected_category is not None
        else "other"
    )
    category_group_options = tuple(
        (group.value, PRODUCT_GROUP_LABELS[group])
        for group in ProductCommissionGroup
    )
    category_group_labels = dict(category_group_options)
    try:
        product_details = ProductDetails.from_json(detail.product.details)
    except (TypeError, ValueError):
        product_details = ProductDetails()
    return templates.TemplateResponse(
        request,
        "products/detail.html",
        {
            "active_nav": "products",
            "product": detail.product,
            "oliz_discount": calculate_oliz_discount(
                detail.product.regular_price,
                detail.product.website_discounted_price,
            ),
            "product_details": product_details,
            "price_history": detail.price_history,
            "stock_movements": detail.stock_movements,
            "open_reservation": detail.open_reservation,
            "categories": categories,
            "category_name": category_names.get(detail.product.category_id),
            "category_group_label": category_group_labels.get(
                selected_category_group
            ),
            "active_campaigns": list_active_campaigns_for_product(
                uow, product_id
            ),
            "dealer_pricing": get_dealer_pricing(uow, product_id),
            "return_to": _sanitize_return_to(return_to) or LIST_PATH,
        },
    )


@router.get("/{product_id}/offer-modal", response_class=HTMLResponse)
def offer_product_modal(
    request: Request,
    product_id: uuid.UUID,
    uow: UnitOfWorkDep,
    offer_id: uuid.UUID,
) -> HTMLResponse:
    detail = get_product_detail(
        uow,
        product_id,
        open_reservations=get_open_reservation_totals(uow, [product_id]),
    )
    if detail is None:
        raise HTTPException(status_code=404, detail="Ürün bulunamadı")
    categories = list_categories(uow)
    return templates.TemplateResponse(
        request,
        "products/_offer_modal.html",
        {
            "product": detail.product,
            "categories": categories,
            "dealer_pricing": get_dealer_pricing(uow, product_id),
            "offer_id": offer_id,
        },
    )
