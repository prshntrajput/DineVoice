import asyncio
from typing import get_args

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.config import BACKEND_DIR
from app.migrate import migrate, version_of
from app.modules.auth.models import Role
from app.modules.extraction.schemas import Category, Sentiment
from app.modules.feedback.models import Source, Status
from app.modules.reports.models import WordsStatus
from tests.integration.conftest import OWNER_URL

(HEAD,) = ScriptDirectory.from_config(Config(BACKEND_DIR / "alembic.ini")).get_heads()


def test_the_tables_in_code_and_in_the_database_are_the_same(migrations: Config) -> None:
    """Fails when a model was changed and nobody wrote the migration."""
    command.check(migrations)


def test_the_way_back_works_too(migrations: Config) -> None:
    command.downgrade(migrations, "base")
    command.upgrade(migrations, "head")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("rule", "literal"),
    [
        ("ck_observations_category", Category),
        ("ck_observations_sentiment", Sentiment),
        ("ck_observations_source", Source),
        ("ck_feedback_status", Status),
        ("ck_users_role", Role),
        ("ck_reports_words_status", WordsStatus),
    ],
)
async def test_the_database_accepts_the_same_words_as_the_code(
    owner: AsyncEngine, rule: str, literal: object
) -> None:
    """Alembic does not compare these rules, so a new category could be forgotten."""
    async with owner.connect() as connection:
        allowed = await connection.scalars(
            text(
                "SELECT (regexp_matches(pg_get_constraintdef(oid), '''([a-z_]+)''', 'g'))[1]"
                " FROM pg_constraint WHERE conname = :rule"
            ),
            {"rule": rule},
        )
        assert set(allowed) == set(get_args(literal))


def set_version(version: str) -> None:
    async def write() -> None:
        engine = create_async_engine(OWNER_URL)
        async with engine.begin() as connection:
            await connection.execute(
                text("UPDATE alembic_version SET version_num = :version"), {"version": version}
            )
        await engine.dispose()

    asyncio.run(write())


def test_a_new_version_brings_the_tables_up_to_date(migrations: Config) -> None:
    command.downgrade(migrations, "0008")
    migrate(migrations, OWNER_URL)
    assert asyncio.run(version_of(OWNER_URL)) == HEAD
    migrate(migrations, OWNER_URL)  # and once more, like after a restart
    assert asyncio.run(version_of(OWNER_URL)) == HEAD


def test_an_older_version_starts_with_newer_tables(migrations: Config) -> None:
    """Without this, we could not go back after a bad release."""
    set_version("9999")
    try:
        migrate(migrations, OWNER_URL)
        assert asyncio.run(version_of(OWNER_URL)) == "9999"
    finally:
        set_version(HEAD)
