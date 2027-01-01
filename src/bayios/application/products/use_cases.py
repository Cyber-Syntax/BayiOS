from __future__ import annotations

import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from bayios.adapters.db.models.inventory import StockMovement
from bayios.adapters.db.models.products import (
    Product,
    ProductExternalIdHistory,
    ProductPriceHistory,
)
from bayios.application.dealer_pricing import apply_dealer_pricing_values
from bayios.application.errors import (
    ConflictError,
    ProductAlreadyExistsError,
    ProductHasOpenReservationsError,
    ValidationError,
)
from bayios.application.inventory import add_product_category
from bayios.application.ports.unit_of_work import UnitOfWork
from bayios.application.tabular import (
    ColumnSpec,
    SheetSpec,
    write_csv,
    write_xlsx,
)
from bayios.domain.dealer_pricing import validate_floor_prices
from bayios.domain.inventory import StockSummary
from bayios.domain.products import (
    ActorContext,
    normalize_product_name,
    normalize_website_price,
)


@dataclass(frozen=True)
class ProductDetail:
    product: Product
    price_history: Sequence[ProductPriceHistory]
    stock_movements: Sequence[StockMovement]
    open_reservation: int


@dataclass(frozen=True)
class DealerPricingInput:
    """Cash/card floor prices and dealer note submitted from the edit form."""

    cash_floor_price: Decimal | None = None
    card_floor_price: Decimal | None = None
    note: str | None = None


def get_product(uow: UnitOfWork, product_id: uuid.UUID) -> Product | None:
    with uow:
        return uow.products.get_by_id(product_id)


def search_products(
    uow: UnitOfWork,
    query: str | None = None,
    category_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
    include_archived: bool = False,
    only_archived: bool = False,
    price_changed_since: datetime | None = None,
    stock_status: str | None = None,
    sort: str | None = None,
) -> tuple[Sequence[Product], int]:
    with uow:
        return uow.products.search(
            query=query,
            category_id=category_id,
            limit=limit,
            offset=offset,
            include_archived=include_archived,
            only_archived=only_archived,
            price_changed_since=price_changed_since,
            stock_status=stock_status,
            sort=sort,
        )


