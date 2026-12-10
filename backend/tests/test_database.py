import os

import pytest
from sqlalchemy import inspect

from app.db.models import EXPECTED_TABLES, reflect_existing_models
from app.db.session import get_engine, ping_database


def test_expected_model_table_inventory_is_fifteen_tables() -> None:
    assert len(EXPECTED_TABLES) == 15


@pytest.mark.skipif(
    os.getenv("RUN_DB_INTEGRATION") != "1",
    reason="set RUN_DB_INTEGRATION=1 to run against an isolated MySQL 8.0.46 database",
)
def test_mysql_is_reachable_and_reflection_does_not_change_schema() -> None:
    engine = get_engine()
    ping_database()

    before = set(inspect(engine).get_table_names())
    assert before == EXPECTED_TABLES

    reflected = reflect_existing_models(engine)
    assert set(reflected.by_table) == EXPECTED_TABLES
    assert len(reflected.by_table) == 15

    # Reflection must not create, alter, or drop database tables.
    after = set(inspect(engine).get_table_names())
    assert after == before
