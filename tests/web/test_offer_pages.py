from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from bayios.adapters.db.models.products import Product
from bayios.application.campaigns import (
    CampaignInput,
    CampaignProductInput,
    create_campaign,
)
from bayios.application.offers import (
    OfferInput,
    OfferItemInput,
    create_offer,
    get_offer_detail,
    set_offer_status,
)
from bayios.application.offers.json_io import export_offers_json
from bayios.bootstrap import ApplicationSettings
from bayios.domain.campaigns import (
    CampaignType,
    DiscountType,
    ProductRelationType,
)
from bayios.domain.offers import PaymentType
from bayios.main import create_app
from bayios.web.deps import get_unit_of_work
from tests.fakes import FakeUnitOfWork


def _seed_pos_commission(fake_uow: FakeUnitOfWork) -> None:
    from datetime import UTC, datetime

    from bayios.adapters.db.models.commissions import (
        Bank,
        CommissionPeriod,
        CommissionRate,
    )
    from bayios.domain.commissions import period_bounds

    now = datetime.now(UTC)
    start, end = period_bounds(now.year, now.month)
    period = CommissionPeriod(
        id=uuid.uuid4(),
        period_key=now.strftime("%Y-%m"),
        valid_from=start,
        valid_until=end,
        status="active",
    )
    fake_uow.commissions.add_period(period)
    fake_uow.commissions.add_bank(
        Bank(
            id=uuid.uuid4(),
            name="Akbank",
            name_normalized="akbank",
            is_active=True,
        )
    )
    for installment in range(1, 7):
        fake_uow.commissions.add_rate(
            CommissionRate(
                id=uuid.uuid4(),
                period_id=period.id,
                channel="pos",
                bank_id=None,
                product_group="other",
                amount_tier=None,
                installment_count=installment,
                commission_percent=Decimal("2.00"),
                scope_key=f"pos||other|-|{installment}",
            )
        )


def test_offer_comparison_includes_cash_and_banks(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    _seed_pos_commission(fake_uow)
    product = next(iter(fake_uow.products.get_all()))

    response = client.post(
        "/offers/compare",
        data={
            "payment_type": "card",
            "dealer_discount_percent": "10",
            "dealer_discount_cash_percent": "20",
            "channel": "pos",
            "installment_count": "1",
            "card_type": "consumer",
            "product_id": str(product.id),
            "quantity": "1",
            "campaign_id": "",
            "gift_present": "",
            "unit_price_cash": "",
            "unit_price_card": "",
        },
        headers={"HX-Request": "true"},
    )

    assert response.status_code == 200
    assert "Taksit Seçenekleri" in response.text
    assert "Nakit" in response.text
    assert "Genel (tüm bankalar)" in response.text
    assert "Akbank" in response.text
    assert "36.800,00 TL" in response.text


def test_basket_preview_shows_campaign_base_price(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))

    response = client.post(
        "/offers/basket-preview",
        data={
            "payment_type": "cash",
            "dealer_discount_percent": "10",
            "dealer_discount_cash_percent": "10",
            "product_id": str(product.id),
            "quantity": "1",
            "campaign_id": "",
            "gift_present": "",
            "unit_price_cash": "",
            "unit_price_card": "",
        },
        headers={"HX-Request": "true"},
    )

    assert response.status_code == 200
    assert "Taban" in response.text
    assert "Taban Toplam" in response.text
    assert "46.000,00 TL" in response.text
    assert "4.000,00 TL" in response.text


