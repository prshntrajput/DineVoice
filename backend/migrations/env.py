"""Alembic runs this file for every command. It connects as the owner of the tables."""

import asyncio

from alembic import context
from sqlalchemy import Connection, pool
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.tables import Base


def database_url() -> str:
    # The tests give their own address, so they can never touch your normal database.
    given = context.config.attributes.get("database_url")
    if given:
        return str(given)
    url = get_settings().migration_database_url
    if url is None:
        raise SystemExit("Set MIGRATION_DATABASE_URL first. See .env.example")
    return str(url)


def run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def main() -> None:
    engine = create_async_engine(database_url(), poolclass=pool.NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(run)
    await engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline mode is not supported. Start Postgres and try again.")
asyncio.run(main())
