"""Tests with a real Postgres. Start it first:

docker compose -f infra/docker-compose.yml up -d --wait

They use their own database, dinevoice_test. Your normal database is never touched.
"""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.config import BACKEND_DIR, Settings
from app.core.db import Database, create_engine

TEST_DATABASE = "dinevoice_test"
SERVER = "localhost:5432"
OWNER_URL = f"postgresql+asyncpg://dinevoice_owner:dev@{SERVER}/{TEST_DATABASE}"
APP_URL = f"postgresql+asyncpg://app_user:dev@{SERVER}/{TEST_DATABASE}"


async def create_empty_database() -> None:
    # A database can't be created inside a transaction, so: AUTOCOMMIT.
    engine = create_async_engine(
        f"postgresql+asyncpg://dinevoice_owner:dev@{SERVER}/postgres", isolation_level="AUTOCOMMIT"
    )
    try:
        async with engine.connect() as connection:
            await connection.execute(text(f"DROP DATABASE IF EXISTS {TEST_DATABASE} WITH (FORCE)"))
            await connection.execute(text(f"CREATE DATABASE {TEST_DATABASE}"))
    except OSError:
        pytest.exit("Postgres is not running. See tests/integration/conftest.py", returncode=1)
    finally:
        await engine.dispose()


@pytest.fixture(scope="session")
def migrations() -> Config:
    """The real migrations, on a new and empty test database."""
    asyncio.run(create_empty_database())
    config = Config(BACKEND_DIR / "alembic.ini")
    config.attributes["database_url"] = OWNER_URL
    command.upgrade(config, "head")
    return config


@pytest.fixture
async def owner(migrations: Config) -> AsyncIterator[AsyncEngine]:
    """Sees everything. The tests use it to prepare data and to look at the truth."""
    engine = create_async_engine(OWNER_URL)
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE restaurants, ai_usage CASCADE"))
    yield engine
    await engine.dispose()


@pytest.fixture
async def app_engine(
    migrations: Config, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[AsyncEngine]:
    """The same engine and the same database user as the real API."""
    monkeypatch.setenv("DATABASE_URL", APP_URL)
    # One connection, so each transaction gets the one that the last transaction used.
    engine = create_engine(Settings(), pool_size=1)
    yield engine
    await engine.dispose()


@pytest.fixture
def database(app_engine: AsyncEngine) -> Database:
    return Database(app_engine)


@dataclass
class RestaurantForTest:
    id: UUID
    device_id: UUID
    feedback_id: UUID


@pytest.fixture
async def two_restaurants(owner: AsyncEngine) -> tuple[RestaurantForTest, RestaurantForTest]:
    """Each one has a tablet, one feedback, its transcript, one observation and one AI call."""
    first, second = (RestaurantForTest(uuid4(), uuid4(), uuid4()) for _ in range(2))
    async with owner.begin() as connection:
        for restaurant in (first, second):
            values = {
                "restaurant": restaurant.id,
                "device": restaurant.device_id,
                "feedback": restaurant.feedback_id,
                "submission": uuid4(),
            }
            for statement in (
                "INSERT INTO restaurants (id, name) VALUES (:restaurant, 'Test')",
                "INSERT INTO devices (id, restaurant_id, name) VALUES (:device, :restaurant, 'T1')",
                "INSERT INTO feedback"
                " (id, restaurant_id, device_id, client_submission_id, consent_version)"
                " VALUES (:feedback, :restaurant, :device, :submission, 'v1')",
                "INSERT INTO transcripts (feedback_id, restaurant_id, text, provider, model)"
                " VALUES (:feedback, :restaurant, 'Dal was cold', 'fake', 'fake')",
                "INSERT INTO observations (restaurant_id, feedback_id, category, aspect,"
                " sentiment, observation, evidence, feedback_at) VALUES (:restaurant, :feedback,"
                " 'food_quality', 'dal', 'negative', 'Dal was cold', 'Dal was cold', now())",
                "INSERT INTO ai_usage (restaurant_id, step, provider, model, cost_inr,"
                " latency_ms, ok) VALUES (:restaurant, 'extract', 'fake', 'fake', 0.05, 10, true)",
            ):
                await connection.execute(text(statement), values)
    return first, second
