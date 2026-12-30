"""The monitor with a real Postgres and Redis, and with the rights that it really has."""

import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from decimal import Decimal

import httpx
import pytest
from pydantic import PostgresDsn, RedisDsn
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import Settings
from app.core.db import create_engine
from app.core.heartbeat import BACKUP, SWEEP, Heartbeat
from app.main import app
from app.modules.monitoring.alarms import Alarms
from app.modules.monitoring.checks import Problem
from app.modules.monitoring.service import Monitor
from tests.integration.conftest import SWEEPER_URL, RestaurantForTest

pytestmark = pytest.mark.anyio

Two = tuple[RestaurantForTest, RestaurantForTest]


@dataclass
class SeenProblems(Alarms):
    """Stands in for the alarms, and only writes down what the monitor found."""

    problems: list[Problem] = field(default_factory=list)
    saw_everything: bool = True

    async def update(self, problems: list[Problem], saw_everything: bool = True) -> None:
        self.problems, self.saw_everything = problems, saw_everything


class Tower:
    def __init__(self, engine: AsyncEngine, redis: Redis, redis_url: str) -> None:
        self.redis = redis
        self.heartbeat = Heartbeat(RedisDsn(redis_url))
        self.seen = SeenProblems()
        self.minutes = 0
        self.monitor = Monitor(
            engine, self.heartbeat, self.seen, Decimal(200), clock=lambda: self.minutes * 60
        )

    def watch_backups(self, engine: AsyncEngine) -> None:
        self.monitor = Monitor(
            engine,
            self.heartbeat,
            self.seen,
            Decimal(200),
            expects_backups=True,
            clock=lambda: self.minutes * 60,
        )

    async def look(self) -> dict[str, str]:
        await self.monitor.look()
        return {problem.name: problem.text for problem in self.seen.problems}


@pytest.fixture
async def monitor_engine(owner: AsyncEngine) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(PostgresDsn(SWEEPER_URL), pool_size=1)
    yield engine
    await engine.dispose()


@pytest.fixture
async def tower(monitor_engine: AsyncEngine, redis: Redis) -> AsyncIterator[Tower]:
    tower = Tower(monitor_engine, redis, str(Settings().redis_url))
    await tower.heartbeat.beat(SWEEP)
    yield tower
    await tower.heartbeat.close()


async def add(owner: AsyncEngine, cafe: RestaurantForTest, count: int = 1, **values: str) -> None:
    """New feedback. The values are SQL, for example ready_at="now() - interval '1 hour'"."""
    columns = "".join(f", {name}" for name in values)
    row = "".join(f", {value}" for value in values.values())
    async with owner.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO feedback (restaurant_id, device_id, client_submission_id,"  # noqa: S608
                f" consent_version{columns}) SELECT :r, :d, gen_random_uuid(), 'v1'{row}"
                " FROM generate_series(1, :count)"
            ),
            {"r": cafe.id, "d": cafe.device_id, "count": count},
        )


async def add_ai_calls(
    owner: AsyncEngine,
    cafe: RestaurantForTest,
    count: int,
    ok: bool = True,
    rupees: float = 0,
    at: str = "now()",
) -> None:
    async with owner.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO ai_usage (restaurant_id, step, provider, model, cost_inr,"  # noqa: S608
                " latency_ms, ok, created_at) SELECT :r, 'transcription', 'sarvam', 'saaras:v4',"
                f" :rupees, 100, :ok, {at} FROM generate_series(1, :count)"
            ),
            {"r": cafe.id, "rupees": rupees, "ok": ok, "count": count},
        )


def ago(minutes: float) -> str:
    return f"now() - interval '{minutes} minutes'"


