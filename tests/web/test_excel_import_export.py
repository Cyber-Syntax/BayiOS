from __future__ import annotations

import base64
import io
import re
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from bayios.adapters.db.models.products import Product
from bayios.application.campaigns import (
    CampaignInput,
    CampaignProductInput,
    create_campaign,
)
from bayios.application.commissions import create_commission_period
from bayios.application.date_filters import ISTANBUL
from bayios.application.offers import OfferInput, OfferItemInput, create_offer
from bayios.application.reservations import NewReservationItem, create_reservation
from bayios.bootstrap import ApplicationSettings
from bayios.domain.campaigns import (
    CampaignType,
    DiscountType,
    ProductRelationType,
)
from bayios.domain.offers import PaymentType
from bayios.main import create_app
from bayios.web.deps import get_unit_of_work
from bayios.web.downloads import export_filename
from tests.fakes import FakeUnitOfWork


@pytest.fixture
def fake_uow() -> FakeUnitOfWork:
    uow = FakeUnitOfWork()
    product = Product(
        id=uuid.uuid4(),
        name="Buzdolabı",
        name_normalized="buzdolabı",
        regular_price=Decimal(50000),
        website_discounted_price=Decimal(46000),
        cost_price=Decimal(36000),
        physical_stock=1,
    )
    uow.products.add(product)
    create_campaign(
        uow,
        CampaignInput(
            name="Düğün",
            campaign_type=CampaignType.GIFT,
            starts_at=datetime(2026, 11, 1, tzinfo=UTC),
            ends_at=datetime(2026, 11, 30, tzinfo=UTC),
            discount_type=DiscountType.GIFT,
            gift_description="Buzluk",
            products=(
                CampaignProductInput(product.id, ProductRelationType.QUALIFYING),
            ),
        ),
    )
    create_offer(
        uow,
        OfferInput(
            customer_name="Ayşe",
            customer_phone="",
            payment_type=PaymentType.CASH,
            dealer_discount_percent=Decimal(10),
            items=(OfferItemInput(product.id, 1),),
        ),
    )
    create_reservation(
        uow,
        "Mehmet",
        (NewReservationItem(product.id, 1),),
        reservation_date=datetime(2026, 11, 10, tzinfo=UTC),
    )
    create_commission_period(uow, 2026, 11)
    return uow


@pytest.fixture
def client(fake_uow: FakeUnitOfWork) -> TestClient:
    app = create_app(
        ApplicationSettings(
            database_url="postgresql+psycopg://user:pass@localhost:5432/bayios"
        )
    )
    app.dependency_overrides[get_unit_of_work] = lambda: fake_uow
    return TestClient(app)


def test_import_pages_and_export_endpoints(client: TestClient) -> None:
    for path in (
        "/imports/campaigns",
        "/imports/offers",
        "/imports/commissions/rates",
        "/imports/commissions/limits",
        "/imports/reservations",
    ):
        response = client.get(path)
        assert response.status_code == 200
        assert "Şablon İndir" in response.text

    for path in (
        "/campaigns/export/xlsx",
        "/offers/export/xlsx",
        "/commissions/export/rates.xlsx",
        "/commissions/export/limits.xlsx",
        "/reservations/export/xlsx",
        "/stock/export/xlsx",
        "/imports/products/template",
        "/imports/campaigns/template",
        "/imports/offers/template",
        "/imports/commissions/rates/template",
        "/imports/commissions/limits/template",
        "/imports/reservations/template",
    ):
        response = client.get(path)
        assert response.status_code == 200
        assert response.content.startswith(b"PK")


def test_export_filename_uses_istanbul_time() -> None:
    assert (
        export_filename(
            "bayios-rezervasyonlar",
            "xlsx",
            now=datetime(2026, 11, 29, 15, 9, 1, tzinfo=UTC),
        )
        == "bayios-rezervasyonlar-29112026-180901.xlsx"
    )


