"""The job queue in Redis. It only carries IDs, the data stays in Postgres.

Redis may lose jobs. Then the row still says "queued" in Postgres, and it is found again there.
"""

import asyncio
import logging
from collections.abc import AsyncGenerator
from typing import cast
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError
from taskiq import TaskiqMessage, TaskiqMiddleware, TaskiqResult
from taskiq.exceptions import TaskiqError
from taskiq.kicker import AsyncKicker
from taskiq_redis import ListQueueBroker

from app.core.config import Settings
from app.core.errors import TemporaryProviderError
from app.core.logs import from_log_context, start_log_context

QUEUE_NAME = "dinevoice"
PROCESS_FEEDBACK = "process_feedback"
MAKE_REPORT = "make_report"
MAKE_VECTORS = "make_vectors"
MAX_WAIT_SECONDS = 2
# One question to Redis, "is there a job?", must end before the connection times out.
LISTEN_SECONDS = 3
SOCKET_SECONDS = 5

logger = logging.getLogger(__name__)


class SteadyBroker(ListQueueBroker):
    """Listens for jobs without ever giving up.

    The package waits for a job with no limit, but a Redis connection times out after some
    seconds. That error ended the worker process, and all jobs it was working on ended too.
    """

    async def listen(self) -> AsyncGenerator[bytes]:
        while True:
            try:
                async with Redis(connection_pool=self.connection_pool) as redis:
                    found = await redis.brpop([self.queue_name], timeout=LISTEN_SECONDS)
            except (RedisConnectionError, RedisTimeoutError) as error:
                logger.warning("redis_is_down", extra={"error": type(error).__name__})
                await asyncio.sleep(1)
                continue
            if found:
                yield cast(bytes, found[1])


class LogJobs(TaskiqMiddleware):
    """The number of the request travels with the job. So the logs of the API and of the worker
    fit together, and we can follow one recording from the tablet to its points."""

    def pre_send(self, message: TaskiqMessage) -> TaskiqMessage:
        request_id = from_log_context("request_id")
        if request_id:
            message.labels["request_id"] = request_id
        return message

    def pre_execute(self, message: TaskiqMessage) -> TaskiqMessage:
        ids = dict(zip(("restaurant_id", "feedback_id"), message.args, strict=False))
        # A timed job has no request, so its own number is used.
        request_id = message.labels.get("request_id", message.task_id)
        start_log_context(request_id=request_id, **ids)
        return message

    def post_execute(self, message: TaskiqMessage, result: TaskiqResult[object]) -> None:
        logger.log(
            logging.ERROR if result.is_err else logging.INFO,
            "job",
            extra={
                "job": message.task_name,
                "worked": not result.is_err,
                "duration_ms": round(result.execution_time * 1000),
            },
        )


def create_broker(settings: Settings) -> SteadyBroker:
    broker = SteadyBroker(
        str(settings.redis_url),
        queue_name=QUEUE_NAME,
        socket_connect_timeout=MAX_WAIT_SECONDS,
        socket_timeout=SOCKET_SECONDS,
    )
    broker.add_middlewares(LogJobs())
    return broker


class RedisJobQueue:
    def __init__(self, broker: ListQueueBroker) -> None:
        self._broker = broker

    async def add_feedback(self, restaurant_id: UUID, feedback_id: UUID) -> None:
        await self._add(PROCESS_FEEDBACK, restaurant_id, feedback_id)

    async def add_report(self, restaurant_id: UUID) -> None:
        await self._add(MAKE_REPORT, restaurant_id)

    async def add_missing_vectors(self, restaurant_id: UUID) -> None:
        await self._add(MAKE_VECTORS, restaurant_id)

    async def _add(self, name: str, *ids: UUID) -> None:
        # We send the job by its name. So the API does not load the worker and its AI packages.
        job: AsyncKicker[..., None] = AsyncKicker(name, self._broker, labels={})
        try:
            # A customer is waiting, so a slow Redis must not hold us up.
            async with asyncio.timeout(MAX_WAIT_SECONDS):
                await job.kiq(*map(str, ids))
        except (TaskiqError, TimeoutError) as error:
            raise TemporaryProviderError("queue_unavailable") from error
