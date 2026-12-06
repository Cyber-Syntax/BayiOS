from __future__ import annotations

import pytest

from tests.integration_database_safety import require_test_database_name


@pytest.mark.parametrize(
    "database_name",
    ["bayios_test", "bayios_regression_20261206_test"],
)
def test_accepts_dedicated_test_database_names(database_name: str) -> None:
    require_test_database_name(database_name)


@pytest.mark.parametrize("database_name", [None, "bayios", "bayios_dev"])
def test_rejects_application_database_names(database_name: str | None) -> None:
    with pytest.raises(ValueError, match="dedicated database"):
        require_test_database_name(database_name)
