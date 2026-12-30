"""A sign of life in Redis. If the worker or the scheduler stops, the sign goes away by itself."""

from pydantic import RedisDsn
from redis.asyncio import Redis

KEY = "heartbeat:sweep"
# The sweep comes every minute, so four of them can be missing before we worry.
ALIVE_SECONDS = 5 * 60
MAX_WAIT_SECONDS = 2


class Heartbeat:
    def __init__(self, redis_url: RedisDsn) -> None:
        self._redis = Redis.from_url(
            str(redis_url), socket_timeout=MAX_WAIT_SECONDS, socket_connect_timeout=MAX_WAIT_SECONDS
        )

    async def beat(self) -> None:
        await self._redis.set(KEY, "alive", ex=ALIVE_SECONDS)

    async def is_there(self) -> bool:
        """Raises an error if Redis itself does not answer."""
        return bool(await self._redis.exists(KEY))

    async def close(self) -> None:
        await self._redis.aclose()
