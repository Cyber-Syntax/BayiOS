from __future__ import annotations

import math
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse

from bayios.adapters.db.models.products import ProductCategory
from bayios.application.errors import ConflictError, NotFoundError, ValidationError
from bayios.application.inventory import (
    add_stock_count_line,
    cancel_stock_count_session,
    complete_stock_count_session,
    get_stock_count_session,
    get_stock_overview,
    list_categories,
    list_recent_stock_count_sessions,
    open_stock_count_session,
    refresh_stock_count_session,
    save_and_complete_stock_count,
    save_counted_quantities,
)
from bayios.application.inventory.io import export_stock_xlsx
from bayios.application.ports.unit_of_work import UnitOfWork
from bayios.web.deps import ActorDep, UnitOfWorkDep
from bayios.web.templating import templates

router = APIRouter(prefix="/stock", tags=["stock"])

STOCK_STATUS_FILTERS: tuple[tuple[str, str], ...] = (
    ("", "Stok: Tümü"),
    ("in_stock", "Stokta"),
    ("out_of_stock", "Stok yok"),
    ("negative", "Negatif"),
)
RESERVATION_FILTERS: tuple[tuple[str, str], ...] = (
    ("", "Rezervasyon: Tümü"),
    ("has", "Var"),
    ("none", "Yok"),
)
STOCK_STATUS_VALUES = frozenset(
    value for value, _label in STOCK_STATUS_FILTERS if value
)
RESERVATION_VALUES = frozenset(value for value, _label in RESERVATION_FILTERS if value)


def _selected_stock_filters(stock_status: str, reservation: str) -> tuple[str, str]:
    selected_stock = stock_status if stock_status in STOCK_STATUS_VALUES else ""
    selected_reservation = reservation if reservation in RESERVATION_VALUES else ""
    return selected_stock, selected_reservation


def _filter_query(**values: str) -> str:
    from urllib.parse import urlencode

    return urlencode({key: value for key, value in values.items() if value})


def _optional_uuid(value: str | None) -> uuid.UUID | None:
    if not value or not value.strip():
        return None
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Geçersiz kategori") from exc


def _category_index(categories: Sequence[ProductCategory]) -> dict[uuid.UUID, str]:
    return {category.id: category.name for category in categories}


def _parse_counted(form_items) -> dict[uuid.UUID, int | None]:
    counted: dict[uuid.UUID, int | None] = {}
    for key, value in form_items:
        if not key.startswith("counted_"):
            continue
        try:
            product_id = uuid.UUID(key.removeprefix("counted_"))
        except ValueError:
            continue
        text = str(value).strip()
        try:
            counted[product_id] = int(text) if text else None
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail="Sayılan miktar tam sayı olmalıdır."
            ) from exc
    return counted


def _is_htmx(request: Request) -> bool:
    return bool(request.headers.get("HX-Request")) and not request.headers.get(
        "HX-Boosted"
    )


