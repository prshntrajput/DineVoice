"""Our own limits for the AI: how fast, and how much money in one day."""

import asyncio
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import RedisDsn
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.db import Database
from app.core.errors import OwnLimitReached, TemporaryProviderError
from app.core.pace import SharedPace
from app.core.rate_limit import RateLimiter
from app.main import app
from app.modules.pipeline.claims import MAX_ATTEMPTS
from app.modules.pipeline.sweeper import Sweeper
from app.modules.usage.budget import DailyBudget
from app.modules.usage.meter import AiCall, Step, UsageTable
from tests.integration.conftest import error_code, from_ip, log_in
from tests.integration.test_limits import redis_address
from tests.integration.test_pipeline import Kitchen, clip, kitchen
from tests.integration.test_sweeper import FakeQueue, sweeper_engine

__all__ = ["clip", "kitchen", "sweeper_engine"]  # fixtures of the other files

pytestmark = pytest.mark.anyio


@pytest.fixture
async def limiter(redis: Redis) -> AsyncIterator[RateLimiter]:
    limiter = RateLimiter(redis_address(redis))
    yield limiter
    await limiter.close()


async def spend(
    database: Database,
    restaurant_id: UUID,
    rupees: str,
    step: Step = "extraction",
    at: datetime | None = None,
    ok: bool = True,
) -> None:
    call = AiCall(step, "gemini", "x", cost_inr=Decimal(rupees), ok=ok)
    call.created_at = at or datetime.now(UTC)
    await UsageTable(database, restaurant_id).save(call)


# ---------- how fast ----------


async def test_all_workers_share_one_speed(limiter: RateLimiter, redis: Redis) -> None:
    other = RateLimiter(redis_address(redis))
    workers = [SharedPace(one, "llm", 10, longest_wait=0.1) for one in (limiter, other)]
    results = await asyncio.gather(
        *(worker.wait_turn() for worker in workers for _ in range(15)), return_exceptions=True
    )
    assert results.count(None) == 10
    refused = [error for error in results if error is not None]
    assert all(isinstance(e, OwnLimitReached) and e.code == "ai_busy" for e in refused)
    await SharedPace(limiter, "sarvam", 10).wait_turn()  # another service has its own speed
    await other.close()


async def test_a_worker_waits_for_its_turn(
    limiter: RateLimiter, monkeypatch: pytest.MonkeyPatch
) -> None:
    free = iter([False, False, True])

    async def try_to_take(limit: str, amount: int, *counter: str) -> bool:
        assert (limit, amount, counter) == ("80/minute", 50, ("outgoing", "embedder"))
        return next(free)

    monkeypatch.setattr(limiter, "try_to_take", try_to_take)
    monkeypatch.setattr("app.core.pace.LOOK_AGAIN", 0.01)
    await SharedPace(limiter, "embedder", 80).wait_turn(50)
    assert next(free, "all used") == "all used"


async def test_who_waits_longest_is_next(
    limiter: RateLimiter, monkeypatch: pytest.MonkeyPatch, waits: list[float]
) -> None:
    free = iter([False, True, False, False, True, True])

    async def try_to_take(*_: object) -> bool:
        return next(free)

    monkeypatch.setattr(limiter, "try_to_take", try_to_take)
    pace = SharedPace(limiter, "llm", 10)
    served = []

    async def wait_in_line(name: str) -> None:
        await pace.wait_turn()
        served.append(name)

    await asyncio.gather(*(wait_in_line(name) for name in ("first", "second", "third")))
    assert served == ["first", "second", "third"]
    assert len(waits) == 3  # one look for each "not yet", and not one for each person in the line


async def test_without_redis_we_simply_try() -> None:
    limiter = RateLimiter(RedisDsn("redis://localhost:1/0"))
    started = time.monotonic()
    await SharedPace(limiter, "llm", 10).wait_turn()
    assert time.monotonic() - started < 3


async def test_waiting_for_our_own_limit_is_not_a_failed_attempt(kitchen: Kitchen) -> None:
    kitchen.stt.error = OwnLimitReached("ai_busy", retry_after=60)
    ready_at = (await kitchen.feedback()).ready_at
    for _ in range(MAX_ATTEMPTS + 2):
        await kitchen.change(next_attempt_at="now()")
        await kitchen.process()
    waits = await kitchen.feedback()
    assert (waits.status, waits.error_code, waits.attempts) == ("queued", "ai_busy", 0)
    assert waits.ready_at == ready_at  # it is late because of us, so the monitor counts it

    kitchen.stt.error = None
    await kitchen.change(next_attempt_at="now()")
    await kitchen.process()
    done = await kitchen.feedback()
    assert (done.status, done.error_code, done.attempts) == ("done", None, 1)


# ---------- how much money ----------