async def test_a_normal_day_is_quiet(
    tower: Tower, owner: AsyncEngine, two_restaurants: Two
) -> None:
    cafe = two_restaurants[0]
    await add(owner, cafe, 30, status="'done'", ready_at=ago(20.2), finished_at=ago(20))
    await add(owner, cafe, 2, status="'failed'", finished_at=ago(20))
    await add(owner, cafe, 4, status="'needs_review'", ready_at=ago(20.2), finished_at=ago(20))
    await add(owner, cafe, 1, ready_at=ago(9))  # waits, but not for long
    await add_ai_calls(owner, cafe, 5, ok=False)
    await add_ai_calls(owner, cafe, 5, rupees=30)
    assert await tower.look() == {}
    assert tower.seen.saw_everything


async def test_recordings_wait_too_long(
    tower: Tower, owner: AsyncEngine, two_restaurants: Two
) -> None:
    first, second = two_restaurants
    await add(owner, first, 2, ready_at=ago(25.5))
    await add(owner, second, 1, ready_at=ago(11))
    # These wait for a good reason: Sarvam was down, and the limit of the day is reached.
    await add(owner, first, 5, ready_at="now() + interval '1 hour'", created_at=ago(300))
    (problem,) = (await tower.look()).items()
    assert problem == (
        "queue_too_long",
        "3 recordings wait too long, the first one for 25 minutes. Is the worker running?",
    )


@pytest.mark.parametrize(
    ("status", "problem", "bad", "good"),
    [
        ("failed", "many_failed", 3, 50),
        ("needs_review", "many_need_review", 5, 28),
    ],
)
async def test_too_many_go_wrong(
    tower: Tower,
    owner: AsyncEngine,
    two_restaurants: Two,
    status: str,
    problem: str,
    bad: int,
    good: int,
) -> None:
    cafe = two_restaurants[0]
    await add(owner, cafe, good, status="'done'", ready_at=ago(30), finished_at=ago(30))
    await add(owner, cafe, bad - 1, status=f"'{status}'", ready_at=ago(30), finished_at=ago(30))
    assert await tower.look() == {}
    await add(owner, cafe, 1, status=f"'{status}'", ready_at=ago(30), finished_at=ago(30))
    assert f"{bad} of {bad + good}" in (await tower.look())[problem]


async def test_what_is_long_ago_is_no_problem_today(
    tower: Tower, owner: AsyncEngine, two_restaurants: Two
) -> None:
    cafe = two_restaurants[0]
    old = {"ready_at": ago(3000), "finished_at": ago(1500)}
    for status in ("failed", "needs_review", "done"):
        await add(owner, cafe, 20, status=f"'{status}'", error_code="'stt_auth'", **old)
    await add_ai_calls(owner, cafe, 20, ok=False, rupees=100, at=ago(1500))
    assert await tower.look() == {}


async def test_the_slowest_ones_count(
    tower: Tower, owner: AsyncEngine, two_restaurants: Two
) -> None:
    cafe = two_restaurants[0]
    await add(owner, cafe, 90, status="'done'", ready_at=ago(5.1), finished_at=ago(5))
    await add(owner, cafe, 4, status="'done'", ready_at=ago(7), finished_at=ago(5))
    assert await tower.look() == {}  # 4 of 94 are slow
    await add(owner, cafe, 6, status="'done'", ready_at=ago(7), finished_at=ago(5))
    assert "120 seconds" in (await tower.look())["slow"]


async def test_somebody_has_to_repair_the_key(
    tower: Tower, owner: AsyncEngine, two_restaurants: Two
) -> None:
    await add(owner, two_restaurants[0], error_code="'stt_no_credits'")
    await add(
        owner, two_restaurants[1], status="'failed'", error_code="'llm_auth'", finished_at=ago(5)
    )
    problems = await tower.look()
    assert set(problems) == {"stt_no_credits", "llm_auth"}
    assert "GEMINI_API_KEY" in problems["llm_auth"]


async def test_sarvam_is_down(tower: Tower, owner: AsyncEngine, two_restaurants: Two) -> None:
    cafe = two_restaurants[0]
    await add_ai_calls(owner, cafe, 3)
    await add_ai_calls(owner, cafe, 3, ok=False)
    assert await tower.look() == {}
    await add_ai_calls(owner, cafe, 1, ok=False)
    assert "4 of the last 7 calls to sarvam failed" in (await tower.look())["ai_down:sarvam"]


