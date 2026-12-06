from __future__ import annotations


def require_test_database_name(database_name: str | None) -> None:
    if database_name is None or not database_name.lower().endswith("_test"):
        raise ValueError(
            "BAYIOS_TEST_DATABASE_URL must target a dedicated database "
            "whose name ends in '_test'; integration fixtures drop its public schema."
        )