@router.get("", response_class=HTMLResponse)
def stock_index(
    request: Request,
    uow: UnitOfWorkDep,
    category_id: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query()] = None,
    stock_status: Annotated[str, Query()] = "",
    reservation: Annotated[str, Query()] = "",
    page: Annotated[int, Query()] = 1,
    limit: Annotated[int, Query()] = 50,
) -> HTMLResponse:
    selected_category = _optional_uuid(category_id)
    selected_stock, selected_reservation = _selected_stock_filters(
        stock_status, reservation
    )
    page = max(1, page)
    limit = max(1, limit)
    offset = (page - 1) * limit

    categories = list_categories(uow)
    rows, total_count = get_stock_overview(
        uow,
        category_id=selected_category,
        query=q,
        limit=limit,
        offset=offset,
        stock_status=selected_stock or None,
        reservation_status=selected_reservation or None,
    )
    total_pages = max(1, math.ceil(total_count / limit))
    if page > total_pages:
        page = total_pages
        offset = (page - 1) * limit
        rows, total_count = get_stock_overview(
            uow,
            category_id=selected_category,
            query=q,
            limit=limit,
            offset=offset,
            stock_status=selected_stock or None,
            reservation_status=selected_reservation or None,
        )

    sessions = list_recent_stock_count_sessions(uow)
    open_sessions = [s for s in sessions if s.status in ("open", "review")]
    completed_sessions = [s for s in sessions if s.status == "completed"]
    cancelled_sessions = [s for s in sessions if s.status == "cancelled"]
    history_sessions = sorted(
        [*completed_sessions, *cancelled_sessions],
        key=lambda session: session.started_at,
        reverse=True,
    )
    category_names = _category_index(categories)

    context = {
        "active_nav": "stock",
        "categories": categories,
        "selected_category": selected_category,
        "category_names": category_names,
        "rows": rows,
        "sessions": sessions,
        "open_sessions": open_sessions,
        "completed_sessions": completed_sessions,
        "cancelled_sessions": cancelled_sessions,
        "history_sessions": history_sessions,
        "q": q or "",
        "page": page,
        "limit": limit,
        "total_pages": total_pages,
        "total_count": total_count,
        "stock_status": selected_stock,
        "reservation": selected_reservation,
        "stock_status_options": STOCK_STATUS_FILTERS,
        "reservation_options": RESERVATION_FILTERS,
        "has_filters": bool(q)
        or selected_category is not None
        or bool(selected_stock)
        or bool(selected_reservation),
        "filter_query": _filter_query(
            category_id=str(selected_category) if selected_category else "",
            q=q or "",
            stock_status=selected_stock,
            reservation=selected_reservation,
        ),
        "export_in_stock_query": _filter_query(
            category_id=str(selected_category) if selected_category else "",
            q=q or "",
            stock_status="in_stock",
        ),
        "print_in_stock_query": _filter_query(
            category_id=str(selected_category) if selected_category else "",
            q=q or "",
            stock_status="in_stock",
        ),
        "print_reserved_query": _filter_query(
            category_id=str(selected_category) if selected_category else "",
            q=q or "",
            reservation="has",
        ),
    }

    if _is_htmx(request):
        return templates.TemplateResponse(request, "stock/_results.html", context)

    return templates.TemplateResponse(request, "stock/index.html", context)


@router.post("/sessions")
def open_session_route(
    uow: UnitOfWorkDep,
    actor: ActorDep,
    category_id: Annotated[str | None, Form()] = None,
    note: Annotated[str | None, Form()] = None,
    mode: Annotated[str, Form()] = "category",
) -> Response:
    try:
        view = open_stock_count_session(
            uow,
            category_id=_optional_uuid(category_id),
            actor=actor,
            note=note,
            mode=mode,
        )
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return RedirectResponse(url=f"/stock/sessions/{view.id}", status_code=303)


@router.get("/sessions/{session_id}", response_class=HTMLResponse)
def session_page(
    request: Request,
    session_id: uuid.UUID,
    uow: UnitOfWorkDep,
    page: Annotated[int, Query()] = 1,
    limit: Annotated[int, Query()] = 50,
) -> HTMLResponse:
    return _render_session(request, uow, session_id, page=page, limit=limit)


@router.get("/sessions/{session_id}/lookup", response_class=HTMLResponse)
def lookup_products_route(
    request: Request,
    session_id: uuid.UUID,
    uow: UnitOfWorkDep,
    q: Annotated[str | None, Query()] = None,
) -> HTMLResponse:
    view = get_stock_count_session(uow, session_id)
    if view is None:
        raise HTTPException(status_code=404, detail="Sayım oturumu bulunamadı.")
    if view.mode != "quick":
        raise HTTPException(status_code=400, detail="Arama yalnızca hızlı sayımda kullanılır.")

    categories = list_categories(uow)
    category_names = _category_index(categories)
    rows, _ = get_stock_overview(
        uow,
        category_id=view.category_id,
        query=q,
        limit=8,
    )
    existing = {item.product_id for item in view.items}
    return templates.TemplateResponse(
        request,
        "stock/_lookup.html",
        {
            "session": view,
            "rows": rows,
            "existing_ids": existing,
            "category_names": category_names,
            "q": q or "",
        },
    )