def create_manual_product(
    uow: UnitOfWork,
    name: str,
    regular_price: Decimal | None = None,
    website_discounted_price: Decimal | None = None,
    cost_price: Decimal | None = None,
    physical_stock: int = 0,
    category_id: uuid.UUID | None = None,
    actor: ActorContext | None = None,
    *,
    external_id: str | None = None,
    dealer_pricing: DealerPricingInput | None = None,
) -> Product:
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Ürün adı boş olamaz.")
    website_discounted_price = normalize_website_price(website_discounted_price)
    norm_name = normalize_product_name(clean_name)
    new_external_id = (external_id or "").strip() or None
    now = datetime.now(UTC)
    actor = actor or ActorContext()

    floors: tuple[Decimal | None, Decimal | None] | None = None
    if dealer_pricing is not None:
        try:
            floors = validate_floor_prices(
                dealer_pricing.cash_floor_price,
                dealer_pricing.card_floor_price,
            )
        except ValueError as exc:
            raise ValidationError(
                "Nakit ve kart taban fiyatları negatif olamaz."
            ) from exc

    with uow:
        existing = uow.products.get_by_normalized_name(norm_name)
        if existing is not None:
            raise ProductAlreadyExistsError(
                f"'{clean_name}' adında bir ürün zaten mevcut."
            )
        if new_external_id is not None:
            owner = uow.products.get_by_external_id_including_history(new_external_id)
            if owner is not None:
                raise ProductAlreadyExistsError(
                    f"Ürün ID başka bir üründe kullanılıyor: {new_external_id}"
                )
        if category_id is not None and uow.products.get_category(category_id) is None:
            raise ValueError("Seçilen kategori bulunamadı.")

        prod_id = uuid.uuid4()
        product = Product(
            id=prod_id,
            name=clean_name,
            name_normalized=norm_name,
            external_id=new_external_id,
            regular_price=regular_price,
            website_discounted_price=website_discounted_price,
            cost_price=cost_price,
            physical_stock=physical_stock,
            category_id=category_id,
            last_seen_at=now,
            last_price_changed_at=now
            if (regular_price is not None or website_discounted_price is not None)
            else None,
        )
        uow.products.add(product)

        if regular_price is not None:
            uow.products.add_price_history(
                ProductPriceHistory(
                    id=uuid.uuid4(),
                    product_id=prod_id,
                    field_name="regular_price",
                    old_value=None,
                    new_value=regular_price,
                    source="manual",
                    changed_at=now,
                    recorded_at=now,
                    changed_by_name=actor.worker_name,
                    changed_by_device=actor.device_name,
                )
            )
        if website_discounted_price is not None:
            uow.products.add_price_history(
                ProductPriceHistory(
                    id=uuid.uuid4(),
                    product_id=prod_id,
                    field_name="website_discounted_price",
                    old_value=None,
                    new_value=website_discounted_price,
                    source="manual",
                    changed_at=now,
                    recorded_at=now,
                    changed_by_name=actor.worker_name,
                    changed_by_device=actor.device_name,
                )
            )
        if cost_price is not None:
            uow.products.add_price_history(
                ProductPriceHistory(
                    id=uuid.uuid4(),
                    product_id=prod_id,
                    field_name="cost_price",
                    old_value=None,
                    new_value=cost_price,
                    source="manual",
                    changed_at=now,
                    recorded_at=now,
                    changed_by_name=actor.worker_name,
                    changed_by_device=actor.device_name,
                )
            )
        if dealer_pricing is not None and floors is not None:
            clean_note = (dealer_pricing.note or "").strip() or None
            if floors[0] is not None or floors[1] is not None or clean_note is not None:
                apply_dealer_pricing_values(
                    uow,
                    product_id=prod_id,
                    cash_floor_price=floors[0],
                    card_floor_price=floors[1],
                    note=dealer_pricing.note,
                    actor=actor,
                    now=now,
                )
        if physical_stock != 0:
            uow.products.add_stock_movement(
                StockMovement(
                    id=uuid.uuid4(),
                    product_id=prod_id,
                    movement_type="manual_adjustment",
                    quantity_delta=physical_stock,
                    quantity_before=0,
                    quantity_after=physical_stock,
                    note="Manuel ürün ekleme başlangıç stoku",
                    created_at=now,
                    created_by_name=actor.worker_name,
                    created_by_device=actor.device_name,
                )
            )
        uow.commit()
        return product


