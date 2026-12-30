"""Tests with a real Postgres, S3 and Redis. Start them first:

docker compose -f infra/docker-compose.yml up -d --wait

They use their own database, bucket and Redis number. Your normal data is never touched.
"""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from alembic import command
from alembic.config import Config
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.config import BACKEND_DIR, Settings
from app.core.db import Database, create_engine
from app.main import app
from app.modules.auth.cli import add_user
from app.modules.auth.models import Role
from app.providers.s3_storage import create_s3_client
from tests.conftest import SLOT

TEST_DATABASE = f"dinevoice_test_{SLOT}"
SERVER = "localhost:5432"
OWNER_URL = f"postgresql+asyncpg://dinevoice_owner:dev@{SERVER}/{TEST_DATABASE}"
APP_URL = f"postgresql+asyncpg://app_user:dev@{SERVER}/{TEST_DATABASE}"
SWEEPER_URL = f"postgresql+asyncpg://app_sweeper:dev@{SERVER}/{TEST_DATABASE}"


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
    engine = create_engine(Settings().database_url, pool_size=1)
    yield engine
    await engine.dispose()


@pytest.fixture
def database(app_engine: AsyncEngine) -> Database:
    return Database(app_engine)


@pytest.fixture
def bucket() -> Any:
    """A new and empty bucket of the local S3, with its client."""
    settings = Settings()  # not get_settings(), because that would keep the wrong DATABASE_URL
    client = create_s3_client(settings)
    names = [found["Name"] for found in client.list_buckets()["Buckets"]]
    if settings.s3_bucket not in names:
        client.create_bucket(Bucket=settings.s3_bucket)
    for file in client.list_objects_v2(Bucket=settings.s3_bucket).get("Contents", []):
        client.delete_object(Bucket=settings.s3_bucket, Key=file["Key"])
    return client


@pytest.fixture
async def redis() -> AsyncIterator[Redis]:
    """An empty Redis: no jobs, and nobody has used up a limit."""
    client = Redis.from_url(str(Settings().redis_url))
    await client.flushdb()
    yield client
    await client.aclose()


@pytest.fixture
async def api(
    owner: AsyncEngine, bucket: Any, redis: Redis, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[httpx.AsyncClient]:
    """The real app with its real start and stop, called without a network."""
    monkeypatch.setenv("DATABASE_URL", APP_URL)
    transport = httpx.ASGITransport(app, raise_app_exceptions=False)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="https://test/api/v1") as client,
    ):
        yield client


def from_ip(ip: str) -> httpx.AsyncClient:
    """Someone else, somewhere else, with an own cookie jar. Needs the "api" fixture."""
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app, client=(ip, 1), raise_app_exceptions=False),
        base_url="https://test/api/v1",
    )


async def log_in(client: httpx.AsyncClient, restaurant: str, email: str, role: Role) -> None:
    """Makes a new user and logs in as this user."""
    password = await add_user(OWNER_URL, restaurant, email, role)
    answer = await client.post("/auth/login", json={"email": email, "password": password})
    assert answer.status_code == 200


def error_code(response: httpx.Response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


@dataclass
class RestaurantForTest:
    id: UUID
    device_id: UUID
    feedback_id: UUID


@pytest.fixture
async def two_restaurants(owner: AsyncEngine) -> tuple[RestaurantForTest, RestaurantForTest]:
    """Each one has a tablet, a feedback with its words, a vector, a report and a question."""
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
                "INSERT INTO embeddings (observation_id, restaurant_id, model, embedding)"
                " SELECT id, restaurant_id, 'fake', array_fill(1, ARRAY[768])::vector"
                " FROM observations WHERE restaurant_id = :restaurant",
                "INSERT INTO ai_usage (restaurant_id, step, provider, model, cost_inr,"
                " latency_ms, ok) VALUES (:restaurant, 'extract', 'fake', 'fake', 0.05, 10, true)",
                "INSERT INTO reports (restaurant_id, period_start, period_end, facts, words_status)"
                " VALUES (:restaurant, '2026-12-14', '2026-12-20', '{}', 'too_few')",
                "INSERT INTO assistant_logs (restaurant_id, conversation_id, question, outcome,"
                " feedback_ids) VALUES (:restaurant, :submission, 'why?', 'no_feedback', '{}')",
            ):
                await connection.execute(text(statement), values)
    return first, second


@pytest.fixture
async def boss(api: httpx.AsyncClient) -> httpx.AsyncClient:
    """The API client, logged in as the owner of "My Cafe"."""
    await log_in(api, "My Cafe", "owner@example.com", "owner")
    return api