@router.post("/sessions/{session_id}/items")
def add_line_route(
    request: Request,
    session_id: uuid.UUID,
    uow: UnitOfWorkDep,
    product_id: Annotated[str, Form()],
) -> Response:
    try:
        view = add_stock_count_line(uow, session_id, uuid.UUID(product_id))
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Geçersiz ürün") from exc

    if _is_htmx(request):
        return templates.TemplateResponse(
            request,
            "stock/_quick_lines.html",
            {
                "session": view,
                "page_items": view.items,
                "total_items": len(view.items),
            },
        )
    return RedirectResponse(url=f"/stock/sessions/{session_id}", status_code=303)


@router.post("/sessions/{session_id}/count")
async def save_count_route(
    request: Request,
    session_id: uuid.UUID,
    uow: UnitOfWorkDep,
) -> Response:
    form = await request.form()
    counted = _parse_counted(form.multi_items())
    try:
        save_counted_quantities(uow, session_id, counted)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return RedirectResponse(
        url=f"/stock/sessions/{session_id}?msg=draft_saved", status_code=303
    )


@router.post("/sessions/{session_id}/save")
async def save_session_route(
    request: Request,
    session_id: uuid.UUID,
    uow: UnitOfWorkDep,
    actor: ActorDep,
) -> Response:
    form = await request.form()
    counted = _parse_counted(form.multi_items())
    try:
        save_and_complete_stock_count(uow, session_id, counted, actor=actor)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ConflictError as exc:
        return _render_session(request, uow, session_id, error=str(exc), status_code=409)
    except ValidationError as exc:
        return _render_session(request, uow, session_id, error=str(exc), status_code=400)
    return RedirectResponse(
        url=f"/stock/sessions/{session_id}?msg=saved", status_code=303
    )