async def test_the_money_of_one_restaurant(
    tower: Tower, owner: AsyncEngine, two_restaurants: Two
) -> None:
    """80% of 200 rupees is 160. The other restaurant has its own money."""
    first, second = two_restaurants
    midnight = "date_trunc('day', now(), 'Asia/Kolkata')"
    await add_ai_calls(owner, first, 1, rupees=300, at=f"{midnight} - interval '1 second'")
    await add_ai_calls(owner, first, 1, rupees=155, at=midnight)
    await add_ai_calls(owner, second, 1, rupees=100, at=midnight)
    assert await tower.look() == {}
    await add_ai_calls(owner, first, 1, rupees=10, at=midnight)
    assert await tower.look() == {
        f"cost:{first.id}": f"Restaurant {first.id} has used 165 of 200 rupees today."
    }


async def test_the_worker_was_stopped(tower: Tower) -> None:
    await tower.redis.delete("heartbeat:sweep")
    assert await tower.look() == {}  # everything has just started
    tower.minutes = 5
    assert set(await tower.look()) == {"worker_stopped"}
    await tower.heartbeat.beat(SWEEP)
    assert await tower.look() == {}
    assert 0 < await tower.redis.ttl("heartbeat:sweep") <= 300


async def test_no_new_copy_of_the_database(monitor_engine: AsyncEngine, tower: Tower) -> None:
    tower.minutes = 24 * 60
    assert await tower.look() == {}  # at home nobody makes copies, and that is fine
    tower.watch_backups(monitor_engine)
    assert await tower.look() == {}  # it has just started
    tower.minutes += 180
    assert set(await tower.look()) == {"no_backup"}
    await tower.heartbeat.beat(BACKUP)
    assert await tower.look() == {}


async def test_redis_or_postgres_is_down(
    monitor_engine: AsyncEngine, redis: Redis, owner: AsyncEngine
) -> None:
    tower = Tower(monitor_engine, redis, "redis://localhost:1/0")
    assert set(await tower.look()) == {"redis_down"}

    nowhere = create_engine(PostgresDsn(re.sub(r":5432", ":1", SWEEPER_URL)), pool_size=1)
    tower = Tower(nowhere, redis, str(Settings().redis_url))
    assert set(await tower.look()) == {"database_down"}
    assert not tower.seen.saw_everything


@pytest.mark.parametrize(
    "query",
    [
        "SELECT name FROM restaurants",
        "SELECT stt_keyterms FROM restaurants",
        "SELECT * FROM ai_usage",
        "UPDATE restaurants SET timezone = 'UTC'",
        "UPDATE ai_usage SET cost_inr = 0",
        "DELETE FROM feedback",
    ],
)
async def test_the_monitor_can_not_see_or_change_more(
    monitor_engine: AsyncEngine, two_restaurants: Two, query: str
) -> None:
    with pytest.raises(DBAPIError, match="permission denied"):
        async with monitor_engine.begin() as connection:
            await connection.execute(text(query))


# ---------- the health check ----------


async def test_ready(api: httpx.AsyncClient) -> None:
    answer = await api.get("/health/ready")
    assert (answer.status_code, answer.json()) == (200, {"database": True, "redis": True})


async def test_without_redis_we_still_take_recordings(api: httpx.AsyncClient) -> None:
    working = app.state.heartbeat
    app.state.heartbeat = Heartbeat(RedisDsn("redis://localhost:1/0"))
    answer = await api.get("/health/ready")
    app.state.heartbeat = working
    assert (answer.status_code, answer.json()) == (200, {"database": True, "redis": False})


async def test_without_postgres_we_can_not(api: httpx.AsyncClient) -> None:
    from app.core.db import Database

    working = app.state.database
    url = str(Settings().database_url).replace(":5432", ":1")
    app.state.database = Database(create_engine(PostgresDsn(url), pool_size=1))
    answer = await api.get("/health/ready")
    app.state.database = working
    assert (answer.status_code, answer.json()) == (503, {"database": False, "redis": True})