def update_product(
    uow: UnitOfWork,
    product_id: uuid.UUID,
    name: str,
    regular_price: Decimal | None = None,
    website_discounted_price: Decimal | None = None,
    cost_price: Decimal | None = None,
    category_id: uuid.UUID | None = None,
    actor: ActorContext | None = None,
    *,
    external_id: str | None = None,
    new_category_name: str | None = None,
    dealer_pricing: DealerPricingInput | None = None,
    physical_stock: int | None = None,
    expected_updated_at: str | None = None,
    expected_dealer_pricing_updated_at: str | None = None,
) -> Product:
    """Update every editable product field in a single transaction.

    external_id=None keeps the current scraper id, while an empty string clears
    it and keeps the old value as an alias. dealer_pricing=None and
    physical_stock=None leave those sections untouched. Only real changes create
    price history, dealer pricing history or a stock movement, so an unchanged
    physical stock does not append a manual_adjustment row.
    """
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Ürün adı boş olamaz.")
    website_discounted_price = normalize_website_price(website_discounted_price)
    norm_name = normalize_product_name(clean_name)
    now = datetime.now(UTC)
    actor = actor or ActorContext()

    floors: tuple[Decimal | None, Decimal | None] | None = None
    if dealer_pricing is not None:
        try:
            floors = validate_floor_prices(
                dealer_pricing.cash_floor_price,
                dealer_pricing.card_floor_price,
            )
        except ValueError as exc:
            raise ValidationError(
                "Nakit ve kart taban fiyatları negatif olamaz."
            ) from exc
    if physical_stock is not None and physical_stock < 0:
        raise ValidationError("Fiziksel stok negatif olamaz.")

    with uow:
        product = uow.products.get_for_update(product_id)
        if product is None:
            raise ValueError("Ürün bulunamadı.")
        if (
            expected_updated_at is not None
            and product.updated_at.isoformat() != expected_updated_at
        ):
            raise ConflictError(
                "Ürün başka bir kullanıcı tarafından güncellendi. "
                "Sayfayı yenileyip değişikliklerinizi tekrar kontrol edin."
            )
        if expected_dealer_pricing_updated_at is not None:
            current_pricing = uow.dealer_pricing.get_for_update(product.id)
            current_pricing_version = (
                current_pricing.updated_at.isoformat() if current_pricing else "none"
            )
            if current_pricing_version != expected_dealer_pricing_updated_at:
                raise ConflictError(
                    "Ürün başka bir kullanıcı tarafından güncellendi. "
                    "Sayfayı yenileyip değişikliklerinizi tekrar kontrol edin."
                )

        creating_category = bool(new_category_name and new_category_name.strip())
        if (
            not creating_category
            and category_id is not None
            and uow.products.get_category(category_id) is None
        ):
            raise ValueError("Seçilen kategori bulunamadı.")

        name_changed = norm_name != product.name_normalized
        if name_changed:
            duplicate = uow.products.get_by_normalized_name(norm_name)
            if duplicate is not None and duplicate.id != product.id:
                raise ProductAlreadyExistsError(
                    f"'{clean_name}' adında bir ürün zaten mevcut."
                )

        # Every validation above runs before the first write; only real changes
        # reach the repositories below so no-op edits stay silent.
        external_changed, resolved_external_id = _resolve_external_id(
            uow, product, external_id
        )
        if creating_category:
            category_id = add_product_category(uow, new_category_name).id
        if name_changed:
            product.name = clean_name
            product.name_normalized = norm_name
        if external_changed:
            _write_external_id(uow, product, resolved_external_id, now)

        price_changes = (
            ("regular_price", product.regular_price, regular_price),
            (
                "website_discounted_price",
                product.website_discounted_price,
                website_discounted_price,
            ),
            ("cost_price", product.cost_price, cost_price),
        )
        price_changed = False
        for field_name, old_value, new_value in price_changes:
            if old_value == new_value:
                continue
            uow.products.add_price_history(
                ProductPriceHistory(
                    id=uuid.uuid4(),
                    product_id=product.id,
                    field_name=field_name,
                    old_value=old_value,
                    new_value=new_value,
                    source="manual",
                    changed_at=now,
                    recorded_at=now,
                    changed_by_name=actor.worker_name,
                    changed_by_device=actor.device_name,
                )
            )
            setattr(product, field_name, new_value)
            price_changed = True

        if price_changed:
            product.last_price_changed_at = now

        product.category_id = category_id

        if dealer_pricing is not None and floors is not None:
            existing = uow.dealer_pricing.get(product.id)
            clean_note = (dealer_pricing.note or "").strip() or None
            if (
                existing is not None
                or floors[0] is not None
                or floors[1] is not None
                or clean_note is not None
            ):
                apply_dealer_pricing_values(
                    uow,
                    product_id=product.id,
                    cash_floor_price=floors[0],
                    card_floor_price=floors[1],
                    note=dealer_pricing.note,
                    actor=actor,
                    now=now,
                )

        if physical_stock is not None and physical_stock != product.physical_stock:
            old_stock = product.physical_stock
            product.physical_stock = physical_stock
            uow.products.add_stock_movement(
                StockMovement(
                    id=uuid.uuid4(),
                    product_id=product.id,
                    movement_type="manual_adjustment",
                    quantity_delta=physical_stock - old_stock,
                    quantity_before=old_stock,
                    quantity_after=physical_stock,
                    note="Manuel stok düzeltmesi",
                    created_at=now,
                    created_by_name=actor.worker_name,
                    created_by_device=actor.device_name,
                )
            )

        uow.commit()
        return product


