"""Alembic environment; the URL comes from DATABASE_URL, the schema optionally
from ``-x db_schema=...`` so parallel deliveries never share the public schema.
"""

from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from reward_engine.db import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    return url


def _schema() -> str | None:
    value = context.get_x_argument(as_dictionary=True).get("db_schema", "")
    return value or None


def _version_table(schema: str | None) -> str:
    return f"{schema}.alembic_version" if schema else "alembic_version"


def run_migrations_offline() -> None:
    schema = _schema()
    context.configure(
        url=_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_schemas=schema is not None,
        version_table_schema=schema,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    schema = _schema()
    engine = create_engine(_url())
    with engine.connect() as connection:
        if schema:
            connection.exec_driver_sql(f"SET search_path TO {schema}")
            connection.commit()
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_schemas=schema is not None,
            version_table_schema=schema,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()