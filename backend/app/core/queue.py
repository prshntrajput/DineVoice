"""The job queue in Redis. It only carries IDs, the data stays in Postgres.

Redis may lose jobs. Then the row still says "queued" in Postgres, and it is found again there.
"""

import asyncio
from uuid import UUID

from taskiq.exceptions import TaskiqError
from taskiq.kicker import AsyncKicker
from taskiq_redis import ListQueueBroker

from app.core.config import Settings
from app.core.errors import TemporaryProviderError

QUEUE_NAME = "dinevoice"
PROCESS_FEEDBACK = "process_feedback"
MAX_WAIT_SECONDS = 2


def create_broker(settings: Settings) -> ListQueueBroker:
    return ListQueueBroker(
        str(settings.redis_url), queue_name=QUEUE_NAME, socket_connect_timeout=MAX_WAIT_SECONDS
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
