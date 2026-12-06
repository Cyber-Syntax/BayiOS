from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from bayios.bootstrap import ApplicationSettings
from bayios.main import create_app
from bayios.web.deps import get_unit_of_work
from tests.fakes import FakeUnitOfWork


@pytest.fixture
def client() -> Iterator[TestClient]:
    uow = FakeUnitOfWork()
    app = create_app(
        ApplicationSettings(
            database_url="postgresql+psycopg://user:pass@localhost:5432/bayios"
        )
    )
    app.dependency_overrides[get_unit_of_work] = lambda: uow
    with TestClient(app) as test_client:
        yield test_client


def test_established_navigation_sections_are_reachable(
    client: TestClient,
) -> None:
    sections = (
        ("/", "Ana Sayfa"),
        ("/products", "Ürünler"),
        ("/campaigns", "Kampanyalar"),
        ("/offers", "Teklifler"),
        ("/reservations", "Rezervasyonlar"),
        ("/stock", "Stok/Sayım"),
        ("/commissions", "Komisyonlar"),
        ("/settings", "Ayarlar"),
    )

    for path, label in sections:
        response = client.get(path)
        assert response.status_code == 200, path
        assert label in response.text, path
