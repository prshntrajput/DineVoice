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
from taskiq.exceptions import TaskiqError
from taskiq.kicker import AsyncKicker
from taskiq_redis import ListQueueBroker

from app.core.config import Settings
from app.core.errors import TemporaryProviderError

QUEUE_NAME = "dinevoice"
PROCESS_FEEDBACK = "process_feedback"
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
                logger.warning("Redis is not there, trying again: %s", type(error).__name__)
                await asyncio.sleep(1)
                continue
            if found:
                yield cast(bytes, found[1])


def create_broker(settings: Settings) -> SteadyBroker:
    return SteadyBroker(
        str(settings.redis_url),
        queue_name=QUEUE_NAME,
        socket_connect_timeout=MAX_WAIT_SECONDS,
        socket_timeout=SOCKET_SECONDS,
    )


class RedisJobQueue:
    def __init__(self, broker: ListQueueBroker) -> None:
        self._broker = broker

    async def add_feedback(self, restaurant_id: UUID, feedback_id: UUID) -> None:
        # We send the job by its name. So the API does not load the worker and its AI packages.
        job: AsyncKicker[[str, str], None] = AsyncKicker(PROCESS_FEEDBACK, self._broker, labels={})
        try:
            # A customer is waiting, so a slow Redis must not hold us up.
            async with asyncio.timeout(MAX_WAIT_SECONDS):
                await job.kiq(str(restaurant_id), str(feedback_id))
        except (TaskiqError, TimeoutError) as error:
            raise TemporaryProviderError("queue_unavailable") from error
