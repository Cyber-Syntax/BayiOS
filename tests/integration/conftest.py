from __future__ import annotations

import os

import pytest
from sqlalchemy.engine import make_url

from tests.integration_database_safety import require_test_database_name


def pytest_configure(config: pytest.Config) -> None:
    database_url = os.environ.get("BAYIOS_TEST_DATABASE_URL")
    if not database_url:
        return

    database_name = make_url(database_url).database
    try:
        require_test_database_name(database_name)
    except ValueError as exc:
        pytest.exit(
            f"Refusing destructive integration tests: {exc}",
            returncode=4,
        )
