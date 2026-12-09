from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from bayios.adapters.db.models.products import Product
from bayios.application.reservations import NewReservationItem, create_reservation
from bayios.application.reservations.json_io import export_reservations_json
from bayios.bootstrap import ApplicationSettings
from bayios.main import create_app
from bayios.web.deps import get_unit_of_work
from tests.fakes import FakeUnitOfWork

TODAY = datetime.now(UTC).date().isoformat()


@pytest.fixture
def fake_uow() -> FakeUnitOfWork:
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="07325 A",
        name_normalized="07325 a",
        regular_price=Decimal("38099.00"),
        physical_stock=5,
        updated_at=datetime(2026, 12, 6, tzinfo=UTC),
    )
    uow.products.add(product)
    return uow


@pytest.fixture
def client(fake_uow: FakeUnitOfWork) -> TestClient:
    settings = ApplicationSettings(
        database_url="postgresql+psycopg://user:pass@localhost:5432/bayios"
    )
    app = create_app(settings)
    app.dependency_overrides[get_unit_of_work] = lambda: fake_uow
    return TestClient(app)


def _product(fake_uow: FakeUnitOfWork) -> Product:
    return next(iter(fake_uow.products.get_all()))


def _create_via_ui(client: TestClient, fake_uow: FakeUnitOfWork, quantity: int = 2) -> str:
    product = _product(fake_uow)
    response = client.post(
        "/reservations",
        data={
            "customer_name": "Ayşe Yılmaz",
            "reservation_date": TODAY,
            "note": "Kapıda teslim",
            "product_id": str(product.id),
            "quantity": str(quantity),
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    return response.headers["location"].split("?")[0]


def _item_id(fake_uow: FakeUnitOfWork) -> uuid.UUID:
    bucket = next(iter(fake_uow.reservations.items.values()))
    return bucket[0].id


def test_reservation_list_page_renders_and_nav_is_enabled(
    client: TestClient,
) -> None:
    response = client.get("/reservations")

    assert response.status_code == 200
    assert "Rezervasyonlar" in response.text
    assert 'href="/reservations/new"' in response.text
    assert "Bu filtreye uyan rezervasyon bulunmuyor." in response.text
    assert "Rezervasyonlar (yakında)" not in response.text
    assert 'href="/reservations"' in response.text


def test_reservation_delete_keeps_page_and_falls_back_when_empty(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    first = _create_via_ui(client, fake_uow, quantity=1)
    _create_via_ui(client, fake_uow, quantity=1)
    reservation_id = first.rstrip("/").split("/")[-1]

    page_two = client.get("/reservations?page=2&limit=1")
    assert "return_to=" in page_two.text

    response = client.post(
        f"/reservations/{reservation_id}/delete",
        data={
            "confirm": "1",
            "return_to": "/reservations?page=2&limit=1",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert "page=2" in response.headers["location"]

    fallback = client.get(
        response.headers["location"], follow_redirects=False
    )
    assert fallback.status_code == 303
    assert "page=1" in fallback.headers["location"]
    assert client.get(fallback.headers["location"]).status_code == 200


def test_create_reservation_from_ui_redirects_to_detail(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    location = _create_via_ui(client, fake_uow, quantity=2)
    page = client.get(location)

    assert page.status_code == 200
    assert "Ayşe Yılmaz" in page.text
    assert "Rezerveli" in page.text
    assert "Kapıda teslim" in page.text
    assert "Teslim Et" in page.text
    assert "A5 (Depo + Bayi)" in page.text
    assert _product(fake_uow).physical_stock == 5


def test_create_requires_customer_name_in_ui(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    response = client.post(
        "/reservations",
        data={
            "customer_name": " ",
            "product_id": str(_product(fake_uow).id),
            "quantity": "1",
        },
    )

    assert response.status_code == 400
    assert "Müşteri adı zorunludur." in response.text


def test_dates_are_shown_in_turkish_format(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = _product(fake_uow)

    response = client.post(
        "/reservations",
        data={
            "customer_name": "Ayşe Yılmaz",
            "reservation_date": "10.11.2026",
            "product_id": str(product.id),
            "quantity": "1",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    reservation = next(iter(fake_uow.reservations.reservations.values()))
    assert reservation.reservation_date.date() == date(2026, 11, 10)

    page = client.get(response.headers["location"])
    assert page.status_code == 200
    assert "10 Kasım 2026" in page.text
    assert "10 Aralık 2027" in page.text


def test_new_reservation_date_input_has_picker_without_preview(
    client: TestClient,
) -> None:
    page = client.get("/reservations/new")

    assert page.status_code == 200
    assert 'name="reservation_date"' in page.text
    assert "data-date-picker" in page.text
    assert f'value="{TODAY}"' in page.text
    assert "reservation-date-preview" not in page.text


def test_create_error_keeps_submitted_reservation_date(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    response = client.post(
        "/reservations",
        data={
            "customer_name": " ",
            "reservation_date": "2026-11-10",
            "product_id": str(_product(fake_uow).id),
            "quantity": "1",
        },
    )

    assert response.status_code == 400
    assert "Müşteri adı zorunludur." in response.text
    assert 'name="reservation_date"' in response.text
    assert 'value="2026-11-10"' in response.text
    assert f'value="{TODAY}"' not in response.text


def test_detail_date_fields_use_turkish_picker(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = _product(fake_uow)
    create_reservation(
        fake_uow,
        "Ayşe Yılmaz",
        [NewReservationItem(product.id, 1)],
        reservation_date=datetime(2026, 11, 10, 9, tzinfo=UTC),
    )
    reservation = next(iter(fake_uow.reservations.reservations.values()))

    page = client.get(f"/reservations/{reservation.id}")

    assert page.status_code == 200
    assert 'name="service_date"' in page.text
    assert 'placeholder="Servis tarihi"' in page.text
    assert 'data-date-picker data-date-preview="edit-date-preview"' in page.text
    assert 'id="edit-date-preview"' in page.text
    assert "10 Kasım 2026" in page.text
    assert 'data-date-picker data-date-preview="snooze-date-preview"' in page.text


def test_layout_loads_local_turkish_picker_assets(client: TestClient) -> None:
    page = client.get("/reservations")

    assert page.status_code == 200
    assert "/static/vendor/flatpickr/flatpickr.min.css" in page.text
    assert "/static/vendor/flatpickr/flatpickr.min.js" in page.text
    assert "/static/vendor/flatpickr/l10n/tr.js" in page.text
    assert "/static/js/date-picker.js" in page.text
    assert "unpkg.com" not in page.text
    assert "cdn.jsdelivr" not in page.text


def test_create_redirect_shows_success_banner(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = _product(fake_uow)

    response = client.post(
        "/reservations",
        data={
            "customer_name": "Ayşe Yılmaz",
            "product_id": str(product.id),
            "quantity": "1",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert "msg=created" in response.headers["location"]

    page = client.get(response.headers["location"])
    assert page.status_code == 200
    assert "Rezervasyon oluşturuldu." in page.text
    assert "İşlem yapılamadı" not in page.text


def test_status_deliver_and_cancel_flow_through_ui(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    location = _create_via_ui(client, fake_uow, quantity=3)
    reservation_id = location.rsplit("/", 1)[-1]
    item_id = _item_id(fake_uow)

    status_response = client.post(
        f"/reservations/{reservation_id}/items/{item_id}/status",
        data={"target_status": "service_assigned", "note": "Servis atandı"},
        follow_redirects=False,
    )
    assert status_response.status_code == 303

    deliver_response = client.post(
        f"/reservations/{reservation_id}/items/{item_id}/deliver",
        data={"quantity": "1", "idempotency_key": "ui-delivery-1"},
        follow_redirects=False,
    )
    assert deliver_response.status_code == 303

    cancel_response = client.post(
        f"/reservations/{reservation_id}/items/{item_id}/cancel",
        data={"quantity": "1", "note": "Müşteri vazgeçti"},
        follow_redirects=False,
    )
    assert cancel_response.status_code == 303

    detail = client.get(f"/reservations/{reservation_id}?msg=delivered")
    assert detail.status_code == 200
    assert "Teslimat kaydedildi" in detail.text
    assert "Kısmi süreçte" in detail.text
    assert _product(fake_uow).physical_stock == 4
    assert len(fake_uow.products.stock_movements) == 1


def test_low_stock_delivery_error_is_shown(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    location = _create_via_ui(client, fake_uow, quantity=3)
    reservation_id = location.rsplit("/", 1)[-1]
    _product(fake_uow).physical_stock = 1

    response = client.get(
        f"/reservations/{reservation_id}?msg=error:Fiziksel stok yetersiz; teslim için gerekçe girilmelidir."
    )

    assert response.status_code == 200
    assert "gerekçe girilmelidir" in response.text


def test_failed_delivery_redirects_with_encoded_error(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    location = _create_via_ui(client, fake_uow, quantity=3)
    reservation_id = location.rsplit("/", 1)[-1]
    item_id = _item_id(fake_uow)
    _product(fake_uow).physical_stock = 1

    response = client.post(
        f"/reservations/{reservation_id}/items/{item_id}/deliver",
        data={"quantity": "3", "idempotency_key": "fail-1"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert "error%3A" in response.headers["location"]
    page = client.get(response.headers["location"])
    assert page.status_code == 200
    assert "gerekçe girilmelidir" in page.text


def test_snooze_shows_history_and_new_label(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    location = _create_via_ui(client, fake_uow, quantity=1)
    reservation_id = location.rsplit("/", 1)[-1]

    response = client.post(
        f"/reservations/{reservation_id}/reminder/snooze",
        data={"new_due_at": "", "note": "Müşteri arandı"},
        follow_redirects=False,
    )
    assert response.status_code == 303

    detail = client.get(f"/reservations/{reservation_id}?msg=snoozed")
    assert detail.status_code == 200
    assert "Hatırlatma ertelendi" in detail.text
    assert "Ertelendi" in detail.text
    assert "Müşteri arandı" in detail.text


def test_delete_reservation_from_ui_removes_it(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    location = _create_via_ui(client, fake_uow, quantity=2)
    reservation_id = location.rsplit("/", 1)[-1]

    response = client.post(
        f"/reservations/{reservation_id}/delete",
        data={"confirm": "1"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/reservations?msg=deleted"
    assert client.get(f"/reservations/{reservation_id}").status_code == 404
    assert fake_uow.reservations.reservations == {}

    page = client.get("/reservations?msg=deleted")
    assert page.status_code == 200
    assert "Rezervasyon silindi." in page.text


def test_delete_without_confirm_is_rejected(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    location = _create_via_ui(client, fake_uow, quantity=1)
    reservation_id = location.rsplit("/", 1)[-1]

    response = client.post(
        f"/reservations/{reservation_id}/delete",
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert "error%3A" in response.headers["location"]
    assert reservation_id in {
        str(reservation.id)
        for reservation in fake_uow.reservations.reservations.values()
    }


def test_delete_blocked_for_delivered_reservation_shows_message(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    location = _create_via_ui(client, fake_uow, quantity=2)
    reservation_id = location.rsplit("/", 1)[-1]
    item_id = _item_id(fake_uow)
    client.post(
        f"/reservations/{reservation_id}/items/{item_id}/deliver",
        data={"quantity": "1", "idempotency_key": "delete-block-1"},
        follow_redirects=False,
    )

    response = client.post(
        f"/reservations/{reservation_id}/delete",
        data={"confirm": "1"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert "error%3A" in response.headers["location"]
    page = client.get(response.headers["location"])
    assert "Teslim edilmiş ürünü olan rezervasyon silinemez" in page.text
    assert "Rezervasyonu Sil" not in page.text


def test_return_delivered_item_through_ui_restores_stock(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    location = _create_via_ui(client, fake_uow, quantity=3)
    reservation_id = location.rsplit("/", 1)[-1]
    item_id = _item_id(fake_uow)
    client.post(
        f"/reservations/{reservation_id}/items/{item_id}/deliver",
        data={"quantity": "2", "idempotency_key": "ui-return-delivery"},
        follow_redirects=False,
    )

    detail = client.get(f"/reservations/{reservation_id}")
    assert "İade Al / Geri Aç" in detail.text

    response = client.post(
        f"/reservations/{reservation_id}/return",
        data={
            "item_id": str(item_id),
            f"quantity_{item_id}": "1",
            "idempotency_key": "ui-return-1",
            "note": "Müşteri iade etti",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert "msg=returned" in response.headers["location"]
    page = client.get(response.headers["location"])
    assert page.status_code == 200
    assert "İade alındı; fiziksel stok güncellendi" in page.text
    assert _product(fake_uow).physical_stock == 4
    assert [movement.movement_type for movement in fake_uow.products.stock_movements] == [
        "delivery_out",
        "return_in",
    ]


def test_return_retry_from_ui_does_not_add_stock_twice(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    location = _create_via_ui(client, fake_uow, quantity=2)
    reservation_id = location.rsplit("/", 1)[-1]
    item_id = _item_id(fake_uow)
    client.post(
        f"/reservations/{reservation_id}/items/{item_id}/deliver",
        data={"quantity": "2", "idempotency_key": "ui-return-retry-delivery"},
        follow_redirects=False,
    )
    payload = {
        "item_id": str(item_id),
        f"quantity_{item_id}": "1",
        "idempotency_key": "ui-return-retry",
    }

    for _ in range(2):
        client.post(
            f"/reservations/{reservation_id}/return",
            data=payload,
            follow_redirects=False,
        )

    assert _product(fake_uow).physical_stock == 4
    assert len(fake_uow.products.stock_movements) == 2


def test_cancelled_item_can_be_restored_through_ui(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    location = _create_via_ui(client, fake_uow, quantity=2)
    reservation_id = location.rsplit("/", 1)[-1]
    item_id = _item_id(fake_uow)
    client.post(
        f"/reservations/{reservation_id}/items/{item_id}/cancel",
        data={"quantity": "2", "note": "Müşteri vazgeçti"},
        follow_redirects=False,
    )
    detail = client.get(f"/reservations/{reservation_id}")
    assert "İptali Geri Al" in detail.text

    response = client.post(
        f"/reservations/{reservation_id}/items/{item_id}/restore",
        data={"note": "Müşteri tekrar istedi"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert "msg=cancelled_restored" in response.headers["location"]
    page = client.get(response.headers["location"])
    assert page.status_code == 200
    assert "İptal geri alındı; ürün yeniden rezerve edildi." in page.text
    assert _product(fake_uow).physical_stock == 5
    assert fake_uow.products.stock_movements == []


def test_print_list_is_a5_and_includes_products(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    _create_via_ui(client, fake_uow, quantity=2)

    response = client.get("/reservations/print?status=open")

    assert response.status_code == 200
    assert "A5 Rezervasyon Listesi" in response.text
    assert "print-a5.css" in response.text
    assert "<th>Ürünler</th>" in response.text
    assert "07325 A" in response.text
    assert "A4 Rezervasyon Listesi" not in response.text
    assert "Üstbilgi ve altbilgi" in response.text


def test_print_both_copies_and_single_copy(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    location = _create_via_ui(client, fake_uow, quantity=2)
    reservation_id = location.rsplit("/", 1)[-1]

    both = client.get(f"/reservations/{reservation_id}/print?copy=both")
    assert both.status_code == 200
    assert "DEPO KOPYASI" in both.text
    assert "BAYİ KOPYASI" in both.text
    assert "print-page-break" in both.text

    depot = client.get(f"/reservations/{reservation_id}/print?copy=depot")
    assert "DEPO KOPYASI" in depot.text
    assert "BAYİ KOPYASI" not in depot.text

    listing = client.get("/reservations/print?status=open")
    assert listing.status_code == 200
    assert "BayiOS Rezervasyon Listesi" in listing.text
    assert "Ayşe Yılmaz" in listing.text


def test_htmx_list_fragment(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    _create_via_ui(client, fake_uow, quantity=1)

    response = client.get("/reservations?status=open", headers={"HX-Request": "true"})

    assert response.status_code == 200
    assert "Ayşe Yılmaz" in response.text
    assert "<!doctype html>" not in response.text


def test_home_lists_overdue_reminders(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = _product(fake_uow)
    create_reservation(
        fake_uow,
        "Gecikmiş Müşteri",
        [NewReservationItem(product.id, 1)],
        reservation_date=datetime(2024, 1, 15, tzinfo=UTC),
    )

    response = client.get("/")

    assert response.status_code == 200
    assert "Hatırlatmalar" in response.text
    assert "Gecikmiş Müşteri" in response.text
    assert "Gecikmiş" in response.text


def test_product_detail_links_to_new_reservation(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = _product(fake_uow)

    detail = client.get(f"/products/{product.id}")
    new_page = client.get(f"/reservations/new?product_id={product.id}")

    assert detail.status_code == 200
    assert f"/reservations/new?product_id={product.id}" in detail.text
    assert new_page.status_code == 200
    assert "07325 A" in new_page.text
    assert "Rezervasyonu Kaydet" in new_page.text


def test_delete_products_blocked_by_open_reservation(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = _product(fake_uow)
    create_reservation(
        fake_uow,
        "Ayşe Yılmaz",
        [NewReservationItem(product.id, 1)],
    )

    response = client.post(
        "/products/bulk-delete",
        data={
            "product_ids": str(product.id),
            "confirmed": "yes_delete_permanently",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"].endswith("msg=delete_blocked")
    assert product.id in fake_uow.products.products


def test_reservation_detail_shows_current_product_external_id(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = _product(fake_uow)
    product.external_id = "8000"
    location = _create_via_ui(client, fake_uow, quantity=1)

    product.external_id = "9000"
    page = client.get(location)

    assert page.status_code == 200
    assert "ID: 9000" in page.text
    assert "ID: 8000" not in page.text




def test_reservation_list_has_mobile_filter_menu_and_short_title(
    client: TestClient,
) -> None:
    html = client.get("/reservations").text

    assert "mobile-filter-toggle" in html
    assert "Filtreler" in html
    assert "data-list-filter-dot" in html
    assert "filters-open" in html
    assert 'class="title-full">Rezervasyonlar</span>' in html
    assert 'class="title-short">Rezerveler</span>' in html

def test_reservation_list_date_filter_print_and_export(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    from bayios.application.date_filters import ISTANBUL

    product = _product(fake_uow)
    now = datetime.now(UTC)
    for name, days_ago in (
        ("Bugün Müşteri", 0),
        ("Haftalık Müşteri", 5),
        ("Eski Müşteri", 40),
    ):
        response = client.post(
            "/reservations",
            data={
                "customer_name": name,
                "reservation_date": TODAY,
                "product_id": str(product.id),
                "quantity": "1",
            },
            follow_redirects=False,
        )
        assert response.status_code == 303
        reservation = next(
            row
            for row in fake_uow.reservations.reservations.values()
            if row.customer_name == name
        )
        reservation.reservation_date = now - timedelta(days=days_ago)

    today = client.get("/reservations?status=open&date_filter=today")
    assert today.status_code == 200
    assert today.text.count('class="reservation-row"') == 1
    assert "Bugün Müşteri" in today.text
    assert "Haftalık Müşteri" not in today.text
    assert '<option value="today" selected>' in today.text

    week = client.get("/reservations?status=open&date_filter=7d&limit=1")
    assert week.text.count('class="reservation-row"') == 1
    assert "Toplam 2 rezervasyon" in week.text
    assert "Eski Müşteri" not in week.text

    second_page = client.get(
        "/reservations?status=open&date_filter=7d&limit=1&page=2"
    )
    assert second_page.text.count('class="reservation-row"') == 1
    assert "Toplam 2 rezervasyon" in second_page.text

    month = client.get("/reservations?status=open&date_filter=30d")
    assert month.text.count('class="reservation-row"') == 2

    local_now = now.astimezone(ISTANBUL)
    start = (local_now - timedelta(days=6)).date().isoformat()
    end = (local_now - timedelta(days=4)).date().isoformat()
    custom = client.get(
        "/reservations?status=open&date_filter=custom"
        f"&date_start={start}&date_end={end}"
    )
    assert custom.text.count('class="reservation-row"') == 1
    assert "Haftalık Müşteri" in custom.text

    printed = client.get("/reservations/print?status=open&date_filter=7d")
    assert printed.status_code == 200
    assert "Bugün Müşteri" in printed.text
    assert "Haftalık Müşteri" in printed.text
    assert "Eski Müşteri" not in printed.text

    exported = client.get("/reservations/export/json?status=open&date_filter=7d")
    payload = json.loads(exported.content)
    assert {
        reservation["customer_name"] for reservation in payload["reservations"]
    } == {"Bugün Müşteri", "Haftalık Müşteri"}

    xlsx = client.get("/reservations/export/xlsx?status=open&date_filter=7d")
    assert xlsx.status_code == 200
    assert "export/xlsx?status=open" in week.text
    assert "date_filter=7d" in week.text

def test_reservation_list_products_column_and_json_export(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    _product(fake_uow)
    _create_via_ui(client, fake_uow, quantity=2)

    listing = client.get("/reservations")
    assert listing.status_code == 200
    assert "Ürünler" in listing.text
    assert "07325 A" in listing.text
    assert "JSON Dışa Aktar" in listing.text

    exported = client.get("/reservations/export/json?status=")
    assert exported.status_code == 200
    payload = json.loads(exported.content)
    assert payload["reservations"][0]["items"][0]["product_name"] == "07325 A"
    assert payload["reservations"][0]["items"][0]["quantity"] == 2


def test_reservation_json_import_preview_accepts_exported_payload(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    _create_via_ui(client, fake_uow, quantity=1)
    source = export_reservations_json(fake_uow, status=None)

    preview = client.post(
        "/imports/reservations/preview",
        files={"file": ("rezervasyonlar.json", source, "application/json")},
    )

    assert preview.status_code == 200
    assert "Rezervasyon JSON İçe Aktarma Önizlemesi" in preview.text
    assert "Ayşe Yılmaz" in preview.text
