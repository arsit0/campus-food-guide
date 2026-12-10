from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from sqlalchemy import MetaData
from sqlalchemy.engine import Engine
from sqlalchemy.orm import registry


EXPECTED_TABLES = frozenset(
    {
        "app_user",
        "category",
        "restaurant",
        "dish",
        "favorite",
        "dish_rating",
        "restaurant_submission",
        "dish_submission",
        "community_note",
        "community_note_image",
        "dish_favorite",
        "note_like",
        "note_favorite",
        "admin_credential",
        "admin_session",
    }
)


@dataclass(frozen=True)
class ReflectedModelSet:
    mapper_registry: Any
    by_table: dict[str, type]


def reflect_existing_models(engine: Engine) -> ReflectedModelSet:
    """Map the existing V1.0 tables without issuing schema-changing DDL."""
    metadata = MetaData()
    metadata.reflect(bind=engine, only=sorted(EXPECTED_TABLES))

    missing = EXPECTED_TABLES.difference(metadata.tables)
    if missing:
        missing_names = ", ".join(sorted(missing))
        raise RuntimeError(
            "Database is missing required V1.0 tables: " + missing_names
        )

    mapper_registry = registry(metadata=metadata)
    models: dict[str, type] = {}

    for table_name in sorted(EXPECTED_TABLES):
        class_name = "".join(part.capitalize() for part in table_name.split("_"))
        model_class = type(class_name, (), {})
        mapper_registry.map_imperatively(model_class, metadata.tables[table_name])
        models[table_name] = model_class

    return ReflectedModelSet(
        mapper_registry=mapper_registry,
        by_table=models,
    )


@lru_cache(maxsize=4)
def get_existing_models(engine: Engine) -> ReflectedModelSet:
    return reflect_existing_models(engine)


@lru_cache(maxsize=4)
def get_user_model(engine: Engine) -> type:
    return get_existing_models(engine).by_table['app_user']
