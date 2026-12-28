"""The way to the database. Every transaction says first which restaurant it works for."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import get_args
from uuid import UUID

from sqlalchemy import CheckConstraint, MetaData, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import Settings


class Base(DeclarativeBase):
    """All tables start from here."""

    # Fixed name patterns, so a later migration can find and change a rule by its name.
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
        }
    )


def only_values(column: str, literal: object) -> CheckConstraint:
    """The database accepts only the values of a Literal type, like the ones in our schemas."""
    values = ", ".join(f"'{value}'" for value in get_args(literal))
    return CheckConstraint(f"{column} IN ({values})", name=column)


def create_engine(settings: Settings, pool_size: int = 10) -> AsyncEngine:
    return create_async_engine(
        str(settings.database_url),
        pool_size=pool_size,
        max_overflow=0,  # the pool can't grow in secret and use up all connections of Postgres
        pool_pre_ping=True,  # replaces connections that died, for example after a restart
        hide_parameters=True,  # without this, an SQL error would write transcripts into the logs
        connect_args={"timeout": 10, "command_timeout": 30},
    )


class Database:
    def __init__(self, engine: AsyncEngine) -> None:
        self._sessions = async_sessionmaker(engine, expire_on_commit=False)

    @asynccontextmanager
    async def for_restaurant(self, restaurant_id: UUID) -> AsyncIterator[AsyncSession]:
        """One transaction for one restaurant. Postgres hides the rows of all others.

        It saves at the end of the block, and undoes everything if there was an error.
        Keep it short: never wait for Sarvam, Gemini or S3 inside.
        """
        async with self._sessions.begin() as session:
            # "true" = only for this transaction. The next one on this connection starts empty.
            await session.execute(
                text("SELECT set_config('app.restaurant_id', :restaurant_id, true)"),
                {"restaurant_id": str(restaurant_id)},
            )
            yield session

    @asynccontextmanager
    async def before_restaurant_is_known(self) -> AsyncIterator[AsyncSession]:
        """Only for finding out who is calling. Tables with customer data look empty here."""
        async with self._sessions.begin() as session:
            yield session
