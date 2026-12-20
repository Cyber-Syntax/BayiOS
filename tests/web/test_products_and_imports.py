from __future__ import annotations

import base64
import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from html import unescape
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from bayios.adapters.db.models.campaigns import DealerPricing
from bayios.adapters.db.models.products import Product
from bayios.bootstrap import ApplicationSettings
from bayios.main import create_app
from bayios.web.deps import get_unit_of_work
from tests.fakes import FakeUnitOfWork


def test_navigation_has_no_quick_delivery_tab(client: TestClient) -> None:
    response = client.get("/products")

    assert "Hızlı Teslim" not in response.text
    assert "/quick-deliveries" not in response.text



def test_product_list_has_sticky_bars_and_bulk_select_all(
    client: TestClient,
) -> None:
    response = client.get("/products")

    assert "products-toolbar" in response.text
    assert "bulk-bar-sticky" in response.text
    assert response.text.count("product-checkbox-all") >= 2
    assert "Tümünü seç" in response.text
    assert "max-width: 1023px" not in response.text



@pytest.fixture
def fake_uow() -> FakeUnitOfWork:
    uow = FakeUnitOfWork()
    p1 = Product(
        id=uuid.uuid4(),
        name="07325 A",
        name_normalized="07325 a",
        regular_price=Decimal("38099.00"),
        website_discounted_price=Decimal("34099.00"),
        physical_stock=5,
        updated_at=datetime(2026, 12, 6, tzinfo=UTC),
    )
    uow.products.add(p1)
    return uow


@pytest.fixture
def client(fake_uow: FakeUnitOfWork) -> TestClient:
    settings = ApplicationSettings(
        database_url="postgresql+psycopg://user:pass@localhost:5432/bayios"
    )
    app = create_app(settings)
    app.dependency_overrides[get_unit_of_work] = lambda: fake_uow
    return TestClient(app)