@router.post("/sessions/{session_id}/refresh")
def refresh_session_route(
    session_id: uuid.UUID,
    uow: UnitOfWorkDep,
) -> Response:
    try:
        refresh_stock_count_session(uow, session_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return RedirectResponse(
        url=f"/stock/sessions/{session_id}?msg=refreshed", status_code=303
    )


@router.post("/sessions/{session_id}/complete")
def complete_session_route(
    request: Request,
    session_id: uuid.UUID,
    uow: UnitOfWorkDep,
    actor: ActorDep,
) -> Response:
    try:
        complete_stock_count_session(uow, session_id, actor=actor)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ConflictError as exc:
        return _render_session(request, uow, session_id, error=str(exc), status_code=409)
    except ValidationError as exc:
        return _render_session(request, uow, session_id, error=str(exc), status_code=400)
    return RedirectResponse(
        url=f"/stock/sessions/{session_id}?msg=saved", status_code=303
    )


@router.post("/sessions/{session_id}/cancel")
def cancel_session_route(
    request: Request,
    session_id: uuid.UUID,
    uow: UnitOfWorkDep,
    actor: ActorDep,
    reason: Annotated[str | None, Form()] = None,
) -> Response:
    try:
        cancel_stock_count_session(uow, session_id, actor=actor, reason=reason)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ConflictError as exc:
        return _render_session(request, uow, session_id, error=str(exc), status_code=409)
    except ValidationError as exc:
        return _render_session(request, uow, session_id, error=str(exc), status_code=400)
    return RedirectResponse(
        url=f"/stock/sessions/{session_id}?msg=cancelled", status_code=303
    )


@router.get("/export/xlsx")
def export_stock_route(
    uow: UnitOfWorkDep,
    category_id: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query()] = None,
    stock_status: Annotated[str, Query()] = "",
    reservation: Annotated[str, Query()] = "",
    in_stock: Annotated[bool, Query()] = False,
) -> Response:
    selected_stock, selected_reservation = _selected_stock_filters(
        stock_status, reservation
    )
    if not selected_stock and in_stock:
        selected_stock = "in_stock"
    content = export_stock_xlsx(
        uow,
        category_id=_optional_uuid(category_id),
        query=q,
        only_in_stock=in_stock,
        stock_status=selected_stock or None,
        reservation_status=selected_reservation or None,
    )
    filename = (
        "bayios-stok-stokta.xlsx"
        if selected_stock == "in_stock"
        else "bayios-stok.xlsx"
    )
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/print", response_class=HTMLResponse)
def print_count_list(
    request: Request,
    uow: UnitOfWorkDep,
    category_id: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query()] = None,
    stock_status: Annotated[str, Query()] = "",
    reservation: Annotated[str, Query()] = "",
    reserved_only: Annotated[bool, Query()] = False,
    in_stock: Annotated[bool, Query()] = False,
) -> HTMLResponse:
    selected_category = _optional_uuid(category_id)
    selected_stock, selected_reservation = _selected_stock_filters(
        stock_status, reservation
    )
    if not selected_stock and in_stock:
        selected_stock = "in_stock"
    if not selected_reservation and reserved_only:
        selected_reservation = "has"
    categories = list_categories(uow)
    category_names = _category_index(categories)
    rows, _ = get_stock_overview(
        uow,
        category_id=selected_category,
        query=q,
        limit=10_000,
        only_in_stock=in_stock,
        stock_status=selected_stock or None,
        reservation_status=selected_reservation or None,
    )

    grouped: dict[str, list] = {}
    for row in rows:
        name = category_names.get(row.product.category_id, "Kategorisiz")
        grouped.setdefault(name, []).append(row)
    groups = [
        {"name": name, "rows": grouped[name]}
        for name in sorted(grouped)
    ]

    category_name = (
        category_names.get(selected_category)
        if selected_category
        else "Tüm Kategoriler"
    )
    base = {
        "category_id": str(selected_category) if selected_category else "",
        "q": q or "",
    }
    return templates.TemplateResponse(
        request,
        "stock/print.html",
        {
            "active_nav": "stock",
            "groups": groups,
            "selected_category": selected_category,
            "category_name": category_name,
            "stock_status": selected_stock,
            "reservation_status": selected_reservation,
            "print_query": _filter_query(
                **base,
                stock_status=selected_stock,
                reservation=selected_reservation,
            ),
            "print_all_query": _filter_query(**base),
            "print_in_stock_query": _filter_query(**base, stock_status="in_stock"),
            "print_reserved_query": _filter_query(**base, reservation="has"),
            "generated_at": datetime.now(UTC),
        },
    )


def _render_session(
    request: Request,
    uow: UnitOfWork,
    session_id: uuid.UUID,
    error: str | None = None,
    status_code: int = 200,
    page: int = 1,
    limit: int = 50,
) -> HTMLResponse:
    view = get_stock_count_session(uow, session_id)
    if view is None:
        raise HTTPException(status_code=404, detail="Sayım oturumu bulunamadı.")

    page = max(1, page)
    limit = max(1, limit)
    total_items = len(view.items)
    if view.mode == "quick":
        page = 1
        total_pages = 1
        page_items = view.items
    else:
        total_pages = max(1, math.ceil(total_items / limit))
        page = min(page, total_pages)
        offset = (page - 1) * limit
        page_items = view.items[offset : offset + limit]

    context = {
        "active_nav": "stock",
        "session": view,
        "page_items": page_items,
        "page": page,
        "limit": limit,
        "total_pages": total_pages,
        "total_items": total_items,
        "error": error,
    }
    if _is_htmx(request):
        return templates.TemplateResponse(
            request, "stock/_quick_lines.html", context, status_code=status_code
        )
    return templates.TemplateResponse(
        request, "stock/session.html", context, status_code=status_code
    )