def _resolve_external_id(
    uow: UnitOfWork,
    product: Product,
    raw_external_id: str | None,
) -> tuple[bool, str | None]:
    """Validate the requested scraper id without touching the product.

    Returns (changed, resolved_id). A replaced id stays resolvable through the
    alias table, while an id that belongs to another product (current or alias)
    raises a typed conflict.
    """
    if raw_external_id is None:
        return False, product.external_id
    new_id = raw_external_id.strip() or None
    if new_id == product.external_id:
        return False, new_id
    if new_id is not None:
        owner = uow.products.get_by_external_id_including_history(new_id)
        if owner is not None and owner.id != product.id:
            raise ValidationError(
                f"Ürün ID başka bir üründe kullanılıyor: {new_id}"
            )
    return True, new_id


def _write_external_id(
    uow: UnitOfWork,
    product: Product,
    new_id: str | None,
    now: datetime,
) -> None:
    """Persist a validated scraper id change inside the caller transaction.

    The replaced id becomes an alias and re-adopting an old id removes its alias
    row instead of leaving a duplicate.
    """
    old_id = product.external_id
    if old_id:
        history_ids = {
            entry.external_id for entry in uow.products.get_external_id_history()
        }
        if old_id not in history_ids:
            uow.products.add_external_id_history(
                ProductExternalIdHistory(
                    id=uuid.uuid4(),
                    product_id=product.id,
                    external_id=old_id,
                    created_at=now,
                )
            )
    if new_id is not None:
        uow.products.delete_external_id_history(new_id)
    product.external_id = new_id


def archive_products(
    uow: UnitOfWork, product_ids: Sequence[uuid.UUID], archive: bool = True
) -> int:
    with uow:
        count = uow.products.set_archived(product_ids, archived=archive)
        uow.commit()
        return count


def delete_products(uow: UnitOfWork, product_ids: Sequence[uuid.UUID]) -> int:
    with uow:
        blocked = uow.reservations.open_product_ids(list(product_ids))
        if blocked:
            raise ProductHasOpenReservationsError(
                f"{len(blocked)} ürün açık rezervasyonda olduğu için silinemez. "
                "Önce ilgili rezervasyon satırlarını teslim edin veya iptal edin."
            )
        count = uow.products.delete_products(product_ids)
        uow.commit()
        return count


def assign_products_category(
    uow: UnitOfWork,
    product_ids: Sequence[uuid.UUID],
    category_id: uuid.UUID | None,
) -> int:
    with uow:
        if category_id is not None and uow.products.get_category(category_id) is None:
            raise ValueError("Seçilen kategori bulunamadı.")
        count = uow.products.set_category(product_ids, category_id)
        uow.commit()
        return count


def adjust_product_stock(
    uow: UnitOfWork,
    product_id: uuid.UUID,
    new_physical_stock: int,
    note: str | None = None,
    actor: ActorContext | None = None,
) -> Product:
    now = datetime.now(UTC)
    actor = actor or ActorContext()

    with uow:
        product = uow.products.get_for_update(product_id)
        if product is None:
            raise ValueError("Ürün bulunamadı.")

        old_stock = product.physical_stock
        delta = new_physical_stock - old_stock
        product.physical_stock = new_physical_stock

        if delta != 0:
            uow.products.add_stock_movement(
                StockMovement(
                    id=uuid.uuid4(),
                    product_id=product.id,
                    movement_type="manual_adjustment",
                    quantity_delta=delta,
                    quantity_before=old_stock,
                    quantity_after=new_physical_stock,
                    note=note or "Manuel stok düzeltmesi",
                    created_at=now,
                    created_by_name=actor.worker_name,
                    created_by_device=actor.device_name,
                )
            )
        uow.commit()
        return product


