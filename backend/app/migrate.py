"""Brings the tables up to date, before the new version of the app starts.

uv run python -m app.migrate

"alembic upgrade head" stops with an error when the tables are newer than the code. But that is
normal when we go back to an older version, and then the older version must still start.
"""

import asyncio
import logging

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import BACKEND_DIR, get_settings
from app.core.logs import set_up_logs

logger = logging.getLogger("app.migrate")


async def version_of(database_url: str) -> str | None:
    engine = create_async_engine(database_url, poolclass=pool.NullPool)
    try:
        async with engine.connect() as connection:
            return await connection.run_sync(
                lambda sync: MigrationContext.configure(sync).get_current_revision()
            )
    finally:
        await engine.dispose()


def migrate(config: Config, database_url: str) -> None:
    config.attributes["database_url"] = database_url
    known = [step.revision for step in ScriptDirectory.from_config(config).walk_revisions()]
    before = asyncio.run(version_of(database_url))
    if before is not None and before not in known:
        logger.warning("tables_are_newer", extra={"version": before, "known": known[0]})
        return
    command.upgrade(config, "head")
    logger.info("tables_are_ready", extra={"before": before, "version": known[0]})


if __name__ == "__main__":
    set_up_logs()
    url = get_settings().migration_database_url
    if url is None:
        raise SystemExit("Set MIGRATION_DATABASE_URL first. See .env.example")
    migrate(Config(BACKEND_DIR / "alembic.ini"), str(url))
