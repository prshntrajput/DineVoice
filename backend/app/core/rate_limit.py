"""Only this many in this much time. Redis counts, so all API servers share the same numbers."""

import math
import time

from limits import parse
from limits.aio.storage import RedisStorage
from limits.aio.strategies import SlidingWindowCounterRateLimiter
from limits.errors import StorageError
from pydantic import RedisDsn
from redis.asyncio import ConnectionPool

from app.core.errors import TemporaryProviderError, TooManyRequests

MAX_WAIT_SECONDS = 1


class RateLimiter:
    def __init__(self, redis_url: RedisDsn) -> None:
        self._connections = ConnectionPool.from_url(
            str(redis_url), socket_timeout=MAX_WAIT_SECONDS, socket_connect_timeout=MAX_WAIT_SECONDS
        )
        storage = RedisStorage(
            f"async+{redis_url}",
            implementation="redispy",
            wrap_exceptions=True,
            connection_pool=self._connections,  # type: ignore[arg-type]  # allowed, says the docs
        )
        self._limiter = SlidingWindowCounterRateLimiter(storage)

    async def count(self, limit: str, *counter: str) -> None:
        """Counts one request, for example count("5/minute", "login", ip).

        Raises an error if it was one too many, and also if Redis is down. A route that must work
        without Redis has to catch the second one.
        """
        rule = parse(limit)
        try:
            if await self._limiter.hit(rule, *counter):
                return
            free_again = (await self._limiter.get_window_stats(rule, *counter)).reset_time
        except StorageError as error:
            raise TemporaryProviderError("limits_unavailable") from error
        raise TooManyRequests("rate_limited", max(1, math.ceil(free_again - time.time())))

    async def close(self) -> None:
        await self._connections.aclose()