def get_product_detail(
    uow: UnitOfWork,
    product_id: uuid.UUID,
    open_reservations: dict[uuid.UUID, int] | None = None,
) -> ProductDetail | None:
    with uow:
        product = uow.products.get_by_id(product_id)
        if product is None:
            return None
        price_history = uow.products.get_price_history(product_id)
        stock_movements = uow.products.get_stock_movements(product_id)

        if open_reservations is None:
            open_reservations = dict(
                uow.reservations.open_quantity_by_product([product.id])
            )

        summary = StockSummary(
            physical=product.physical_stock,
            open_reservation=open_reservations.get(product.id, 0),
        )

        return ProductDetail(
            product=product,
            price_history=price_history,
            stock_movements=stock_movements,
            open_reservation=summary.open_reservation,
        )


PRODUCT_EXPORT_HEADERS = (
    "Ürün ID",
    "Ürün Adı",
    "Kategori",
    "Perakende Fiyat",
    "Oliz İndirimli Fiyat",
    "Fiziksel Stok",
    "Alış Fiyatı",
    "Kredi Kartı Taban Fiyatı",
    "Nakit Taban Fiyatı",
    "Aktif Kampanya",
    "Ürün Özellikleri (JSON)",
    "scraped_at",
)


def export_products_csv(
    uow: UnitOfWork,
    *,
    query: str | None = None,
    category_id: uuid.UUID | None = None,
    include_archived: bool = True,
    only_archived: bool = False,
    price_changed_since: datetime | None = None,
    stock_status: str | None = None,
) -> bytes:
    rows = _product_export_rows(
        uow,
        query=query,
        category_id=category_id,
        include_archived=include_archived,
        only_archived=only_archived,
        price_changed_since=price_changed_since,
        stock_status=stock_status,
    )
    return write_csv(
        PRODUCT_EXPORT_HEADERS,
        [
            (
                row["external_id"],
                row["product_name"],
                row["category"],
                row["regular_price"],
                row["website_discounted_price"],
                row["physical_stock"],
                row["cost_price"],
                row["card_floor_price"],
                row["cash_floor_price"],
                row["active_campaigns"],
                row["details"],
                row["scraped_at"],
            )
            for row in rows
        ],
    )


def export_products_xlsx(
    uow: UnitOfWork,
    *,
    query: str | None = None,
    category_id: uuid.UUID | None = None,
    include_archived: bool = True,
    only_archived: bool = False,
    price_changed_since: datetime | None = None,
    stock_status: str | None = None,
) -> bytes:
    rows = _product_export_rows(
        uow,
        query=query,
        category_id=category_id,
        include_archived=include_archived,
        only_archived=only_archived,
        price_changed_since=price_changed_since,
        stock_status=stock_status,
    )
    sheet = SheetSpec(
        title="Ürünler",
        columns=(
            ColumnSpec("Ürün ID", "external_id", "text", 18),
            ColumnSpec("Ürün Adı", "product_name", "text", 32),
            ColumnSpec("Kategori", "category", "text", 22),
            ColumnSpec("Perakende Fiyat", "regular_price", "money", 16),
            ColumnSpec("Oliz İndirimli Fiyat", "website_discounted_price", "money", 18),
            ColumnSpec("Fiziksel Stok", "physical_stock", "int", 14),
            ColumnSpec("Alış Fiyatı", "cost_price", "money", 14),
            ColumnSpec("Kredi Kartı Taban Fiyatı", "card_floor_price", "money", 22),
            ColumnSpec("Nakit Taban Fiyatı", "cash_floor_price", "money", 20),
            ColumnSpec("Aktif Kampanya", "active_campaigns", "text", 34),
            ColumnSpec("Ürün Özellikleri (JSON)", "details", "text", 60),
            ColumnSpec("scraped_at", "scraped_at", "text", 22),
        ),
        rows=rows,
        instructions=(
            ("Ürün ID", "Opsiyonel", "Scraper ID'si; baştaki sıfırlar korunur. Boşsa ada göre eşleşir."),
            ("Ürün Adı", "Zorunlu", "Ürün kimliği; baştaki sıfırlar korunur."),
            ("Kategori", "Opsiyonel", "Boşsa mevcut kategori korunur; yeni ad otomatik oluşturulur."),
            ("Perakende Fiyat", "Opsiyonel", "Boşsa korunur; - yazılırsa temizlenir."),
            ("Oliz İndirimli Fiyat", "Opsiyonel", "Boş veya 0 ise güncellemede mevcut Oliz fiyatı silinir; doluysa güncellenir."),
            ("Fiziksel Stok", "Opsiyonel", "Boşsa korunur; 0 stoğu sıfırlar."),
            ("Alış Fiyatı", "Opsiyonel", "Maliyet fiyatı; boşsa korunur, - temizler."),
            ("Kredi Kartı Taban Fiyatı", "Opsiyonel", "Boşsa korunur; - temizler."),
            ("Nakit Taban Fiyatı", "Opsiyonel", "Boşsa korunur; - temizler."),
            ("Aktif Kampanya", "Salt okunur", "Sadece bilgi amaçlıdır; içe aktarmada kullanılmaz."),
        ),
    )
    return write_xlsx((sheet,))