def test_cash_and_card_discounts_are_independent(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    response = client.post(
        "/offers",
        data={
            "customer_name": "Nakit Müşteri",
            "payment_type": "cash",
            "dealer_discount_percent": "10",
            "dealer_discount_cash_percent": "20",
            "product_id": str(product.id),
            "quantity": "1",
            "campaign_id": "",
            "gift_present": "",
            "unit_price_cash": "",
            "unit_price_card": "",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    detail = client.get(response.headers["location"])
    assert "36.800,00 TL" in detail.text
    assert "Nakit İndirimi" in detail.text


def test_delete_offer_from_detail(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    created = client.post(
        "/offers",
        data={
            "customer_name": "Silinecek",
            "payment_type": "cash",
            "dealer_discount_percent": "10",
            "dealer_discount_cash_percent": "10",
            "product_id": str(product.id),
            "quantity": "1",
            "campaign_id": "",
            "gift_present": "",
            "unit_price_cash": "",
            "unit_price_card": "",
        },
        follow_redirects=False,
    )
    offer_id = created.headers["location"].split("?")[0].rsplit("/", 1)[-1]
    deleted = client.post(
        f"/offers/{offer_id}/delete",
        data={"confirm": "1"},
        follow_redirects=False,
    )
    assert deleted.status_code == 303
    assert deleted.headers["location"].startswith("/offers")
    assert "Teklif silindi" in client.get(deleted.headers["location"]).text
    assert client.get(f"/offers/{offer_id}").status_code == 404



@pytest.fixture
def fake_uow() -> FakeUnitOfWork:
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="Buzdolabı",
        name_normalized="buzdolabı",
        regular_price=Decimal("50000.00"),
        website_discounted_price=Decimal("46000.00"),
        cost_price=Decimal("36000.00"),
        physical_stock=1,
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


def test_offers_list_and_form_render(client: TestClient) -> None:
    listing = client.get("/offers")
    form = client.get("/offers/new")

    assert listing.status_code == 200
    assert "Teklifler" in listing.text
    assert "Teklifler (yakında)" not in listing.text
    assert form.status_code == 200
    assert "Yeni Teklif" in form.text
    assert "Bayi İndirimi" in form.text
    assert "POS ile aynı (otomatik)" in form.text


def test_new_offer_prefills_product_from_deep_link(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))

    response = client.get(f"/offers/new?product_id={product.id}")

    assert response.status_code == 200
    assert product.name in response.text
    assert str(product.id) in response.text


def test_offers_htmx_search_returns_partial(client: TestClient) -> None:
    response = client.get(
        "/offers?q=Ayşe", headers={"HX-Request": "true"}
    )

    assert response.status_code == 200
    assert "<!doctype html>" not in response.text
    assert "Teklif bulunmuyor." in response.text


def test_create_cash_offer_from_ui(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))

    response = client.post(
        "/offers",
        data={
            "customer_name": "Ayşe Yılmaz",
            "customer_phone": "555",
            "payment_type": "cash",
            "dealer_discount_percent": "10",
            "product_id": str(product.id),
            "quantity": "1",
            "campaign_id": "",
            "gift_present": "",
            "unit_price_cash": "",
            "unit_price_card": "",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    location = response.headers["location"]
    detail = client.get(location)
    assert detail.status_code == 200
    assert "Ayşe Yılmaz" in detail.text
    assert "41.400,00 TL" in detail.text
    assert "Taslak" in detail.text

    printed = client.get(f"{location.split('?')[0]}/print")
    assert printed.status_code == 200
    assert "Müşteri Teklifi (A5)" in printed.text
    assert "print-a5.css" in printed.text


def test_offer_detail_quick_reserve_and_sell_buttons(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    created = client.post(
        "/offers",
        data={
            "customer_name": "Ayşe Yılmaz",
            "customer_phone": "555",
            "payment_type": "cash",
            "dealer_discount_percent": "10",
            "product_id": str(product.id),
            "quantity": "1",
            "campaign_id": "",
            "gift_present": "",
            "unit_price_cash": "",
            "unit_price_card": "",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    offer_id = created.headers["location"].split("?")[0].rsplit("/", 1)[-1]

    detail = client.get(f"/offers/{offer_id}")
    assert "Rezervasyon Aç" in detail.text
    assert "Teslim Et (Hızlı Sat)" in detail.text
    assert "Stok yeterli" in detail.text
    assert 'id="low-stock-reason"' not in detail.text

    reserved = client.post(
        f"/offers/{offer_id}/reserve", follow_redirects=False
    )
    assert reserved.status_code == 303
    assert "msg=reserved" in reserved.headers["location"]
    assert product.physical_stock == 1

    sold = client.post(
        f"/offers/{offer_id}/sell",
        data={"low_stock_reason": ""},
        follow_redirects=False,
    )
    assert sold.status_code == 303
    assert "msg=sold" in sold.headers["location"]
    assert product.physical_stock == 0

    retried = client.post(
        f"/offers/{offer_id}/sell",
        data={"low_stock_reason": ""},
        follow_redirects=False,
    )
    assert retried.status_code == 303
    retry_detail = client.get(retried.headers["location"])
    assert "Teklif zaten satılmış." in retry_detail.text
    assert product.physical_stock == 0

    detail = client.get(f"/offers/{offer_id}")
    assert "Rezervasyonu Gör" in detail.text


def test_offer_form_has_live_comparison_and_basket_totals(
    client: TestClient,
) -> None:
    form = client.get("/offers/new")

    assert form.status_code == 200
    assert 'id="offer-comparison"' in form.text
    assert "hx-trigger=\"load delay:800ms, change from:#offer-form" in form.text
    assert 'id="basket-totals"' in form.text
    assert "Normal Toplam" in form.text
    assert "Kart Bayi İndirimi" in form.text


def test_offer_comparison_hides_oliz_when_product_has_none(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    from datetime import UTC, datetime, timedelta

    from bayios.application.campaigns import (
        CampaignInput,
        CampaignProductInput,
        create_campaign,
    )
    from bayios.domain.campaigns import (
        BasePriceType,
        CampaignType,
        DiscountType,
        ProductRelationType,
    )

    _seed_pos_commission(fake_uow)
    product = next(iter(fake_uow.products.get_all()))
    product.website_discounted_price = None
    now = datetime.now(UTC)
    create_campaign(
        fake_uow,
        CampaignInput(
            name="Düğün",
            campaign_type=CampaignType.PRODUCT_DISCOUNT,
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=30),
            base_price_type=BasePriceType.REGULAR,
            discount_type=DiscountType.PERCENT,
            discount_value=Decimal(10),
            products=(
                CampaignProductInput(product.id, ProductRelationType.BENEFIT),
            ),
        ),
    )

    response = client.post(
        "/offers/compare",
        data={
            "payment_type": "card",
            "dealer_discount_percent": "10",
            "dealer_discount_cash_percent": "10",
            "channel": "pos",
            "installment_count": "1",
            "card_type": "consumer",
            "product_id": str(product.id),
            "quantity": "1",
            "campaign_id": "auto",
            "gift_present": "",
            "unit_price_cash": "",
            "unit_price_card": "",
        },
        headers={"HX-Request": "true"},
    )

    assert response.status_code == 200
    assert "Senaryo Özeti" in response.text
    assert "Kampanya + bayi" in response.text
    assert "Oliz" not in response.text


def test_offer_detail_hides_oliz_when_product_has_none(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    product.website_discounted_price = None
    created = client.post(
        "/offers",
        data={
            "customer_name": "İndirimsiz",
            "payment_type": "cash",
            "dealer_discount_percent": "10",
            "dealer_discount_cash_percent": "10",
            "product_id": str(product.id),
            "quantity": "1",
            "campaign_id": "",
            "gift_present": "",
            "unit_price_cash": "",
            "unit_price_card": "",
        },
        follow_redirects=False,
    )
    detail = client.get(created.headers["location"])

    assert detail.status_code == 200
    assert "Oliz" not in detail.text
    assert "Normal Toplam" in detail.text


def test_offer_list_products_column_and_json_export(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    create_offer(
        fake_uow,
        OfferInput(
            customer_name="Liste Müşterisi",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 2),),
            cash_total_override=Decimal("15000.00"),
        ),
    )

    listing = client.get("/offers")
    assert listing.status_code == 200
    assert "Ürünler" in listing.text
    assert "Buzdolabı ×2" in listing.text
    assert "JSON Dışa Aktar" in listing.text

    exported = client.get("/offers/export/json")
    assert exported.status_code == 200
    payload = json.loads(exported.content)
    assert payload["offers"][0]["items"][0]["product_name"] == "Buzdolabı"
    assert payload["offers"][0]["items"][0]["quantity"] == 2
    assert payload["offers"][0]["cash_total_override"] == "15000.00"




def test_offer_list_has_mobile_filter_menu(client: TestClient) -> None:
    html = client.get("/offers").text

    assert "mobile-filter-toggle" in html
    assert "Filtreler" in html
    assert "data-list-filter-dot" in html
    assert "catalog-toolbar" in html
    assert "filters-open" in html

def test_offer_list_date_filter_and_exports(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    from datetime import UTC, datetime, timedelta

    from bayios.application.date_filters import ISTANBUL

    product = next(iter(fake_uow.products.get_all()))
    now = datetime.now(UTC)
    for name, days_ago in (
        ("Bugünkü Müşteri", 0),
        ("Haftalık Müşteri", 5),
        ("Eski Müşteri", 40),
    ):
        offer_id = create_offer(
            fake_uow,
            OfferInput(
                customer_name=name,
                customer_phone=None,
                payment_type=PaymentType.CASH,
                dealer_discount_percent=Decimal(10),
                items=(OfferItemInput(product.id, 1),),
            ),
        )
        offer = fake_uow.offers.get(offer_id)
        assert offer is not None
        offer.created_at = now - timedelta(days=days_ago)

    today = client.get("/offers?date_filter=today")
    assert today.status_code == 200
    assert today.text.count('class="offer-row"') == 1
    assert "Bugünkü Müşteri" in today.text
    assert "Haftalık Müşteri" not in today.text
    assert '<option value="today" selected>' in today.text

    week = client.get("/offers?date_filter=7d&limit=1")
    assert week.text.count('class="offer-row"') == 1
    assert "Toplam 2 teklif" in week.text
    assert "Bugünkü Müşteri" in week.text
    assert "Eski Müşteri" not in week.text

    second_page = client.get("/offers?date_filter=7d&limit=1&page=2")
    assert second_page.text.count('class="offer-row"') == 1
    assert "Haftalık Müşteri" in second_page.text
    assert "Toplam 2 teklif" in second_page.text

    month = client.get("/offers?date_filter=30d")
    assert month.text.count('class="offer-row"') == 2

    local_now = now.astimezone(ISTANBUL)
    start = (local_now - timedelta(days=6)).date().isoformat()
    end = (local_now - timedelta(days=4)).date().isoformat()
    custom = client.get(
        f"/offers?date_filter=custom&date_start={start}&date_end={end}"
    )
    assert custom.text.count('class="offer-row"') == 1
    assert "Haftalık Müşteri" in custom.text
    assert '<option value="custom" selected>' in custom.text

    invalid_custom = client.get("/offers?date_filter=custom")
    assert invalid_custom.text.count('class="offer-row"') == 3

    exported = client.get("/offers/export/json?date_filter=7d")
    payload = json.loads(exported.content)
    assert {offer["customer_name"] for offer in payload["offers"]} == {
        "Bugünkü Müşteri",
        "Haftalık Müşteri",
    }

    xlsx = client.get("/offers/export/xlsx?date_filter=7d")
    assert xlsx.status_code == 200
    assert "export/xlsx?date_filter=7d" in week.text

def test_offer_line_long_campaign_name_uses_wrapping_text_not_badge(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    from datetime import UTC, datetime, timedelta

    from bayios.application.campaigns import (
        CampaignInput,
        CampaignProductInput,
        create_campaign,
    )
    from bayios.domain.campaigns import (
        BasePriceType,
        CampaignType,
        DiscountType,
        ProductRelationType,
    )

    product = next(iter(fake_uow.products.get_all()))
    long_name = (
        "Seçili Beyaz Eşya, Ankastre Set alımına Kurutma Makineleri "
        "veya Klimalarda %50'ye Varan İndirim Fırsatı!"
    )
    now = datetime.now(UTC)
    create_campaign(
        fake_uow,
        CampaignInput(
            name=long_name,
            campaign_type=CampaignType.PRODUCT_DISCOUNT,
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=30),
            base_price_type=BasePriceType.REGULAR,
            discount_type=DiscountType.PERCENT,
            discount_value=Decimal(50),
            products=(CampaignProductInput(product.id, ProductRelationType.BENEFIT),),
        ),
    )

    form = client.get(f"/offers/new?product_id={product.id}")

    assert form.status_code == 200
    assert "Kurutma Makineleri" in form.text
    assert "offer-line-campaign-name" in form.text
    assert (
        '<span class="badge badge-info" x-text="item.campaign_name"></span>'
        not in form.text
    )


def test_offer_form_has_manual_totals_sticky_bar_and_collapsible_options(
    client: TestClient,
) -> None:
    form = client.get("/offers/new")

    assert form.status_code == 200
    assert "Nakit Toplam (manuel)" in form.text
    assert "Kart Toplam (manuel)" in form.text
    assert "sticky-action-bar" in form.text
    assert "offer-scenario-summary" in form.text
    assert "Senaryo Özeti" in form.text
    assert "<details" in form.text
    assert "Taksit Seçenekleri" in form.text
    assert "applyManualTotals" in form.text


def test_offer_json_import_preview_accepts_exported_payload(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    create_offer(
        fake_uow,
        OfferInput(
            customer_name="JSON Müşterisi",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1),),
        ),
    )
    source = export_offers_json(fake_uow)

    preview = client.post(
        "/imports/offers/preview",
        files={"file": ("teklifler.json", source, "application/json")},
    )
    assert preview.status_code == 200
    assert "Teklif JSON İçe Aktarma Önizlemesi" in preview.text
    assert "JSON Müşterisi" in preview.text


def test_offer_form_has_pos_value_fields(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    form = client.get(f"/offers/new?product_id={product.id}")

    assert form.status_code == 200
    assert "Hedef Nihai Fiyat" in form.text
    assert "POS Kampanya Oranı" in form.text
    assert "POS Değeri" in form.text
    assert "POS Sabit İndirim" in form.text
    assert "POS Toplamı" in form.text
    assert "Toplam POS Değeri" in form.text
    assert '"pos_campaign_percent": 10' in form.text


def test_offer_detail_shows_totals_footer_without_line_total_column(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    created = client.post(
        "/offers",
        data={
            "customer_name": "Toplam Müşterisi",
            "payment_type": "cash",
            "dealer_discount_percent": "10",
            "product_id": str(product.id),
            "quantity": "2",
            "campaign_id": "",
            "gift_present": "",
            "unit_price_cash": "",
            "unit_price_card": "",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    detail = client.get(created.headers["location"])
    assert detail.status_code == 200
    assert "Satır Toplamı" not in detail.text
    assert "Toplam Adet" in detail.text
    assert "Normal Toplam" in detail.text
    assert "Taban Toplam" in detail.text
    assert "Nakit Toplam" in detail.text
    assert "Kart Toplam" in detail.text
    assert "Toplam Satış" in detail.text
    assert "Uygulanan Komisyon" in detail.text
    assert "Komisyon Sonrası" in detail.text
    assert "Toplam Kampanya Hakedişi" in detail.text


def test_offer_detail_shows_note(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    note = "Müşteri 3 gün içinde teslim alacak; montaj randevusu aranacak."
    created = client.post(
        "/offers",
        data={
            "customer_name": "Notlu Müşteri",
            "note": note,
            "payment_type": "cash",
            "dealer_discount_percent": "10",
            "product_id": str(product.id),
            "quantity": "1",
            "campaign_id": "",
            "gift_present": "",
            "unit_price_cash": "",
            "unit_price_card": "",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    detail = client.get(created.headers["location"])
    assert detail.status_code == 200
    assert "Teklif Notu" in detail.text
    assert note in detail.text
    assert 'class="offer-note-text"' in detail.text


def test_offer_detail_hides_note_panel_when_empty(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    created = client.post(
        "/offers",
        data={
            "customer_name": "Notsuz Müşteri",
            "payment_type": "cash",
            "dealer_discount_percent": "10",
            "product_id": str(product.id),
            "quantity": "1",
            "campaign_id": "",
            "gift_present": "",
            "unit_price_cash": "",
            "unit_price_card": "",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    detail = client.get(created.headers["location"])
    assert detail.status_code == 200
    assert "Teklif Notu" not in detail.text


def _offer_id_from_location(location: str) -> uuid.UUID:
    return uuid.UUID(location.split("?")[0].rstrip("/").split("/")[-1])


def _post_offer(
    client: TestClient,
    product_id: uuid.UUID,
    **overrides: str,
) -> object:
    data = {
        "customer_name": "Para Formatı",
        "payment_type": "cash",
        "dealer_discount_percent": "10",
        "dealer_discount_cash_percent": "10",
        "product_id": str(product_id),
        "quantity": "1",
        "campaign_id": "",
        "gift_present": "",
        "unit_price_cash": "",
        "unit_price_card": "",
    }
    data.update(overrides)
    return client.post("/offers", data=data, follow_redirects=False)


def test_accepted_offer_can_refresh_missing_cost(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    product.cost_price = None
    created = _post_offer(client, product.id)
    assert created.status_code == 303
    offer_id = _offer_id_from_location(created.headers["location"])
    client.post(
        f"/offers/{offer_id}/status", data={"target_status": "presented"}
    )
    client.post(
        f"/offers/{offer_id}/status", data={"target_status": "accepted"}
    )
    product.cost_price = Decimal("30000.00")

    detail = client.get(f"/offers/{offer_id}")
    assert "Eksik Maliyeti Güncelle" in detail.text

    response = client.post(
        f"/offers/{offer_id}/refresh-costs", follow_redirects=False
    )
    assert response.status_code == 303
    page = client.get(response.headers["location"])
    assert "1 eksik maliyet satırı güncellendi." in page.text
    assert "Eksik Maliyeti Güncelle" not in page.text

    stored = get_offer_detail(fake_uow, offer_id)
    assert stored is not None
    assert stored.items[0].cost_price_snapshot == Decimal("30000.00")

    repeated = client.post(
        f"/offers/{offer_id}/refresh-costs", follow_redirects=False
    )
    repeated_page = client.get(repeated.headers["location"])
    assert "maliyeti eksik satır yok" in repeated_page.text


def test_draft_offer_can_refresh_missing_cost(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    product.cost_price = None
    created = _post_offer(client, product.id)
    assert created.status_code == 303
    offer_id = _offer_id_from_location(created.headers["location"])

    detail = client.get(f"/offers/{offer_id}")
    assert detail.status_code == 200
    assert "Taslak" in detail.text
    assert "Eksik Maliyeti Güncelle" in detail.text

    product.cost_price = Decimal("30000.00")
    response = client.post(
        f"/offers/{offer_id}/refresh-costs", follow_redirects=False
    )
    assert response.status_code == 303
    page = client.get(response.headers["location"])
    assert "1 eksik maliyet satırı güncellendi." in page.text
    assert "Eksik Maliyeti Güncelle" not in page.text


def test_offer_cost_sync_is_available_and_explicitly_updates_snapshot(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    product.cost_price = Decimal("800.00")
    created = _post_offer(client, product.id)
    offer_id = _offer_id_from_location(created.headers["location"])
    saved = get_offer_detail(fake_uow, offer_id)
    assert saved is not None
    previous_cost = saved.items[0].cost_price_snapshot

    product.cost_price = Decimal("900.00")
    detail = client.get(f"/offers/{offer_id}")
    assert "Teklif Maliyetlerini Güncelle" in detail.text
    unchanged = get_offer_detail(fake_uow, offer_id)
    assert unchanged is not None
    assert unchanged.items[0].cost_price_snapshot == previous_cost

    response = client.post(f"/offers/{offer_id}/sync-costs", follow_redirects=False)
    assert response.status_code == 303
    updated = get_offer_detail(fake_uow, offer_id)
    assert updated is not None
    assert updated.items[0].cost_price_snapshot == Decimal("900.00")


def test_offer_detail_sell_modal_requires_reason_when_stock_short(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    product.physical_stock = 0
    created = _post_offer(client, product.id)
    assert created.status_code == 303
    offer_id = _offer_id_from_location(created.headers["location"])

    detail = client.get(f"/offers/{offer_id}")
    assert detail.status_code == 200
    assert 'class="modal-box offer-sell-modal"' in detail.text
    assert "Stok yetersiz" in detail.text
    assert "Stok gerekçesi *" in detail.text
    assert 'id="low-stock-reason"' in detail.text
    assert re.search(
        r'<input[^>]*id="low-stock-reason"[^>]*\brequired\b', detail.text
    )

    blocked = client.post(
        f"/offers/{offer_id}/sell",
        data={"low_stock_reason": ""},
        follow_redirects=False,
    )
    assert blocked.status_code == 303
    blocked_page = client.get(blocked.headers["location"])
    assert "gerekçe girilmelidir" in blocked_page.text

    sold = client.post(
        f"/offers/{offer_id}/sell",
        data={"low_stock_reason": "Sayım hatası"},
        follow_redirects=False,
    )
    assert sold.status_code == 303
    assert "msg=sold" in sold.headers["location"]


def test_offer_date_can_be_changed_without_touching_line_snapshots(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    created = _post_offer(
        client, product.id, offer_date="2026-01-02"
    )
    assert created.status_code == 303
    offer_id = _offer_id_from_location(created.headers["location"])

    client.post(
        f"/offers/{offer_id}/status", data={"target_status": "presented"}
    )
    client.post(
        f"/offers/{offer_id}/status", data={"target_status": "accepted"}
    )

    before = get_offer_detail(fake_uow, offer_id)
    assert before is not None
    before_prices = (
        before.items[0].unit_price_cash,
        before.items[0].unit_price_card,
        before.items[0].cost_price_snapshot,
    )

    edited = client.get(f"/offers/{offer_id}/edit")
    assert edited.status_code == 200
    assert 'name="offer_date"' in edited.text

    response = client.post(
        f"/offers/{offer_id}/date",
        data={"offer_date": "2026-02-03"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    page = client.get(response.headers["location"])
    assert "Teklif tarihi güncellendi" in page.text
    assert "03.02.2026" in page.text

    after = get_offer_detail(fake_uow, offer_id)
    assert after is not None
    assert after.offer.created_at.date() == date(2026, 2, 3)
    assert (
        after.items[0].unit_price_cash,
        after.items[0].unit_price_card,
        after.items[0].cost_price_snapshot,
    ) == before_prices

    invalid = client.post(
        f"/offers/{offer_id}/date",
        data={"offer_date": "bozuk"},
        follow_redirects=False,
    )
    assert invalid.status_code == 303
    invalid_page = client.get(invalid.headers["location"])
    assert "Teklif tarihi geçersiz." in invalid_page.text


def test_offer_accepts_turkish_money_amounts(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    created = _post_offer(
        client,
        product.id,
        unit_price_cash="4.914,98",
        unit_price_card="4.914,98",
    )
    assert created.status_code == 303
    detail = client.get(created.headers["location"])
    assert detail.status_code == 200
    assert "4.914,98 TL" in detail.text
    stored = get_offer_detail(
        fake_uow, _offer_id_from_location(created.headers["location"])
    )
    assert stored is not None
    assert stored.items[0].unit_price_cash == Decimal("4914.98")
    assert stored.items[0].unit_price_card == Decimal("4914.98")


def test_offer_accepts_turkish_thousands_without_kurus(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    created = _post_offer(client, product.id, unit_price_cash="4.914")
    assert created.status_code == 303
    stored = get_offer_detail(
        fake_uow, _offer_id_from_location(created.headers["location"])
    )
    assert stored is not None
    assert stored.items[0].unit_price_cash == Decimal("4914.00")


def test_offer_accepts_turkish_manual_total(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    created = _post_offer(client, product.id, cash_total_override="4.914,98")
    assert created.status_code == 303
    detail = client.get(created.headers["location"])
    assert detail.status_code == 200
    assert "Manuel Toplam" in detail.text
    offer_id = _offer_id_from_location(created.headers["location"])
    stored = get_offer_detail(fake_uow, offer_id)
    assert stored is not None
    assert stored.offer.cash_total_override == Decimal("4914.98")
    edit = client.get(f"/offers/{offer_id}/edit")
    assert edit.status_code == 200
    assert "4.914,98" in edit.text


@pytest.mark.parametrize("raw", ["4914.98", "4 914,98"])
def test_offer_rejects_non_turkish_money_input(
    client: TestClient, fake_uow: FakeUnitOfWork, raw: str
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    response = _post_offer(client, product.id, unit_price_cash=raw)
    assert response.status_code == 400
    assert "Fiyat değeri geçersiz." in response.text


def test_offer_edit_form_formats_money_as_turkish(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    created = _post_offer(client, product.id, unit_price_cash="4.914,98")
    assert created.status_code == 303
    offer_id = _offer_id_from_location(created.headers["location"])
    edit = client.get(f"/offers/{offer_id}/edit")
    assert edit.status_code == 200
    assert "4.914,98" in edit.text


def test_offer_still_accepts_dot_decimal_discount(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    created = _post_offer(
        client,
        product.id,
        dealer_discount_percent="10.5",
        dealer_discount_cash_percent="10.5",
    )
    assert created.status_code == 303
    stored = get_offer_detail(
        fake_uow, _offer_id_from_location(created.headers["location"])
    )
    assert stored is not None
    assert stored.offer.dealer_discount_percent == Decimal("10.5")


def test_compare_empty_clears_scenario_summary_oob(
    client: TestClient,
) -> None:
    response = client.post(
        "/offers/compare",
        data={},
        headers={"HX-Request": "true"},
    )

    assert response.status_code == 200
    assert "Taksit seçenekleri için ürün ekleyin" in response.text
    assert 'id="offer-scenario-summary"' in response.text
    assert "hx-swap-oob" in response.text


def test_compare_error_clears_scenario_summary_oob(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    response = client.post(
        "/offers/compare",
        data={
            "payment_type": "card",
            "dealer_discount_percent": "10",
            "dealer_discount_cash_percent": "10",
            "channel": "pos",
            "installment_count": "1",
            "card_type": "consumer",
            "product_id": str(product.id),
            "quantity": "1",
            "campaign_id": "",
            "gift_present": "",
            "unit_price_cash": "",
            "unit_price_card": "",
        },
        headers={"HX-Request": "true"},
    )

    assert response.status_code == 200
    assert "Karşılaştırma yapılamadı" in response.text
    assert 'id="offer-scenario-summary"' in response.text
    assert "hx-swap-oob" in response.text


def test_edit_offer_without_campaign_preserves_empty_selection(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    created = client.post(
        "/offers",
        data={
            "customer_name": "Kampanyasız",
            "payment_type": "cash",
            "dealer_discount_percent": "10",
            "dealer_discount_cash_percent": "10",
            "product_id": str(product.id),
            "quantity": "1",
            "campaign_id": "",
            "gift_present": "",
            "unit_price_cash": "",
            "unit_price_card": "",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    offer_id = (
        created.headers["location"].split("?")[0].rstrip("/").split("/")[-1]
    )

    edit = client.get(f"/offers/{offer_id}/edit")

    assert edit.status_code == 200
    assert '"campaign_id": ""' in edit.text

def test_offer_extra_share_is_saved_and_shown(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))

    created = client.post(
        "/offers",
        data={
            "customer_name": "Ek Hakediş Müşterisi",
            "payment_type": "cash",
            "dealer_discount_percent": "10",
            "dealer_discount_cash_percent": "10",
            "product_id": str(product.id),
            "quantity": "1",
            "campaign_id": "",
            "gift_present": "",
            "unit_price_cash": "",
            "unit_price_card": "",
            "extra_share_amount": "100,00",
            "extra_share_note": "Harici kampanya",
        },
        follow_redirects=False,
    )

    assert created.status_code == 303
    offer_id = (
        created.headers["location"].split("?")[0].rstrip("/").split("/")[-1]
    )
    detail = client.get(f"/offers/{offer_id}")
    assert detail.status_code == 200
    assert "Ek Hakediş" in detail.text
    assert "100,00 TL" in detail.text
    assert "Harici kampanya" in detail.text

    stored = get_offer_detail(fake_uow, uuid.UUID(offer_id))
    assert stored is not None
    assert stored.offer.extra_share_amount == Decimal("100.00")
    assert stored.offer.extra_share_note == "Harici kampanya"

    edit = client.get(f"/offers/{offer_id}/edit")
    assert edit.status_code == 200
    assert 'name="extra_share_amount"' in edit.text
    assert 'name="extra_share_note"' in edit.text


def test_feasibility_page_exports_and_prints(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    offer_id = create_offer(
        fake_uow,
        OfferInput(
            customer_name="Fizibilite Müşterisi",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1),),
            extra_share_amount=Decimal("100.00"),
        ),
    )
    set_offer_status(fake_uow, offer_id, "presented")
    set_offer_status(fake_uow, offer_id, "accepted")

    page = client.get(
        "/offers/feasibility?status=accepted&date_filter=month&group_by=day"
    )
    assert page.status_code == 200
    assert "Teklif Fizibilitesi" in page.text
    assert "Grup Özeti" in page.text
    assert "Ek Hakediş" in page.text
    assert "PDF / Yazdır" in page.text
    assert "Bu rapor yalnızca Bayios" in page.text

    printed = client.get(
        "/offers/feasibility/print?status=accepted&date_filter=month&group_by=day"
    )
    assert printed.status_code == 200
    assert "BayiOS Teklif Fizibilitesi" in printed.text
    assert "PDF / Yazdır" in printed.text
    assert "Bu rapor yalnızca Bayios" not in printed.text

    exported = client.get(
        "/offers/feasibility/export/xlsx?status=accepted&date_filter=month&group_by=day"
    )
    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith(
        "application/vnd.openxmlformats"
    )
    workbook = load_workbook(BytesIO(exported.content))
    assert workbook.sheetnames == ["Bilgi", "Özet", "Teklifler"]
    assert "Ek Hakediş" in [cell.value for cell in workbook["Özet"][1]]


def test_offer_delete_keeps_page_and_falls_back_when_empty(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    first = _post_offer(client, product.id)
    _post_offer(client, product.id)
    offer_id = _offer_id_from_location(first.headers["location"])

    page_two = client.get("/offers?page=2&limit=1")
    assert 'name="return_to"' in page_two.text

    response = client.post(
        f"/offers/{offer_id}/delete",
        data={"confirm": "1", "return_to": "/offers?page=2&limit=1"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert "page=2" in response.headers["location"]
    assert "msg=deleted" in response.headers["location"]

    fallback = client.get(
        response.headers["location"], follow_redirects=False
    )
    assert fallback.status_code == 303
    assert "page=1" in fallback.headers["location"]
    assert client.get(fallback.headers["location"]).status_code == 200


def test_gift_offer_shows_normal_price_discount_and_zero_payable(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    buyer = next(
        product
        for product in fake_uow.products.get_all()
        if product.name == "Buzdolabı"
    )
    gift = Product(
        id=uuid.uuid4(),
        name="CM 3626 IC",
        name_normalized="cm 3626 ic",
        regular_price=Decimal("4699.00"),
        website_discounted_price=Decimal("3899.00"),
        cost_price=Decimal("3000.00"),
        physical_stock=1,
    )
    fake_uow.products.add(gift)
    now = datetime.now(UTC)
    create_campaign(
        fake_uow,
        CampaignInput(
            name="Çay Makinesi Hediye",
            campaign_type=CampaignType.GENERAL,
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=30),
            discount_type=DiscountType.INFO_ONLY,
            gift_description=None,
            gift_optional=False,
            min_basket_total=Decimal("40000.00"),
            products=(
                CampaignProductInput(
                    gift.id, ProductRelationType.GIFT
                ),
            ),
        ),
    )
    offer_id = create_offer(
        fake_uow,
        OfferInput(
            customer_name="Hediye Vitrini",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(0),
            dealer_discount_cash_percent=Decimal(0),
            items=(
                OfferItemInput(buyer.id, 1, auto_campaign=True),
            ),
        ),
    )

    detail = client.get(f"/offers/{offer_id}")

    assert detail.status_code == 200
    assert "Hediye" in detail.text
    assert "İndirim: 4.699,00 TL" in detail.text
    assert "0,00" in detail.text


def test_offer_detail_product_names_link_to_product_page(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    offer_id = create_offer(
        fake_uow,
        OfferInput(
            customer_name="Ürün Bağlantısı",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1),),
        ),
    )

    detail = client.get(f"/offers/{offer_id}")

    assert detail.status_code == 200
    assert f'href="/products/{product.id}"' in detail.text
    assert "Ürün detayını aç" in detail.text


def test_offer_detail_shows_product_updated_message(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    product = next(iter(fake_uow.products.get_all()))
    offer_id = create_offer(
        fake_uow,
        OfferInput(
            customer_name="Ürün Güncelleme Mesajı",
            customer_phone=None,
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1),),
        ),
    )

    response = client.get(f"/offers/{offer_id}?msg=product_updated")

    assert response.status_code == 200
    assert "Ürün bilgileri güncellendi" in response.text
    assert "fiyat ve maliyet snapshot'ları değişmedi" in response.text
