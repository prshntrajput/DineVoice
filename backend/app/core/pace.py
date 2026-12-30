"""How fast we may call an outside service. Redis counts, so all workers share one speed.

Without this, ten busy workers would each think that they are alone, and the service would refuse
most of their calls.
"""

import asyncio
import logging
import random
import time
from typing import Protocol

from app.core.errors import OwnLimitReached, TemporaryProviderError
from app.core.rate_limit import RateLimiter

logger = logging.getLogger(__name__)

LONGEST_WAIT = 60.0
LOOK_AGAIN = 1.0


class Pace(Protocol):
    async def wait_turn(self, calls: int = 1) -> None:
        """Comes back when the next call is allowed."""
        ...


class NoPace:
    """For tests and for commands that call the AI one by one."""

    async def wait_turn(self, calls: int = 1) -> None:
        pass


class SharedPace:
    def __init__(
        self,
        limiter: RateLimiter,
        service: str,
        per_minute: int,
        longest_wait: float = LONGEST_WAIT,
    ) -> None:
        self._limiter = limiter
        self._service = service
        self._limit = f"{per_minute}/minute"
        self._longest_wait = longest_wait

    async def wait_turn(self, calls: int = 1) -> None:
        give_up_at = time.monotonic() + self._longest_wait
        while not await self._is_free(calls):
            if time.monotonic() >= give_up_at:
                raise OwnLimitReached("ai_busy", retry_after=LONGEST_WAIT)
            # Not all at the same moment, or they would all ask Redis together again and again.
            await asyncio.sleep(random.uniform(0.5, 1.5) * LOOK_AGAIN)  # noqa: S311

    async def _is_free(self, calls: int) -> bool:
        try:
            return await self._limiter.try_to_take(self._limit, calls, "outgoing", self._service)
        except TemporaryProviderError:
            # The service has its own limit too, so without Redis we simply try.
            logger.warning("Redis is down, so nobody counts our calls to %s", self._service)
            return True