async def test_a_day_ends_at_midnight_in_india(kitchen: Kitchen, database: Database) -> None:
    budget = DailyBudget(database, Decimal(10))
    evening = datetime(2026, 12, 15, 18, 29, tzinfo=UTC)  # 23:59 in India
    await spend(database, kitchen.restaurant_id, "10", at=evening)

    with pytest.raises(OwnLimitReached) as error:
        await budget.check(kitchen.restaurant_id, evening + timedelta(seconds=30))
    assert (error.value.code, error.value.retry_after) == ("daily_limit", 30)

    await budget.check(kitchen.restaurant_id, evening + timedelta(minutes=1))
    assert await budget.spent_today(kitchen.restaurant_id, evening) == 10


async def test_at_the_limit_new_feedback_waits_until_tomorrow(
    kitchen: Kitchen, database: Database, sweeper_engine: AsyncEngine
) -> None:
    await spend(database, kitchen.restaurant_id, "200")
    await kitchen.process()

    waits = await kitchen.feedback()
    assert (waits.status, waits.error_code, waits.attempts) == ("queued", "daily_limit", 0)
    assert (kitchen.stt.menus, kitchen.llm.calls) == ([], 0)  # nothing was paid
    assert waits.ready_at == waits.next_attempt_at  # this is a plan, and not late
    hours = (waits.next_attempt_at - datetime.now(UTC)) / timedelta(hours=1)
    assert 0 < hours <= 24

    queue = FakeQueue()
    await Sweeper(sweeper_engine, queue).sweep()
    assert queue.jobs == []  # not before tomorrow
    await kitchen.change(next_attempt_at="now()")
    await Sweeper(sweeper_engine, queue).sweep()
    assert queue.jobs == [(kitchen.restaurant_id, kitchen.feedback_id)]


async def test_points_of_a_manager_cost_nothing_so_they_are_saved(
    kitchen: Kitchen, database: Database
) -> None:
    await kitchen.process()
    await kitchen.change(status="'queued'")
    await spend(database, kitchen.restaurant_id, "200")
    await kitchen.process()
    assert (await kitchen.feedback()).status == "done"


async def test_a_feedback_that_always_fails_ends_after_twelve_calls(
    kitchen: Kitchen, database: Database
) -> None:
    kitchen.llm.error = TemporaryProviderError("llm_unavailable")
    await kitchen.process()  # the transcript is saved, and the first call is counted
    for _ in range(11):
        await UsageTable(database, kitchen.restaurant_id, kitchen.feedback_id).save(
            AiCall("extraction", "gemini", "x")
        )
    kitchen.llm.error = None
    await kitchen.change(next_attempt_at="now()")
    await kitchen.process()
    feedback = await kitchen.feedback()
    assert (feedback.status, kitchen.llm.calls) == ("needs_review", 1)


# ---------- what the owner sees ----------


async def restaurant_of(owner: AsyncEngine, name: str) -> UUID:
    async with owner.connect() as connection:
        found = await connection.scalar(
            text("SELECT id FROM restaurants WHERE name = :name"), {"name": name}
        )
    assert isinstance(found, UUID)
    return found


async def test_the_owner_sees_the_cost_of_this_month(
    boss: httpx.AsyncClient, database: Database, owner: AsyncEngine
) -> None:
    mine = await restaurant_of(owner, "My Cafe")
    await spend(database, mine, "0.125", "transcription")
    await spend(database, mine, "2.5", "extraction")
    await spend(database, mine, "0.5", "extraction", ok=False)
    await spend(database, mine, "99", at=datetime.now(UTC) - timedelta(days=32))
    async with from_ip("10.0.0.2") as other:
        await log_in(other, "Other Cafe", "other@example.com", "owner")
        await spend(database, await restaurant_of(owner, "Other Cafe"), "77")

    cost = (await boss.get("/usage")).json()

    assert cost["steps"] == [
        {"step": "extraction", "calls": 2, "failed": 1, "rupees": 3.0},
        {"step": "transcription", "calls": 1, "failed": 0, "rupees": 0.12},
    ]
    assert (cost["rupees"], cost["rupees_today"], cost["rupees_per_day"]) == (3.12, 3.12, 200)
    assert cost["from_day"].endswith("-01")


async def test_a_manager_sees_only_if_the_ai_still_works(
    boss: httpx.AsyncClient, database: Database, owner: AsyncEngine
) -> None:
    mine = await restaurant_of(owner, "My Cafe")
    async with from_ip("10.0.0.2") as manager:
        await log_in(manager, "My Cafe", "manager@example.com", "manager")
        assert error_code(await manager.get("/usage")) == (403, "only_owner")
        today = {"limit_reached": False, "waiting": 0}
        assert (await manager.get("/usage/today")).json() == today
        await spend(database, mine, "200")
        assert (await manager.get("/usage/today")).json() == today | {"limit_reached": True}


async def test_the_assistant_stops_at_the_limit(
    boss: httpx.AsyncClient, database: Database, owner: AsyncEngine
) -> None:
    await spend(database, await restaurant_of(owner, "My Cafe"), "200")
    question: dict[str, Any] = {"question": "why?", "conversation_id": str(uuid4())}
    answer = await boss.post("/assistant/ask", json=question)
    assert error_code(answer) == (429, "daily_limit")
    assert 0 < int(answer.headers["retry-after"]) <= 86_400
    assert app.state.budget.rupees_per_day == 200