def test_legacy_stock_movement_note_is_shown_in_turkish(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    from datetime import UTC, datetime

    from bayios.adapters.db.models.inventory import StockMovement

    product = next(iter(fake_uow.products.get_all()))
    note = "Stock update from bayios-urunler-20-11-2026-17-54.xlsx"
    fake_uow.products.add_stock_movement(
        StockMovement(
            id=uuid.uuid4(),
            product_id=product.id,
            movement_type="csv_update",
            quantity_delta=1,
            quantity_before=0,
            quantity_after=1,
            note=note,
            created_at=datetime.now(UTC),
            created_by_name="Sistem",
        )
    )

    page = client.get(f"/products/{product.id}")

    assert page.status_code == 200
    assert (
        "Stok güncellemesi: bayios-urunler-20-11-2026-17-54.xlsx" in page.text
    )
    assert "Stock update from" not in page.text
    # Append-only kayıt değişmez; çeviri yalnız sunumda.
    assert fake_uow.products.get_stock_movements(product.id)[0].note == note

def test_price_history_shows_turkish_field_and_source_labels(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    from datetime import UTC, datetime

    from bayios.adapters.db.models.products import ProductPriceHistory

    product = next(iter(fake_uow.products.get_all()))
    now = datetime.now(UTC)
    for field_name, source in (
        ("cost_price", "manual"),
        ("regular_price", "csv_import"),
        ("website_discounted_price", "scraper_import"),
    ):
        fake_uow.products.add_price_history(
            ProductPriceHistory(
                id=uuid.uuid4(),
                product_id=product.id,
                field_name=field_name,
                old_value=Decimal(100),
                new_value=Decimal(200),
                source=source,
                changed_at=now,
                changed_by_name="Test",
            )
        )

    page = client.get(f"/products/{product.id}")

    assert page.status_code == 200
    assert "Alış Maliyeti" in page.text
    assert ">CSV İçe Aktarma<" in page.text
    assert ">Scraper İçe Aktarma<" in page.text
    assert ">Manuel<" in page.text
    # Alan adı yalnız form input adında (name="cost_price") geçebilir; fiyat
    # geçmişi hücresinde ham değer görünmemeli.
    assert ">cost_price<" not in page.text
    assert ">csv_import<" not in page.text
    assert ">manual<" not in page.text

    history = fake_uow.products.get_price_history(product.id)
    assert {row.field_name for row in history} == {
        "cost_price",
        "regular_price",
        "website_discounted_price",
    }
    assert {row.source for row in history} == {
        "manual",
        "csv_import",
        "scraper_import",
    }

def test_get_products_list_renders_html(client: TestClient) -> None:
    response = client.get("/products")
    assert response.status_code == 200
    assert "Ürünler" in response.text
    assert "07325 A" in response.text
    assert "38.099,00 TL" in response.text
    assert "products-toolbar" in response.text


def test_products_new_query_opens_create_modal(client: TestClient) -> None:
    response = client.get("/products?new=1")

    assert response.status_code == 200
    assert "showNewModal: true" in response.text


def test_get_products_list_shows_at_most_25_per_page(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    for index in range(30):
        name = f"Ürün {index:03d}"
        fake_uow.products.add(
            Product(
                id=uuid.uuid4(),
                name=name,
                name_normalized=name.lower(),
                regular_price=Decimal("100.00"),
                physical_stock=1,
            )
        )

    first_page = client.get("/products")
    assert first_page.status_code == 200
    assert first_page.text.count('class="product-checkbox"') == 25
    assert "Toplam 31 ürün" in first_page.text
    assert "page=2" in first_page.text

    second_page = client.get("/products?page=2")
    assert second_page.status_code == 200
    assert second_page.text.count('class="product-checkbox"') == 6


def _add_products(uow: FakeUnitOfWork, count: int, prefix: str = "Ürün") -> None:
    for index in range(count):
        name = f"{prefix} {index:04d}"
        uow.products.add(
            Product(
                id=uuid.uuid4(),
                name=name,
                name_normalized=name.lower(),
                regular_price=Decimal("100.00"),
                physical_stock=1,
            )
        )


def _selected_page_size(html: str) -> int:
    import re

    select = html.split('id="limit-filter"', 1)[1].split("</select>", 1)[0]
    match = re.search(r'<option value="([0-9]+)" selected>', select)
    assert match is not None, "sayfa boyutu seçicisinde seçili seçenek yok"
    return int(match.group(1))



def _product_with_stock(
    uow: FakeUnitOfWork,
    name: str,
    stock: int,
    price_changed_at: datetime | None = None,
) -> Product:
    product = Product(
        id=uuid.uuid4(),
        name=name,
        name_normalized=name.lower(),
        regular_price=Decimal(1000),
        physical_stock=stock,
        last_price_changed_at=price_changed_at,
    )
    uow.products.add(product)
    return product


def test_product_stock_status_quick_filter(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    _product_with_stock(fake_uow, "Stokta Ürün", 5)
    _product_with_stock(fake_uow, "Stok Yok Ürün", 0)
    _product_with_stock(fake_uow, "Negatif Ürün", -2)

    in_stock = client.get("/products?status=all&stock_status=in_stock")
    assert in_stock.text.count('class="product-checkbox"') == 2  # fixture + Stokta
    assert "Stokta Ürün" in in_stock.text
    assert "Stok Yok Ürün" not in in_stock.text
    assert "Negatif Ürün" not in in_stock.text
    assert '<option value="in_stock" selected>' in in_stock.text

    out_of_stock = client.get("/products?status=all&stock_status=out_of_stock")
    assert out_of_stock.text.count('class="product-checkbox"') == 1
    assert "Stok Yok Ürün" in out_of_stock.text

    negative = client.get("/products?status=all&stock_status=negative")
    assert negative.text.count('class="product-checkbox"') == 1
    assert "Negatif Ürün" in negative.text

    invalid = client.get("/products?status=all&stock_status=bogus")
    assert invalid.text.count('class="product-checkbox"') == 4


def test_product_price_changed_quick_filter_and_latest_sort(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    now = datetime.now(UTC)
    recent = _product_with_stock(fake_uow, "Yeni Fiyatlı", 1, now - timedelta(days=2))
    mid = _product_with_stock(fake_uow, "Orta Fiyatlı", 1, now - timedelta(days=20))
    old = _product_with_stock(fake_uow, "Eski Fiyatlı", 1, now - timedelta(days=40))
    _product_with_stock(fake_uow, "Hiç Değişmeyen", 1)  # no last change

    week = client.get("/products?status=all&price_changed=7d")
    assert week.text.count('class="product-checkbox"') == 1
    assert recent.name in week.text
    assert mid.name not in week.text

    month = client.get("/products?status=all&price_changed=30d")
    assert month.text.count('class="product-checkbox"') == 2
    assert recent.name in month.text and mid.name in month.text
    assert old.name not in month.text

    latest = client.get("/products?status=all&price_changed=latest")
    first_row = latest.text.split('class="product-checkbox"', 1)[1]
    assert first_row.index(recent.name) < first_row.index(mid.name)
    assert first_row.index(mid.name) < first_row.index(old.name)
    assert first_row.index(old.name) < first_row.index("Hiç Değişmeyen")
    assert '<input type="hidden" name="sort" value="price_changed_desc">' in latest.text


def test_product_sort_header_toggles_and_keeps_filters(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    now = datetime.now(UTC)
    old = _product_with_stock(fake_uow, "Eski Fiyatlı", 1, now - timedelta(days=40))
    recent = _product_with_stock(fake_uow, "Yeni Fiyatlı", 1, now - timedelta(days=1))

    ascending = client.get("/products?status=all&sort=price_changed_asc&stock_status=in_stock")

    assert ascending.status_code == 200
    assert 'aria-sort="ascending"' in ascending.text
    first_row = ascending.text.split('class="product-checkbox"', 1)[1]
    assert first_row.index(old.name) < first_row.index(recent.name)
    # Header toggles to descending while keeping the stock filter.
    assert "stock_status=in_stock" in ascending.text
    assert "sort=price_changed_desc" in ascending.text

    descending = client.get("/products?status=all&sort=price_changed_desc&stock_status=in_stock")
    assert 'aria-sort="descending"' in descending.text
    first_row = descending.text.split('class="product-checkbox"', 1)[1]
    assert first_row.index(recent.name) < first_row.index(old.name)


def test_product_quick_filters_survive_detail_links_and_exports(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    now = datetime.now(UTC)
    _product_with_stock(fake_uow, "Filtre Ürünü", 5, now - timedelta(days=1))

    response = client.get(
        "/products?q=Filtre&price_changed=7d&stock_status=in_stock&limit=50"
    )
    expected_return_to = (
        "/products?q=Filtre&price_changed=7d&stock_status=in_stock&limit=50"
    )

    links = re.findall(r'href="([^"]*return_to=[^"]*)"', response.text)
    assert links
    for href in links:
        values = parse_qs(urlsplit(unescape(href)).query)["return_to"]
        assert values == [expected_return_to]

    export_links = [
        unescape(href)
        for href in re.findall(r'href="(/products/export/[^"]*)"', response.text)
    ]
    assert export_links
    assert all("q=Filtre" in href for href in export_links)
    assert all("price_changed=7d" in href for href in export_links)
    assert all("stock_status=in_stock" in href for href in export_links)


def test_product_exports_use_quick_filters(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    now = datetime.now(UTC)
    _product_with_stock(fake_uow, "Stokta Olan", 4, now - timedelta(days=1))
    _product_with_stock(fake_uow, "Stokta Olmayan", 0, now - timedelta(days=40))

    stock_export = client.get("/products/export/csv?status=all&stock_status=in_stock")
    assert stock_export.status_code == 200
    assert "Stokta Olan" in stock_export.text
    assert "Stokta Olmayan" not in stock_export.text

    price_export = client.get("/products/export/csv?status=all&price_changed=7d")
    assert "Stokta Olan" in price_export.text
    assert "Stokta Olmayan" not in price_export.text

def test_product_list_page_size_selector_defaults_to_25(client: TestClient) -> None:
    html = client.get("/products").text

    assert 'id="limit-filter"' in html
    assert 'name="limit"' in html
    for option in ("25", "50", "100", "150", "200", "250", "350"):
        assert f'<option value="{option}"' in html
    # Performance measurement capped the list at 350 rows (plan.md milestone 8).
    assert '<option value="500"' not in html
    assert '<option value="1000"' not in html
    assert _selected_page_size(html) == 25
    assert "change from:#limit-filter" in html

    search_form = html.split('id="search-form"', 1)[1].split("</form>", 1)[0]
    # No page field: a page size change submits the filters only and lands on page 1.
    assert 'name="page"' not in search_form


def test_product_list_page_size_honors_supported_values(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    _add_products(fake_uow, 120)

    first_page = client.get("/products?limit=100")
    assert first_page.status_code == 200
    assert first_page.text.count('class="product-checkbox"') == 100
    assert _selected_page_size(first_page.text) == 100
    assert "limit=100" in first_page.text

    second_page = client.get("/products?limit=100&page=2")
    assert second_page.status_code == 200
    assert second_page.text.count('class="product-checkbox"') == 21
    assert _selected_page_size(second_page.text) == 100


@pytest.mark.parametrize(
    ("query", "expected_size"),
    [
        ("limit=1000", 350),
        ("limit=500", 350),
        ("limit=420", 350),
        ("limit=350", 350),
        ("limit=349", 250),
        ("limit=37", 25),
        ("limit=1", 25),
        ("limit=0", 25),
        ("limit=-9", 25),
        ("limit=", 25),
        ("limit=abc", 25),
    ],
)
def test_product_list_page_size_clamps_invalid_and_over_limit_values(
    client: TestClient,
    fake_uow: FakeUnitOfWork,
    query: str,
    expected_size: int,
) -> None:
    _add_products(fake_uow, 400)

    response = client.get(f"/products?{query}")

    assert response.status_code == 200
    assert response.text.count('class="product-checkbox"') == expected_size
    assert _selected_page_size(response.text) == expected_size
    assert "Toplam 401 ürün" in response.text


def test_product_list_page_size_survives_search_and_pagination(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    _add_products(fake_uow, 60, prefix="Katalog")
    _add_products(fake_uow, 5, prefix="Diğer")

    page = client.get("/products?q=Katalog&status=all&limit=50")
    html = page.text
    assert page.status_code == 200
    assert html.count('class="product-checkbox"') == 50
    assert _selected_page_size(html) == 50
    assert "Toplam 60 ürün" in html
    footer = html.split('class="table-footer"', 1)[1]
    assert "q=Katalog" in footer
    assert "status=all" in footer
    assert "limit=50" in footer
    assert "page=2" in footer
    assert '<input type="hidden" name="limit" value="50">' in footer

    second_page = client.get("/products?q=Katalog&status=all&limit=50&page=2")
    assert second_page.text.count('class="product-checkbox"') == 10
    assert _selected_page_size(second_page.text) == 50

    partial = client.get(
        "/products?q=Katalog&status=all&limit=50&page=2",
        headers={"HX-Request": "true"},
    )
    assert partial.status_code == 200
    assert partial.text.count('class="product-checkbox"') == 10
    assert "limit=50" in partial.text
    assert 'id="limit-filter"' not in partial.text
    assert "<!doctype html>" not in partial.text


def test_product_status_filter_is_exclusive(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    active = Product(
        id=uuid.uuid4(),
        name="Test Aktif",
        name_normalized="test aktif",
        regular_price=Decimal("100.00"),
        physical_stock=1,
    )
    archived = Product(
        id=uuid.uuid4(),
        name="Test Arşiv",
        name_normalized="test arşiv",
        regular_price=Decimal("200.00"),
        physical_stock=1,
        is_archived=True,
    )
    fake_uow.products.add(active)
    fake_uow.products.add(archived)

    active_page = client.get("/products?q=Test")
    assert active_page.status_code == 200
    assert "Test Aktif" in active_page.text
    assert "Test Arşiv" not in active_page.text

    archived_page = client.get("/products?q=Test&status=archived")
    assert archived_page.status_code == 200
    assert "Test Arşiv" in archived_page.text
    assert "Test Aktif" not in archived_page.text

    all_page = client.get("/products?q=Test&status=all")
    assert all_page.status_code == 200
    assert "Test Aktif" in all_page.text
    assert "Test Arşiv" in all_page.text


def test_product_bulk_panel_groups_actions(client: TestClient) -> None:
    response = client.get("/products")

    assert "bulk-category-form" in response.text
    assert "bulk-archive-group" in response.text
    assert "selectedHasActive()" in response.text
    assert "selectedHasArchived()" in response.text


def test_product_bulk_alpine_expression_stays_inside_attribute(
    client: TestClient,
) -> None:
    from html.parser import HTMLParser

    class AlpineParser(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.x_data: list[str] = []

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            for name, value in attrs:
                if name == "x-data" and value:
                    self.x_data.append(value)

    parser = AlpineParser()
    parser.feed(client.get("/products").text)

    product_attrs = [value for value in parser.x_data if "selectedHasArchived" in value]
    assert product_attrs, "ürün listesi x-data ifadesi HTML özniteliğinden taşmamalı"
    assert "tr[data-product-id='${id}']" in product_attrs[0]


def test_get_products_htmx_search_renders_partial_table(client: TestClient) -> None:
    response = client.get("/products?q=07325", headers={"HX-Request": "true"})
    assert response.status_code == 200
    assert "07325 A" in response.text
    # Should not include full html wrapper shell
    assert "<!doctype html>" not in response.text


def test_get_products_category_filter_renders_partial(client: TestClient) -> None:
    from bayios.adapters.db.models.products import ProductCategory

    uow = client.app.dependency_overrides[get_unit_of_work]()
    category = ProductCategory(id=uuid.uuid4(), name="Buzdolabı")
    uow.products.add_category(category)
    product = next(iter(uow.products.get_all()))
    product.category_id = category.id

    response = client.get(
        f"/products?category_id={category.id}", headers={"HX-Request": "true"}
    )
    assert response.status_code == 200
    assert "07325 A" in response.text
    assert "<!doctype html>" not in response.text


def test_get_product_detail(client: TestClient, fake_uow: FakeUnitOfWork) -> None:
    p = next(iter(fake_uow.products.get_all()))
    response = client.get(f"/products/{p.id}")
    assert response.status_code == 200
    assert p.name in response.text
    assert "Fiyat Geçmişi" in response.text
    assert "Stok Hareket Geçmişi" in response.text


def test_offer_product_modal_uses_full_shared_product_edit_form(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    offer_id = uuid.uuid4()
    modal = client.get(f"/products/{product.id}/offer-modal?offer_id={offer_id}")
    assert modal.status_code == 200
    assert product.name in modal.text
    for field in (
        "regular_price",
        "website_discounted_price",
        "cost_price",
        "physical_stock",
        "cash_floor_price",
        "card_floor_price",
        "category_id",
        "external_id",
    ):
        assert f'name="{field}"' in modal.text
    assert f'value="/offers/{offer_id}"' in modal.text
    assert f'href="/products/{product.id}" target="_blank"' in modal.text
    assert "Ürün Detayını Aç" in modal.text


def test_product_detail_shows_oliz_discount_amount(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    p = next(iter(fake_uow.products.get_all()))
    response = client.get(f"/products/{p.id}")

    assert "Oliz indirimi:" in response.text
    assert "4.000,00 TL" in response.text


def test_product_detail_hides_oliz_discount_without_oliz_price(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    p = next(iter(fake_uow.products.get_all()))
    p.website_discounted_price = None
    response = client.get(f"/products/{p.id}")

    assert "Oliz indirimi:" not in response.text



def test_product_detail_edit_form_has_every_field_and_no_separate_modals(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))

    html = client.get(f"/products/{product.id}").text

    for field_id in (
        "edit-product-name",
        "edit-product-external-id",
        "edit-product-category",
        "edit-product-regular",
        "edit-product-oliz",
        "edit-product-cost",
        "edit-dealer-cash",
        "edit-dealer-card",
        "edit-dealer-note",
        "edit-product-stock",
    ):
        assert f'id="{field_id}"' in html
    assert html.count(f'action="/products/{product.id}/edit"') == 1
    assert (
        f'name="expected_updated_at" value="{product.updated_at.isoformat()}"'
        in html
    )
    assert 'name="expected_dealer_pricing_updated_at" value="none"' in html
    assert "Fiyatları Güncelle" not in html
    assert "Stok Güncelle" not in html
    assert "showStockModal" not in html
    assert "showDealerModal" not in html
    assert f'action="/products/{product.id}/dealer-pricing"' not in html


def test_product_edit_saves_product_dealer_stock_and_scraper_id_together(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))

    response = client.post(
        f"/products/{product.id}/edit",
        data={
            "expected_updated_at": product.updated_at.isoformat(),
            "expected_dealer_pricing_updated_at": "none",
            "name": "07325 A Guncel",
            "regular_price": "40.000 TL",
            "website_discounted_price": "36.000 TL",
            "cost_price": "30.000 TL",
            "external_id": "7188220260",
            "cash_floor_price": "36.000",
            "card_floor_price": "36.500",
            "dealer_note": "Kasım bayi fiyatı",
            "physical_stock": "9",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert fake_uow.committed
    assert "Ürün bilgileri güncellendi." in client.get(
        response.headers["location"]
    ).text
    assert product.name == "07325 A Guncel"
    assert product.regular_price == Decimal(40000)
    assert product.website_discounted_price == Decimal(36000)
    assert product.cost_price == Decimal(30000)
    assert product.external_id == "7188220260"
    assert product.physical_stock == 9

    pricing = fake_uow.dealer_pricing.get(product.id)
    assert pricing is not None
    assert pricing.cash_floor_price == Decimal(36000)
    assert pricing.card_floor_price == Decimal(36500)
    assert pricing.note == "Kasım bayi fiyatı"
    assert len(fake_uow.dealer_pricing.pricing_history) == 1

    movements = fake_uow.products.get_stock_movements(product.id)
    assert len(movements) == 1
    assert movements[0].movement_type == "manual_adjustment"
    assert movements[0].quantity_delta == 4
    assert len(fake_uow.products.get_price_history(product.id)) == 3


def test_product_edit_with_unchanged_stock_writes_no_movement(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))

    response = client.post(
        f"/products/{product.id}/edit",
        data={
            "expected_updated_at": product.updated_at.isoformat(),
            "expected_dealer_pricing_updated_at": "none",
            "name": product.name,
            "regular_price": "38099",
            "website_discounted_price": "34099",
            "cost_price": "",
            "physical_stock": str(product.physical_stock),
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert fake_uow.committed
    assert fake_uow.products.get_stock_movements(product.id) == []
    assert fake_uow.products.get_price_history(product.id) == []
    assert fake_uow.dealer_pricing.get(product.id) is None


def test_product_edit_rejects_external_id_conflict_without_partial_writes(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    other = Product(
        id=uuid.uuid4(),
        name="Başka Ürün",
        name_normalized="başka ürün",
        regular_price=Decimal(100),
        physical_stock=1,
        external_id="SHARED-ID",
    )
    fake_uow.products.add(other)

    response = client.post(
        f"/products/{product.id}/edit",
        data={
            "expected_updated_at": product.updated_at.isoformat(),
            "expected_dealer_pricing_updated_at": "none",
            "name": "07325 A Guncel",
            "regular_price": "40.000 TL",
            "cost_price": "30.000 TL",
            "external_id": "SHARED-ID",
            "cash_floor_price": "36.000",
            "dealer_note": "Kasım bayi fiyatı",
            "physical_stock": "9",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    page = client.get(response.headers["location"])
    assert "İşlem yapılamadı:" in page.text
    assert "başka bir üründe kullanılıyor" in page.text

    assert product.name == "07325 A"
    assert product.regular_price == Decimal("38099.00")
    assert product.physical_stock == 5
    assert product.external_id is None
    assert fake_uow.products.get_stock_movements(product.id) == []
    assert fake_uow.products.get_price_history(product.id) == []
    assert fake_uow.dealer_pricing.get(product.id) is None


def test_stale_product_edit_is_rejected_without_writes(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    submitted_version = product.updated_at.isoformat()
    product.updated_at = datetime(2026, 12, 7, tzinfo=UTC)

    response = client.post(
        f"/products/{product.id}/edit",
        data={
            "expected_updated_at": submitted_version,
            "expected_dealer_pricing_updated_at": "none",
            "name": "Stale Ürün Düzenlemesi",
            "regular_price": "40000",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    page = client.get(response.headers["location"])
    assert "başka bir kullanıcı tarafından güncellendi" in page.text
    assert product.name == "07325 A"
    assert product.regular_price == Decimal("38099.00")
    assert fake_uow.products.get_price_history(product.id) == []
    assert not fake_uow.committed


def test_stale_dealer_pricing_edit_is_rejected_without_writes(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    pricing = DealerPricing(
        id=uuid.uuid4(),
        product_id=product.id,
        cash_floor_price=Decimal("36000.00"),
        card_floor_price=None,
        note=None,
        created_at=datetime(2026, 12, 7, tzinfo=UTC),
        updated_at=datetime(2026, 12, 7, tzinfo=UTC),
    )
    fake_uow.dealer_pricing.add(pricing)

    response = client.post(
        f"/products/{product.id}/edit",
        data={
            "expected_updated_at": product.updated_at.isoformat(),
            "expected_dealer_pricing_updated_at": "none",
            "name": product.name,
            "cash_floor_price": "40000",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    page = client.get(response.headers["location"])
    assert "başka bir kullanıcı tarafından güncellendi" in page.text
    assert pricing.cash_floor_price == Decimal("36000.00")
    assert fake_uow.dealer_pricing.pricing_history == []
    assert not fake_uow.committed


def test_get_imports_upload_page(client: TestClient) -> None:
    response = client.get("/imports/products")
    assert response.status_code == 200
    assert "Ürün Kataloğu İçe Aktar" in response.text
    assert "Dosya Seçin" in response.text


def test_post_imports_preview_and_commit(client: TestClient, fake_uow: FakeUnitOfWork) -> None:
    csv_content = (
        b"product_name,regular_price,website_discounted_price,quantity\n"
        b"09325 A,42.199 TL,38.199 TL,3\n"
    )
    # 1. Preview
    preview_res = client.post(
        "/imports/products/preview",
        files={"file": ("test.csv", csv_content, "text/csv")},
    )
    assert preview_res.status_code == 200
    assert "İçe Aktarma Önizlemesi" in preview_res.text
    assert "09325 A" in preview_res.text
    assert "42.199,00 TL" in preview_res.text

    # 2. Commit
    source_b64 = base64.b64encode(csv_content).decode("ascii")
    commit_res = client.post(
        "/imports/products/commit",
        data={
            "file_name": "test.csv",
            "file_type": "csv",
            "source_b64": source_b64,
            "decisions_json": '{"2": "create"}',
        },
        follow_redirects=True,
    )
    assert commit_res.status_code == 200
    assert "09325 A" in commit_res.text

    # Verify in repo
    imported = fake_uow.products.get_by_normalized_name("09325 a")
    assert imported is not None
    assert imported.regular_price == Decimal(42199)
    assert imported.physical_stock == 3


def test_commit_rejects_when_product_changed_after_preview(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = Product(
        id=uuid.uuid4(),
        name="STALE TEST",
        name_normalized="stale test",
        regular_price=Decimal("1000.00"),
        physical_stock=5,
        updated_at=datetime(2026, 11, 1, tzinfo=UTC),
    )
    fake_uow.products.add(product)

    csv_content = (
        b"product_name,regular_price,quantity\n"
        b"STALE TEST,2000.00,8\n"
    )
    preview_res = client.post(
        "/imports/products/preview",
        files={"file": ("test.csv", csv_content, "text/csv")},
    )
    assert preview_res.status_code == 200
    match = re.search(r'name="import_token" value="([0-9a-f]+)"', preview_res.text)
    assert match is not None
    import_token = match.group(1)

    # Simulate a concurrent edit after the operator approved the preview.
    product.updated_at = datetime(2026, 11, 2, tzinfo=UTC)
    product.physical_stock = 99

    source_b64 = base64.b64encode(csv_content).decode("ascii")
    commit_res = client.post(
        "/imports/products/commit",
        data={
            "file_name": "test.csv",
            "file_type": "csv",
            "source_b64": source_b64,
            "decisions_json": '{"2": "update"}',
            "import_token": import_token,
        },
    )
    assert commit_res.status_code == 200
    assert "önizlemeden sonra değişti" in commit_res.text

    # The uploaded values must NOT have overwritten the edited product.
    assert product.regular_price == Decimal("1000.00")
    assert product.physical_stock == 99


def test_preview_real_arcelik_csv_page(client: TestClient) -> None:
    from pathlib import Path

    csv_path = Path("arcelik-06-09-2026.csv")
    if not csv_path.exists():
        return
    content = csv_path.read_bytes()
    preview_res = client.post(
        "/imports/products/preview",
        files={"file": ("arcelik-06-09-2026.csv", content, "text/csv")},
    )
    assert preview_res.status_code == 200
    assert "İçe Aktarma Önizlemesi" in preview_res.text
    # Ensure there is no broken Alpine x-data syntax
    assert 'x-data="decisionForm(' not in preview_res.text
    assert 'decisionsJsonInput' in preview_res.text
    assert 'decision-select' in preview_res.text
    assert 'Toplu Karar:' in preview_res.text


def test_export_endpoints(client: TestClient) -> None:
    csv_res = client.get("/products/export/csv")
    assert csv_res.status_code == 200
    assert csv_res.headers["content-type"].startswith("text/csv")
    assert "07325 A" in csv_res.text
    assert "Kategori" in csv_res.text

    xlsx_res = client.get("/products/export/xlsx")
    assert xlsx_res.status_code == 200
    assert xlsx_res.content.startswith(b"PK")


def test_new_product_modal_contains_all_edit_product_fields(
    client: TestClient,
) -> None:
    page = client.get("/products")

    assert 'id="new-product-external-id"' in page.text
    assert 'name="external_id"' in page.text
    assert (
        "Boş bırakılabilir. Girilirse aynı ID ile ikinci ürün eklenemez."
        in page.text
    )
    for field in (
        "name",
        "category_id",
        "regular_price",
        "website_discounted_price",
        "cost_price",
        "cash_floor_price",
        "card_floor_price",
        "dealer_note",
        "physical_stock",
    ):
        assert f'name="{field}"' in page.text
    assert "Nakit Taban (TL)" in page.text
    assert "Kart Taban (TL)" in page.text
    assert "Bayi Notu" in page.text
    assert 'x-ref="newProductReturnTo"' in page.text
    assert "window.location.pathname + window.location.search" in page.text


def test_post_create_manual_product_route(client: TestClient, fake_uow: FakeUnitOfWork) -> None:
    res = client.post(
        "/products",
        data={
            "name": "Yeni Manuel Ürün",
            "external_id": "7188220260",
            "regular_price": "25.000 TL",
            "website_discounted_price": "22.500 TL",
            "cost_price": "18.000 TL",
            "cash_floor_price": "20.000 TL",
            "card_floor_price": "21.000 TL",
            "dealer_note": "Test bayi notu",
            "physical_stock": "4",
        },
        follow_redirects=False,
    )
    assert res.status_code == 303
    assert fake_uow.committed
    assert "Yeni ürün kataloğa eklendi." in client.get(res.headers["location"]).text
    prod = fake_uow.products.get_by_normalized_name("yeni manuel ürün")
    assert prod is not None
    assert prod.external_id == "7188220260"
    assert prod.regular_price == Decimal(25000)
    assert prod.physical_stock == 4
    pricing = fake_uow.dealer_pricing.get(prod.id)
    assert pricing is not None
    assert pricing.cash_floor_price == Decimal(20000)
    assert pricing.card_floor_price == Decimal(21000)
    assert pricing.note == "Test bayi notu"


def test_new_product_form_renders_current_list_url(
    client: TestClient,
) -> None:
    page = client.get("/products?q=07325&status=all&limit=100")

    assert (
        'value="/products?q=07325&amp;status=all&amp;limit=100"'
        in page.text
    )


def test_create_product_redirect_keeps_list_context(
    client: TestClient,
) -> None:
    return_to = (
        "/products?q=07325&status=all"
        "&category_id=00000000-0000-0000-0000-000000000001"
        "&price_changed=7d&stock_status=in_stock"
        "&sort=price_changed_asc&page=2&limit=50"
    )

    response = client.post(
        "/products",
        data={"name": "Bağlam Ürünü", "return_to": return_to},
        follow_redirects=False,
    )

    assert response.status_code == 303
    location = unescape(response.headers["location"])
    parsed = urlsplit(location)
    params = parse_qs(parsed.query)
    assert parsed.path == "/products"
    assert params["q"] == ["07325"]
    assert params["status"] == ["all"]
    assert params["category_id"] == ["00000000-0000-0000-0000-000000000001"]
    assert params["price_changed"] == ["7d"]
    assert params["stock_status"] == ["in_stock"]
    assert params["sort"] == ["price_changed_asc"]
    assert params["page"] == ["2"]
    assert params["limit"] == ["50"]
    assert params["msg"] == ["product_created"]


def test_create_product_error_redirect_keeps_list_context(
    client: TestClient,
) -> None:
    response = client.post(
        "/products",
        data={
            "name": "07325 a",
            "return_to": "/products?q=stok&status=archived&page=3&limit=100",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    location = unescape(response.headers["location"])
    params = parse_qs(urlsplit(location).query)
    assert params["q"] == ["stok"]
    assert params["status"] == ["archived"]
    assert params["page"] == ["3"]
    assert params["limit"] == ["100"]
    assert "adında bir ürün zaten mevcut." in params["msg"][0]


def test_create_product_rejects_external_return_to(
    client: TestClient,
) -> None:
    response = client.post(
        "/products",
        data={
            "name": "Güvenli Ürün",
            "return_to": "https://evil.example/steal?q=secret",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert unescape(response.headers["location"]) == (
        "/products?msg=product_created"
    )


def test_post_create_duplicate_external_id_shows_turkish_error(
    client: TestClient,
) -> None:
    client.post(
        "/products",
        data={"name": "İlk Ürün", "external_id": "7188220260"},
        follow_redirects=False,
    )

    response = client.post(
        "/products",
        data={"name": "İkinci Ürün", "external_id": "7188220260"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert "application/json" not in response.headers.get("content-type", "")
    page = client.get(response.headers["location"])
    assert page.status_code == 200
    assert "İşlem yapılamadı:" in page.text
    assert "Ürün ID başka bir üründe kullanılıyor: 7188220260" in page.text


def test_post_create_duplicate_product_shows_turkish_error_not_json(
    client: TestClient,
) -> None:
    response = client.post(
        "/products", data={"name": "07325 a"}, follow_redirects=False
    )

    assert response.status_code == 303
    assert "application/json" not in response.headers.get("content-type", "")

    page = client.get(response.headers["location"])
    assert page.status_code == 200
    assert "İşlem yapılamadı:" in page.text
    assert "adında bir ürün zaten mevcut." in page.text


def test_update_product_duplicate_name_shows_error_on_detail(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    fake_uow.products.add(
        Product(
            id=uuid.uuid4(),
            name="Başka Ürün",
            name_normalized="başka ürün",
            regular_price=Decimal("100.00"),
            physical_stock=1,
        )
    )

    response = client.post(
        f"/products/{product.id}/edit",
        data={
            "expected_updated_at": product.updated_at.isoformat(),
            "expected_dealer_pricing_updated_at": "none",
            "name": "Başka Ürün",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    page = client.get(response.headers["location"])
    assert page.status_code == 200
    assert "İşlem yapılamadı:" in page.text
    assert "adında bir ürün zaten mevcut." in page.text


def test_bulk_archive_and_unarchive_route(client: TestClient, fake_uow: FakeUnitOfWork) -> None:
    prod = next(iter(fake_uow.products.get_all()))
    res = client.post(
        "/products/bulk-archive",
        data={"product_ids": [str(prod.id)], "action": "archive"},
        follow_redirects=False,
    )
    assert res.status_code == 303
    assert fake_uow.committed
    assert "Seçilen ürün(ler) arşivlendi." in client.get(res.headers["location"]).text
    assert prod.is_archived is True

    # Unarchive
    res2 = client.post(
        "/products/bulk-archive",
        data={"product_ids": [str(prod.id)], "action": "unarchive"},
        follow_redirects=False,
    )
    assert res2.status_code == 303
    assert fake_uow.committed
    assert "Seçilen ürün(ler) arşivden çıkarıldı." in client.get(res2.headers["location"]).text
    assert prod.is_archived is False


def test_bulk_category_assigns_multiple_products(client: TestClient, fake_uow: FakeUnitOfWork) -> None:
    from bayios.adapters.db.models.products import ProductCategory

    category = ProductCategory(id=uuid.uuid4(), name="Buzdolabı")
    fake_uow.products.add_category(category)

    p1 = Product(
        id=uuid.uuid4(),
        name="07325 A",
        name_normalized="07325 a",
        regular_price=Decimal("38099.00"),
        physical_stock=5,
    )
    p2 = Product(
        id=uuid.uuid4(),
        name="09325 A",
        name_normalized="09325 a",
        regular_price=Decimal("42199.00"),
        physical_stock=3,
    )
    fake_uow.products.add(p1)
    fake_uow.products.add(p2)

    res = client.post(
        "/products/bulk-category",
        data={"product_ids": [str(p1.id), str(p2.id)], "category_id": str(category.id)},
        follow_redirects=False,
    )
    assert res.status_code == 303
    assert fake_uow.committed
    assert "2 ürünün kategorisi güncellendi." in client.get(res.headers["location"]).text
    assert p1.category_id == category.id
    assert p2.category_id == category.id



def _return_to_inputs(html: str) -> list[str]:
    return [
        unescape(value)
        for value in re.findall(r'name="return_to" value="([^"]*)"', html)
    ]


def _breadcrumb_href(html: str) -> str:
    match = re.search(r'<a class="breadcrumb" href="([^"]*)"', html)
    assert match is not None
    return unescape(match.group(1))


def _query_of(location: str) -> dict[str, list[str]]:
    return parse_qs(urlsplit(unescape(location)).query)




def test_product_list_header_count_and_clear_link_track_htmx_filters(
    client: TestClient,
) -> None:
    page = client.get("/products")
    assert 'id="products-total-count"' in page.text
    clear = re.search(r'<a id="products-clear-filters"[^>]*>', page.text)
    assert clear is not None
    assert "hidden" in clear.group(0)

    filtered = client.get("/products?q=07325")
    clear = re.search(r'<a id="products-clear-filters"[^>]*>', filtered.text)
    assert clear is not None
    assert "hidden" not in clear.group(0)

    partial = client.get("/products?q=07325", headers={"HX-Request": "true"})
    assert (
        '<span id="products-total-count" hx-swap-oob="true">1 ürün</span>'
        in partial.text
    )
    clear = re.search(r'<a id="products-clear-filters"[^>]*>', partial.text)
    assert clear is not None
    assert "hx-swap-oob=\"true\"" in clear.group(0)
    assert "hidden" not in clear.group(0)

    empty_partial = client.get("/products", headers={"HX-Request": "true"})
    clear = re.search(r'<a id="products-clear-filters"[^>]*>', empty_partial.text)
    assert clear is not None
    assert "hidden" in clear.group(0)

def test_htmx_results_refresh_bulk_bar_with_current_filters(client: TestClient) -> None:
    full_page = client.get("/products?q=07325&limit=50")
    assert full_page.status_code == 200
    assert full_page.text.count("bulk-bar bulk-bar-sticky") == 1

    response = client.get(
        "/products?q=07325&status=all&limit=50",
        headers={"HX-Request": "true"},
    )

    assert response.status_code == 200
    assert "<!doctype html>" not in response.text
    # Toplu işlem çubuğu HTMX sonucuyla birlikte yeniden çizilmezse eski
    # listeye döner; bu yüzden güncel filtreleri taşımalı.
    assert response.text.count("bulk-bar bulk-bar-sticky") == 1
    assert response.text.count("product-checkbox-all") == 2
    assert _return_to_inputs(response.text)
    assert all(
        value == "/products?q=07325&status=all&limit=50"
        for value in _return_to_inputs(response.text)
    )


def test_product_list_has_mobile_filter_menu_and_compact_card_badges(
    client: TestClient,
) -> None:
    html = client.get("/products?stock_status=in_stock").text

    # Telefonda filtreler üç noktalı menüdeki "Filtreler" ile açılır;
    # masaüstünde filtre satırı aynı sayfada açık kalır.
    assert "mobile-filter-toggle" in html
    assert "Filtreler" in html
    assert "data-list-filter-dot" in html
    assert "products-toolbar" in html
    assert ":class=\"{ 'filters-open': filtersOpen }\"" in html
    assert 'id="status-filter"' in html
    assert 'id="price-filter"' in html
    assert 'id="stock-filter"' in html

    # Mobil kartta stok rozeti kategori rozetinin yanında; ayrı stok hücresi
    # masaüstü tablosu için korunur.
    assert 'class="mobile-stock-badge"' in html
    assert 'class="col-stock" data-label="Fiziksel Stok"' in html
    assert 'class="muted category-empty"' in html

def test_product_list_out_of_range_page_redirects_to_last_page(
    client: TestClient,
) -> None:
    response = client.get(
        "/products?page=99&limit=25", follow_redirects=False
    )

    assert response.status_code == 303
    assert "page=1" in response.headers["location"]


def test_product_list_links_carry_filtered_return_to(client: TestClient) -> None:
    response = client.get("/products?q=07325&status=all&limit=50")
    assert response.status_code == 200
    expected = "/products?q=07325&status=all&limit=50"

    detail_links = re.findall(r'href="([^"]*return_to=[^"]*)"', response.text)
    assert detail_links
    for href in detail_links:
        values = parse_qs(urlsplit(unescape(href)).query)["return_to"]
        assert values == [expected]

    hidden = _return_to_inputs(response.text)
    # Toplu kategori, iki arşiv formu, iki onaylı silme ve hızlı stok formu
    assert len(hidden) >= 4
    assert all(value == expected for value in hidden)


def test_product_detail_breadcrumb_and_forms_keep_return_to(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    expected = "/products?q=07325&status=all&limit=50"

    response = client.get(f"/products/{product.id}", params={"return_to": expected})

    assert response.status_code == 200
    assert _breadcrumb_href(response.text) == expected
    # Düzenleme, arşiv ve iki onaylı silme formları aynı listeye döner.
    assert _return_to_inputs(response.text) == [expected, expected, expected]


@pytest.mark.parametrize(
    ("return_to", "expected"),
    [
        ("https://evil.example/products", "/products"),
        ("//evil.example/products", "/products"),
        ("/admin", "/products"),
        ("/products/abc", "/products"),
        ("/products?q=x&msg=deleted&foo=1", "/products?q=x"),
        ("/products/?q=x", "/products?q=x"),
        ("/products?page=abc", "/products"),
        ("/products?page=0", "/products"),
        ("/products?category_id=nope", "/products"),
        ("/products?status=bogus", "/products"),
        ("/products?limit=abc", "/products"),
        ("/products?limit=1000", "/products?limit=350"),
        ("", "/products"),
    ],
)
def test_product_detail_ignores_invalid_return_to(
    client: TestClient,
    fake_uow: FakeUnitOfWork,
    return_to: str,
    expected: str,
) -> None:
    product = next(iter(fake_uow.products.get_all()))

    response = client.get(f"/products/{product.id}", params={"return_to": return_to})

    assert response.status_code == 200
    assert _breadcrumb_href(response.text) == expected


def test_bulk_category_preserves_search_and_page_context(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    from bayios.adapters.db.models.products import ProductCategory

    category = ProductCategory(id=uuid.uuid4(), name="Buzdolabı")
    fake_uow.products.add_category(category)
    product = next(iter(fake_uow.products.get_all()))
    product.category_id = category.id

    response = client.post(
        "/products/bulk-category",
        data={
            "product_ids": [str(product.id)],
            "category_id": str(category.id),
            "return_to": "/products?q=07325&status=active&limit=50&page=2",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    query = _query_of(response.headers["location"])
    assert query["msg"] == ["category_assigned"]
    assert query["count"] == ["1"]
    assert query["q"] == ["07325"]
    assert query["status"] == ["active"]
    assert query["limit"] == ["50"]
    assert query["page"] == ["2"]


def test_bulk_archive_and_delete_preserve_list_context(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))

    archive = client.post(
        "/products/bulk-archive",
        data={
            "product_ids": [str(product.id)],
            "action": "archive",
            "return_to": "/products?status=archived&limit=50",
        },
        follow_redirects=False,
    )
    assert archive.status_code == 303
    query = _query_of(archive.headers["location"])
    assert query["msg"] == ["archived"]
    assert query["count"] == ["1"]
    assert query["status"] == ["archived"]
    assert query["limit"] == ["50"]

    delete = client.post(
        "/products/bulk-delete",
        data={
            "product_ids": [str(product.id)],
            "confirmed": "yes_delete_permanently",
            "return_to": "/products?q=07325&limit=50",
        },
        follow_redirects=False,
    )
    assert delete.status_code == 303
    query = _query_of(delete.headers["location"])
    assert query["msg"] == ["deleted"]
    assert query["q"] == ["07325"]
    assert query["limit"] == ["50"]
    assert fake_uow.products.get_by_id(product.id) is None


@pytest.mark.parametrize(
    "return_to",
    [
        "https://evil.example/x",
        "//evil.example/x",
        "/admin",
        "/products/abc",
        "javascript:alert(1)",
    ],
)
def test_bulk_action_ignores_invalid_return_to(
    client: TestClient, fake_uow: FakeUnitOfWork, return_to: str
) -> None:
    product = next(iter(fake_uow.products.get_all()))

    response = client.post(
        "/products/bulk-archive",
        data={
            "product_ids": [str(product.id)],
            "action": "archive",
            "return_to": return_to,
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert unescape(response.headers["location"]) == "/products?msg=archived&count=1"


def test_product_edit_and_archive_redirects_keep_return_to(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    expected = "/products?q=07325&limit=50"

    edit = client.post(
        f"/products/{product.id}/edit",
        data={
            "expected_updated_at": product.updated_at.isoformat(),
            "expected_dealer_pricing_updated_at": "none",
            "name": product.name,
            "return_to": expected,
        },
        follow_redirects=False,
    )
    assert edit.status_code == 303
    query = _query_of(edit.headers["location"])
    assert query["msg"] == ["product_updated"]
    assert query["return_to"] == [expected]

    archive = client.post(
        f"/products/{product.id}/archive",
        data={"action": "archive", "return_to": expected},
        follow_redirects=False,
    )
    assert archive.status_code == 303
    query = _query_of(archive.headers["location"])
    assert query["msg"] == ["archived"]
    assert query["return_to"] == [expected]


def test_product_edit_error_keeps_return_to(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    fake_uow.products.add(
        Product(
            id=uuid.uuid4(),
            name="Başka Ürün",
            name_normalized="başka ürün",
            regular_price=Decimal(100),
            physical_stock=1,
        )
    )
    expected = "/products?q=07325&limit=50"

    response = client.post(
        f"/products/{product.id}/edit",
        data={
            "expected_updated_at": product.updated_at.isoformat(),
            "expected_dealer_pricing_updated_at": "none",
            "name": "Başka Ürün",
            "return_to": expected,
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    query = _query_of(response.headers["location"])
    assert query["msg"][0].startswith("error:")
    assert query["return_to"] == [expected]


def test_single_delete_returns_to_filtered_list(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))

    response = client.post(
        f"/products/{product.id}/delete",
        data={
            "confirmed": "yes_delete_permanently",
            "return_to": "/products?q=07325&status=all&limit=50",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    query = _query_of(response.headers["location"])
    assert query["msg"] == ["deleted"]
    assert query["count"] == ["1"]
    assert query["q"] == ["07325"]
    assert query["status"] == ["all"]
    assert query["limit"] == ["50"]
    assert not response.headers["location"].startswith(f"/products/{product.id}")


def test_stock_quick_update_returns_to_filtered_list(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))

    response = client.post(
        f"/products/{product.id}/stock",
        data={
            "physical_stock": "8",
            "return_to": "/products?q=07325&status=all&limit=50",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    query = _query_of(response.headers["location"])
    assert query["msg"] == ["stock_updated"]
    assert query["q"] == ["07325"]
    assert query["limit"] == ["50"]
    assert product.physical_stock == 8

def test_bulk_delete_requires_confirmation_route(client: TestClient, fake_uow: FakeUnitOfWork) -> None:
    prod = next(iter(fake_uow.products.get_all()))

    # Without confirmation fails
    fail_res = client.post(
        "/products/bulk-delete",
        data={"product_ids": [str(prod.id)]},
    )
    assert fail_res.status_code == 400
    assert "Silme işlemi iki aşamalı doğrulama gerektirir" in fail_res.text

    # With confirmation succeeds
    ok_res = client.post(
        "/products/bulk-delete",
        data={"product_ids": [str(prod.id)], "confirmed": "yes_delete_permanently"},
        follow_redirects=False,
    )
    assert ok_res.status_code == 303
    assert fake_uow.committed
    assert "Seçilen ürün(ler) veritabanından kalıcı olarak silindi." in client.get(
        ok_res.headers["location"]
    ).text
    assert fake_uow.products.get_by_id(prod.id) is None


def test_update_product_stock_route(client: TestClient, fake_uow: FakeUnitOfWork) -> None:
    prod = next(iter(fake_uow.products.get_all()))
    res = client.post(
        f"/products/{prod.id}/stock",
        data={"physical_stock": "12", "note": "Sayım fazlası bulundu"},
        follow_redirects=False,
    )
    assert res.status_code == 303
    assert fake_uow.committed
    assert "Ürün stoku başarıyla güncellendi." in client.get(res.headers["location"]).text
    assert prod.physical_stock == 12


def test_update_product_stock_route_can_redirect_back_to_list(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    prod = next(iter(fake_uow.products.get_all()))
    res = client.post(
        f"/products/{prod.id}/stock",
        data={
            "physical_stock": "7",
            "note": "Liste hızlı güncelleme",
            "redirect_to": "/products?q=07325&status=active",
        },
        follow_redirects=False,
    )
    assert res.status_code == 303
    assert res.headers["location"].startswith("/products?")
    assert "msg=stock_updated" in res.headers["location"]
    assert fake_uow.committed
    assert prod.physical_stock == 7


def test_update_product_route_records_history(client: TestClient, fake_uow: FakeUnitOfWork) -> None:
    prod = next(iter(fake_uow.products.get_all()))
    res = client.post(
        f"/products/{prod.id}/edit",
        data={
            "expected_updated_at": prod.updated_at.isoformat(),
            "expected_dealer_pricing_updated_at": "none",
            "name": "07325 A Guncel",
            "regular_price": "40.000 TL",
            "website_discounted_price": "",
            "cost_price": "30.000 TL",
        },
        follow_redirects=False,
    )
    assert res.status_code == 303
    assert fake_uow.committed
    assert "Ürün bilgileri güncellendi." in client.get(res.headers["location"]).text
    assert prod.name == "07325 A Guncel"
    assert prod.regular_price == Decimal(40000)
    assert prod.website_discounted_price is None
    assert prod.cost_price == Decimal(30000)
    assert len(fake_uow.products.get_price_history(prod.id)) == 3


def test_shared_product_edit_form_returns_to_offer_context(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    offer_id = uuid.uuid4()
    response = client.post(
        f"/products/{product.id}/edit",
        data={
            "return_to": f"/offers/{offer_id}",
            "expected_updated_at": product.updated_at.isoformat(),
            "expected_dealer_pricing_updated_at": "none",
            "name": product.name,
            "regular_price": str(product.regular_price or ""),
            "website_discounted_price": str(product.website_discounted_price or ""),
            "cost_price": str(product.cost_price or ""),
            "physical_stock": str(product.physical_stock),
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == f"/offers/{offer_id}?msg=product_updated"


def test_commit_with_all_skipped_shows_accurate_message(client: TestClient) -> None:
    csv_content = (
        b"product_name,regular_price,quantity\n"
        b"Deneme Urun,1000,1\n"
    )
    source_b64 = base64.b64encode(csv_content).decode("ascii")
    # All rows skipped
    res = client.post(
        "/imports/products/commit",
        data={
            "file_name": "deneme.csv",
            "file_type": "csv",
            "source_b64": source_b64,
            "decisions_json": '{"2": "skip"}',
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    # Shows 0 new, 0 updated, 1 skipped!
    assert "0 yeni ürün eklendi, 0 ürün güncellendi, 1 satır atlandı" in res.text


def test_product_edit_creates_category_with_commission_group(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))

    response = client.post(
        f"/products/{product.id}/edit",
        data={
            "expected_updated_at": product.updated_at.isoformat(),
            "expected_dealer_pricing_updated_at": "none",
            "name": product.name,
            "regular_price": "38099",
            "website_discounted_price": "34099",
            "cost_price": "",
            "category_id": "",
            "new_category_name": "Klima",
            "new_category_group": "klima",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    category = fake_uow.products.get_category_by_name("Klima")
    assert category is not None
    assert category.commission_group == "klima"
    assert product.category_id == category.id

    page = client.get(f"/products/{product.id}")
    assert page.status_code == 200
    assert "Klima" in page.text


def test_post_imports_preview_accepts_catalog_json(
    client: TestClient,
) -> None:
    catalog = {
        "schema_version": "1.0",
        "scraped_at": "2026-11-22T11:53:05Z",
        "products": [
            {
                "id": "457100070000",
                "product_name": "10122 SuperWash",
                "category": "Çamaşır Makinesi",
                "price": 42999.0,
                "discounted_price": None,
                "currency": "TRY",
                "source_url": "https://example.test/10122",
                "features": [
                    {"title": "SuperWash", "text": "Aciklama", "note": ""}
                ],
                "specifications": [
                    {"group": "Genel", "name": "Kapasite", "value": "10 kg"}
                ],
                "kind": "explicit",
                "scraped_at": "2026-11-22T11:53:05Z",
            }
        ],
    }
    content = json.dumps(catalog, ensure_ascii=False).encode("utf-8")
    response = client.post(
        "/imports/products/preview",
        files={"file": ("catalog.json", content, "application/json")},
    )

    assert response.status_code == 200
    assert "catalog.json" in response.text
    assert "schema 1.0" in response.text
    # The catalog scrape time is shown in Europe/Istanbul, not as raw ISO.
    assert "22.11.2026 14:53" in response.text
    assert "Scraper zamanı" in response.text
    assert "457100070000" in response.text
    assert "1 özellik / 1 teknik" in response.text
    assert "Madde kodu" in response.text
    assert "product-preview-table" in response.text
    assert "mobile-cards" in response.text
    assert "data-table-scroll" not in response.text

def test_import_preview_shows_existing_prices_when_catalog_clears_oliz(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    catalog = {
        "schema_version": "1.0",
        "scraped_at": "2026-11-22T11:53:05Z",
        "products": [
            {
                "id": "",
                "product_name": product.name,
                "category": "",
                "price": None,
                "discounted_price": None,
                "currency": "TRY",
                "source_url": "https://example.test/current",
                "features": [],
                "specifications": [],
                "kind": "product",
                "scraped_at": "2026-11-22T11:53:05Z",
            }
        ],
    }
    content = json.dumps(catalog, ensure_ascii=False).encode("utf-8")
    source_b64 = base64.b64encode(content).decode("ascii")

    preview = client.post(
        "/imports/products/preview",
        files={"file": ("catalog.json", content, "application/json")},
    )

    assert preview.status_code == 200
    # The operator can see what is stored now; "Değişmez" is not ambiguous.
    assert "Değişmez · mevcut 38.099,00 TL" in preview.text
    assert "Temizlenecek · mevcut 34.099,00 TL" in preview.text
    match = re.search(r'name="import_token" value="([0-9a-f]+)"', preview.text)
    assert match is not None
    import_token = match.group(1)

    commit = client.post(
        "/imports/products/commit",
        data={
            "file_name": "catalog.json",
            "file_type": "json",
            "source_b64": source_b64,
            "decisions_json": "{}",
            "import_token": import_token,
        },
        follow_redirects=True,
    )

    assert commit.status_code == 200
    assert "1 Oliz fiyatı temizlendi" in commit.text
    assert product.regular_price == Decimal("38099.00")
    assert product.website_discounted_price is None


def test_import_preview_compares_incoming_and_existing_prices(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    catalog = {
        "schema_version": "1.0",
        "products": [
            {
                "id": "",
                "product_name": product.name,
                "category": "",
                "price": 40000,
                "discounted_price": 35000,
                "currency": "TRY",
                "source_url": "https://example.test/current",
                "features": [],
                "specifications": [],
                "kind": "product",
            }
        ],
    }
    content = json.dumps(catalog, ensure_ascii=False).encode("utf-8")

    preview = client.post(
        "/imports/products/preview",
        files={"file": ("catalog.json", content, "application/json")},
    )

    assert preview.status_code == 200
    assert "40.000,00 TL" in preview.text
    assert "Mevcut 38.099,00 TL" in preview.text
    assert "35.000,00 TL" in preview.text
    assert "Mevcut 34.099,00 TL" in preview.text



def test_product_detail_shows_scraper_id_kind_and_details(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    product.external_id = "457100070000"
    product.kind = "explicit"
    product.source_url = "https://example.test/10122"
    product.details = {
        "features": [
            {"title": "SuperWash", "text": "Aciklama", "note": "Not"}
        ],
        "specifications": [
            {"group": "Genel", "name": "Kapasite", "value": "10 kg"}
        ],
    }

    response = client.get(f"/products/{product.id}")

    assert response.status_code == 200
    assert "457100070000" in response.text
    assert "SuperWash" in response.text
    assert "Kapasite" in response.text
    assert "10 kg" in response.text
    assert "https://example.test/10122" in response.text
    assert "<details" in response.text
    assert "Ürün Özellikleri (1)" in response.text
    assert "Teknik Özellikler (1)" in response.text
    assert f"/offers/new?product_id={product.id}" in response.text


def test_post_imports_commit_accepts_large_catalog_field(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    large_text = "A" * (1_100_000)  # source_b64 alone is > 1 MB
    catalog = {
        "schema_version": "1.0",
        "scraped_at": "2026-11-22T11:53:05Z",
        "products": [
            {
                "id": "LARGE-1",
                "product_name": "Büyük Katalog Ürünü",
                "category": "Çamaşır Makinesi",
                "price": 1000.0,
                "discounted_price": None,
                "currency": "TRY",
                "source_url": "https://example.test/large",
                "features": [{"title": "Uzun", "text": large_text, "note": ""}],
                "specifications": [],
                "kind": "explicit",
                "scraped_at": "2026-11-22T11:53:05Z",
            }
        ],
    }
    content = json.dumps(catalog, ensure_ascii=False).encode("utf-8")
    source_b64 = base64.b64encode(content).decode("ascii")
    assert len(source_b64) > 1024 * 1024

    response = client.post(
        "/imports/products/commit",
        data={
            "file_name": "catalog.json",
            "file_type": "json",
            "source_b64": source_b64,
            "decisions_json": "{}",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    product = fake_uow.products.get_by_external_id("LARGE-1")
    assert product is not None
    assert product.details["features"][0]["text"] == large_text


def test_import_changes_endpoints(client: TestClient, fake_uow: FakeUnitOfWork) -> None:
    from bayios.adapters.db.models.products import (
        ProductImportBatch,
        ProductPriceHistory,
    )

    batch_id = uuid.uuid4()
    now = datetime(2026, 11, 24, 10, 0, tzinfo=UTC)
    product = fake_uow.products.get_by_normalized_name("07325 a")
    assert product is not None
    fake_uow.products.create_import_batch(
        ProductImportBatch(
            id=batch_id,
            file_name="fiyatlar.csv",
            file_type="csv",
            source_checksum="abc123",
            status="committed",
            row_count=1,
            created_count=0,
            updated_count=1,
            error_count=0,
            started_at=now,
            completed_at=now,
        )
    )
    fake_uow.products.add_price_history(
        ProductPriceHistory(
            id=uuid.uuid4(),
            product_id=product.id,
            field_name="regular_price",
            old_value=Decimal("38099.00"),
            new_value=Decimal("40000.00"),
            source="scraper_import",
            changed_at=now,
            import_batch_id=batch_id,
        )
    )

    response = client.get(f"/imports/products/{batch_id}/changes.xlsx")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert response.content.startswith(b"PK")

    csv_response = client.get(f"/imports/products/{batch_id}/changes.csv")
    assert csv_response.status_code == 200
    assert csv_response.headers["content-type"].startswith("text/csv")

    missing = client.get(f"/imports/products/{uuid.uuid4()}/changes.xlsx")
    assert missing.status_code == 404
