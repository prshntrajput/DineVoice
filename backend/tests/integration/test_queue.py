"""The job queue with a real Redis."""

import asyncio
from typing import Any
from uuid import uuid4

import pytest
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from app.core import queue
from app.core.config import Settings
from app.core.queue import RedisJobQueue, create_broker

pytestmark = pytest.mark.anyio


async def test_an_idle_worker_keeps_listening(
    redis: Redis, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """This crashed the worker every 5 seconds. Here the same thing happens ten times faster."""
    assert queue.LISTEN_SECONDS < queue.SOCKET_SECONDS
    monkeypatch.setattr(queue, "LISTEN_SECONDS", queue.LISTEN_SECONDS / 10)
    monkeypatch.setattr(queue, "SOCKET_SECONDS", queue.SOCKET_SECONDS / 10)
    broker = create_broker(Settings())
    feedback_id = uuid4()

    async def add_a_job_after_a_quiet_time() -> None:
        await asyncio.sleep(1.2)
        await RedisJobQueue(broker).add_feedback(uuid4(), feedback_id)

    adding = asyncio.create_task(add_a_job_after_a_quiet_time())
    async with asyncio.timeout(5):
        job = await anext(broker.listen())
    await adding
    await broker.shutdown()

    assert str(feedback_id).encode() in job
    assert caplog.text == ""  # a quiet restaurant is not a problem, so no warning


@pytest.mark.parametrize("error", [RedisConnectionError("gone"), RedisTimeoutError("slow")])
async def test_the_worker_keeps_listening_when_redis_restarts(
    monkeypatch: pytest.MonkeyPatch, waits: list[float], error: Exception
) -> None:
    answers: list[Any] = [(b"q", b"job 1"), error, error, (b"q", b"job 2")]

    async def brpop(*_: object, **__: object) -> Any:
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(Redis, "brpop", brpop)
    listening = create_broker(Settings()).listen()

    assert [await anext(listening), await anext(listening)] == [b"job 1", b"job 2"]
    assert waits == [1, 1]  # a short rest, so we don't call Redis thousands of times
