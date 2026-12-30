"""The sweeper with a real Postgres and its own database user."""

import asyncio
from collections.abc import AsyncIterator
from uuid import UUID

import pytest
from pydantic import PostgresDsn
from redis.asyncio import Redis
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine
from taskiq import TaskiqState

from app.core.config import Settings
from app.core.db import create_engine
from app.core.errors import TemporaryProviderError
from app.core.heartbeat import SWEEP, Heartbeat
from app.modules.pipeline.sweeper import Sweeper
from app.tables import Feedback
from tests.integration.conftest import SWEEPER_URL, RestaurantForTest

pytestmark = pytest.mark.anyio

Two = tuple[RestaurantForTest, RestaurantForTest]
PAST = "now() - interval '1 second'"
FUTURE = "now() + interval '1 minute'"


class FakeQueue:
    def __init__(self) -> None:
        self.jobs: list[tuple[UUID, UUID]] = []
        self.reports: list[UUID] = []
        self.is_down = False

    async def add_feedback(self, restaurant_id: UUID, feedback_id: UUID) -> None:
        if self.is_down:
            raise TemporaryProviderError("queue_unavailable")
        self.jobs.append((restaurant_id, feedback_id))

    async def add_report(self, restaurant_id: UUID) -> None:
        self.reports.append(restaurant_id)

    async def add_missing_vectors(self, restaurant_id: UUID) -> None:
        raise NotImplementedError  # the sweeper never asks for this


@pytest.fixture
def queue() -> FakeQueue:
    return FakeQueue()


@pytest.fixture
async def sweeper_engine(owner: AsyncEngine) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(PostgresDsn(SWEEPER_URL), pool_size=5)
    yield engine
    await engine.dispose()


@pytest.fixture
def sweeper(sweeper_engine: AsyncEngine, queue: FakeQueue) -> Sweeper:
    return Sweeper(sweeper_engine, queue)


async def change(owner: AsyncEngine, **values: str) -> None:
    changes = ", ".join(f"{column} = {value}" for column, value in values.items())
    async with owner.begin() as connection:
        await connection.execute(text(f"UPDATE feedback SET {changes}"))  # noqa: S608


async def test_lost_jobs_of_all_restaurants_come_back(
    sweeper: Sweeper, queue: FakeQueue, owner: AsyncEngine, two_restaurants: Two
) -> None:
    await change(owner, next_attempt_at=PAST)

    await sweeper.sweep()
    await sweeper.sweep()  # not again after one minute, only after five

    assert sorted(queue.jobs) == sorted((r.id, r.feedback_id) for r in two_restaurants)


@pytest.mark.parametrize(
    "values",
    [
        {"next_attempt_at": FUTURE},  # new, the normal job gets its chance first
        {"status": "'processing'", "locked_until": FUTURE, "next_attempt_at": PAST},
        {"status": "'done'", "next_attempt_at": PAST},
        {"status": "'needs_review'", "next_attempt_at": PAST},
        {"status": "'failed'", "next_attempt_at": PAST},
    ],
)
async def test_everything_else_is_left_alone(
    sweeper: Sweeper,
    queue: FakeQueue,
    owner: AsyncEngine,
    two_restaurants: Two,
    values: dict[str, str],
) -> None:
    await change(owner, **values)
    await sweeper.sweep()
    assert queue.jobs == []


@pytest.mark.parametrize(
    ("attempts", "old_error", "status", "error_code", "jobs"),
    [
        (1, "NULL", "queued", None, 2),
        (7, "'llm_unavailable'", "queued", None, 2),
        (8, "NULL", "failed", "too_many_attempts", 0),
        (8, "'llm_unavailable'", "failed", "llm_unavailable", 0),
    ],
)
async def test_the_job_of_a_dead_worker(
    sweeper: Sweeper,
    queue: FakeQueue,
    owner: AsyncEngine,
    two_restaurants: Two,
    attempts: int,
    old_error: str,
    status: str,
    error_code: str | None,
    jobs: int,
) -> None:
    await change(
        owner,
        status="'processing'",
        attempts=str(attempts),
        error_code=old_error,
        lock_token="gen_random_uuid()",
        locked_until=PAST,
        next_attempt_at=PAST,
    )

    await sweeper.sweep()

    assert len(queue.jobs) == jobs
    async with owner.connect() as connection:
        rows = (await connection.execute(select(Feedback))).all()
    assert {(r.status, r.error_code, r.lock_token) for r in rows} == {(status, error_code, None)}
    assert {r.finished_at is not None for r in rows} == {status == "failed"}


async def test_two_sweepers_never_take_the_same_row(
    sweeper: Sweeper, queue: FakeQueue, owner: AsyncEngine, two_restaurants: Two
) -> None:
    first = two_restaurants[0]
    async with owner.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO feedback (restaurant_id, device_id, client_submission_id,"
                " consent_version) SELECT :r, :d, gen_random_uuid(), 'v1'"
                " FROM generate_series(1, 248)"
            ),
            {"r": first.id, "d": first.device_id},
        )
    await change(owner, next_attempt_at=PAST)

    await asyncio.gather(*(sweeper.sweep() for _ in range(5)))

    assert len(queue.jobs) == len(set(queue.jobs)) == 250


async def test_two_sweepers_do_not_wait_for_each_other(
    sweeper: Sweeper, queue: FakeQueue, owner: AsyncEngine, two_restaurants: Two
) -> None:
    await change(owner, next_attempt_at=PAST)
    busy, free = two_restaurants
    async with owner.begin() as other_sweeper:
        await other_sweeper.execute(
            text("SELECT id FROM feedback WHERE id = :id FOR UPDATE"), {"id": busy.feedback_id}
        )
        async with asyncio.timeout(3):
            await sweeper.sweep()

    assert queue.jobs == [(free.id, free.feedback_id)]


async def test_redis_down_loses_nothing(
    sweeper: Sweeper, queue: FakeQueue, owner: AsyncEngine, two_restaurants: Two
) -> None:
    await change(owner, next_attempt_at=PAST)
    queue.is_down = True
    await sweeper.sweep()

    async with owner.connect() as connection:
        assert set(await connection.scalars(select(Feedback.status))) == {"queued"}

    queue.is_down = False
    await change(owner, next_attempt_at=PAST)  # five minutes later
    await sweeper.sweep()
    assert len(queue.jobs) == 2


@pytest.mark.parametrize("table", ["transcripts", "observations", "embeddings", "assistant_logs"])
async def test_the_sweeper_can_not_read_what_customers_said(
    sweeper_engine: AsyncEngine, two_restaurants: Two, table: str
) -> None:
    with pytest.raises(DBAPIError, match="permission denied"):
        async with sweeper_engine.connect() as connection:
            await connection.execute(select(func.count()).select_from(text(table)))


async def test_each_sweep_is_a_sign_of_life(sweeper: Sweeper, redis: Redis) -> None:
    from app.worker import sweep

    heartbeat = Heartbeat(Settings().redis_url)
    state = TaskiqState()
    state.sweeper, state.heartbeat = sweeper, heartbeat
    await sweep(state)
    assert await heartbeat.is_there(SWEEP)
    await heartbeat.close()


def test_the_scheduler_starts_the_timed_jobs() -> None:
    from app.scheduler import scheduler

    source = scheduler.sources[0]
    asyncio.run(source.startup())
    schedules = asyncio.run(source.get_schedules())
    assert {job.task_name: job.cron for job in schedules} == {
        "sweep": "* * * * *",
        "weekly_reports": "0 * * * *",
        "old_audio": "20 * * * *",
        "missing_vectors": "*/10 * * * *",
    }