def _product_export_rows(
    uow: UnitOfWork,
    *,
    query: str | None = None,
    category_id: uuid.UUID | None = None,
    include_archived: bool = True,
    only_archived: bool = False,
    price_changed_since: datetime | None = None,
    stock_status: str | None = None,
) -> list[dict[str, object]]:
    now = datetime.now(UTC)
    with uow:
        products = []
        page_size = 1_000
        after = None
        while True:
            page, _total = uow.products.search(
                query=query,
                category_id=category_id,
                include_archived=include_archived,
                only_archived=only_archived,
                price_changed_since=price_changed_since,
                stock_status=stock_status,
                limit=page_size,
                after=after,
            )
            products.extend(page)
            if not page:
                break
            last_product = page[-1]
            after = (last_product.name, last_product.id)
        category_names = {c.id: c.name for c in uow.products.get_categories()}
        pricing = uow.dealer_pricing.get_many([product.id for product in products])
        campaigns, _ = uow.campaigns.list(
            state="active", as_of=now, limit=10_000
        )
        links_by_version = uow.campaigns.get_version_products_for_versions(
            [version.id for _, version in campaigns]
        )
        active_campaigns: dict[uuid.UUID, set[str]] = {}
        for _campaign, version in campaigns:
            if not (version.starts_at <= now <= version.ends_at):
                continue
            for link in links_by_version.get(version.id, ()):
                if link.product_id is not None:
                    active_campaigns.setdefault(link.product_id, set()).add(
                        version.name
                    )

    rows: list[dict[str, object]] = []
    for product in products:
        dealer = pricing.get(product.id)
        rows.append(
            {
                "external_id": product.external_id or "",
                "product_name": product.name,
                "category": category_names.get(product.category_id, ""),
                "regular_price": product.regular_price,
                "website_discounted_price": product.website_discounted_price,
                "physical_stock": product.physical_stock,
                "cost_price": product.cost_price,
                "card_floor_price": (
                    dealer.card_floor_price if dealer is not None else None
                ),
                "cash_floor_price": (
                    dealer.cash_floor_price if dealer is not None else None
                ),
                "active_campaigns": "; ".join(
                    sorted(active_campaigns.get(product.id, set()))
                ),
                "details": (
                    json.dumps(product.details, ensure_ascii=False)
                    if product.details
                    else ""
                ),
                "scraped_at": (
                    product.scraped_at.isoformat() if product.scraped_at else ""
                ),
            }
        )
    return rows
