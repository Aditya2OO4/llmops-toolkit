"""Alembic environment. The URL is set programmatically by llmops_server.db.migrate()."""

from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine

from llmops_server.models import Base

config = context.config
target_metadata = Base.metadata


def run_migrations_online() -> None:
    engine = create_engine(config.get_main_option("sqlalchemy.url"))
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run_migrations_online()