def test_every_download_has_istanbul_timestamped_filename(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    campaign = next(iter(fake_uow.campaigns.campaigns.values()))
    cases = (
        ("/products/export/csv", "bayios-urunler", "csv"),
        ("/products/export/xlsx", "bayios-urunler", "xlsx"),
        ("/campaigns/export/xlsx", "bayios-kampanyalar", "xlsx"),
        ("/campaigns/export/json", "bayios-kampanyalar", "json"),
        (
            f"/campaigns/{campaign.id}/export/xlsx",
            f"bayios-kampanya-{campaign.id}",
            "xlsx",
        ),
        (
            f"/campaigns/{campaign.id}/export/json",
            f"bayios-kampanya-{campaign.id}",
            "json",
        ),
        ("/offers/export/xlsx", "bayios-teklifler", "xlsx"),
        ("/offers/export/json", "bayios-teklifler", "json"),
        ("/reservations/export/xlsx", "bayios-rezervasyonlar", "xlsx"),
        ("/reservations/export/json", "bayios-rezervasyonlar", "json"),
        ("/stock/export/xlsx", "bayios-stok", "xlsx"),
        ("/stock/export/xlsx?stock_status=in_stock", "bayios-stok-stokta", "xlsx"),
        (
            "/commissions/export/rates.xlsx",
            "bayios-komisyon-oranlari",
            "xlsx",
        ),
        (
            "/commissions/export/limits.xlsx",
            "bayios-taksit-limitleri",
            "xlsx",
        ),
        ("/settings/banks/export.xlsx", "bayios-bankalar", "xlsx"),
        ("/settings/categories/export.xlsx", "bayios-kategoriler", "xlsx"),
        ("/imports/products/template", "bayios-sablon-urunler", "xlsx"),
        (
            "/imports/campaigns/template",
            "bayios-sablon-kampanyalar",
            "xlsx",
        ),
        ("/imports/offers/template", "bayios-sablon-teklifler", "xlsx"),
        (
            "/imports/reservations/template",
            "bayios-sablon-rezervasyonlar",
            "xlsx",
        ),
        (
            "/imports/commissions/rates/template",
            "bayios-sablon-komisyon-oranlari",
            "xlsx",
        ),
        (
            "/imports/commissions/limits/template",
            "bayios-sablon-taksit-limitleri",
            "xlsx",
        ),
    )
    before = datetime.now(ISTANBUL)
    for path, stem, extension in cases:
        response = client.get(path)
        assert response.status_code == 200, path
        header = response.headers["content-disposition"]
        match = re.fullmatch(
            rf"attachment; filename={re.escape(stem)}-(\d{{8}})-(\d{{6}})\.{extension}",
            header,
        )
        assert match is not None, (path, header)
        stamp = datetime.strptime(
            f"{match.group(1)}{match.group(2)}", "%d%m%Y%H%M%S"
        ).replace(tzinfo=ISTANBUL)
        assert abs((stamp - before).total_seconds()) < 120, (path, stamp)


def test_product_export_contains_new_columns(client: TestClient) -> None:
    response = client.get("/products/export/xlsx")
    workbook = load_workbook(io.BytesIO(response.content))
    headers = [cell.value for cell in workbook.active[1]]
    assert "Alış Fiyatı" in headers
    assert "Kredi Kartı Taban Fiyatı" in headers
    assert "Nakit Taban Fiyatı" in headers
    assert "Aktif Kampanya" in headers


def test_campaign_preview_and_commit_routes(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    export_response = client.get("/campaigns/export/xlsx")
    exported = export_response.content
    filename = export_response.headers["content-disposition"].split(
        "filename=", 1
    )[1]
    preview = client.post(
        "/imports/campaigns/preview",
        files={
            "file": (
                filename,
                exported,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert preview.status_code == 200
    assert "Kampanya Excel İçe Aktarma Önizlemesi" in preview.text

    commit = client.post(
        "/imports/campaigns/commit",
        data={
            "file_name": filename,
            "file_type": "xlsx",
            "source_b64": base64.b64encode(exported).decode("ascii"),
            "import_token": "campaign-web-1",
            "decisions_json": "{}",
        },
        follow_redirects=False,
    )
    assert commit.status_code == 303
    assert "msg=import_success" in commit.headers["location"]


def test_offer_detail_shows_inline_profit_summary(client: TestClient) -> None:
    response = client.get("/offers")
    assert response.status_code == 200
    match = re.search(r"/offers/([0-9a-f-]{36})", response.text)
    assert match is not None
    detail = client.get(f"/offers/{match.group(1)}")
    assert detail.status_code == 200
    assert "Kâr / Komisyon Özeti" in detail.text
    assert "Kâr / Zarar" in detail.text
    assert "Komisyon Sonrası" in detail.text


def test_commission_rate_preview_route(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Komisyon Oranları"
    sheet.append(
        ["Dönem", "Kanal", "Banka", "Ürün Grubu", "Ödero Bandı", "Taksit", "Oran %"]
    )
    sheet.append(["2026-11", "POS", "", "Klima", "", 3, 2.5])
    stream = io.BytesIO()
    workbook.save(stream)
    response = client.post(
        "/imports/commissions/rates/preview",
        files={"file": ("oranlar.xlsx", stream.getvalue())},
    )
    assert response.status_code == 200
    assert "Komisyon Oranları Excel İçe Aktarma Önizlemesi" in response.text


def test_campaign_detail_excel_routes(
    client: TestClient, fake_uow: FakeUnitOfWork
) -> None:
    campaign = next(iter(fake_uow.campaigns.campaigns.values()))
    export = client.get(f"/campaigns/{campaign.id}/export/xlsx")
    assert export.status_code == 200
    assert export.content.startswith(b"PK")
    workbook = load_workbook(io.BytesIO(export.content))
    assert workbook["Kampanya Ürünleri"]["A1"].value == "Ürün ID"
    assert workbook["Kampanya Ürünleri"]["B1"].value == "Ürün Adı"
    assert workbook["Kampanya Ürünleri"]["C1"].value == "İlişki Türü"

    page = client.get(f"/imports/campaigns?campaign_id={campaign.id}")
    assert page.status_code == 200
    assert f'name="campaign_id" value="{campaign.id}"' in page.text
