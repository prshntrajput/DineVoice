"""Signs of life in Redis. When a program stops, its sign goes away by itself."""

from dataclasses import dataclass

from pydantic import RedisDsn
from redis.asyncio import Redis

MAX_WAIT_SECONDS = 2


@dataclass(frozen=True)
class Sign:
    key: str
    lasts_seconds: int


# The sweep comes every minute, so four of them can be missing before we worry.
SWEEP = Sign("heartbeat:sweep", 5 * 60)
# It means: there is a copy of the database, and it is not older than a day.
BACKUP = Sign("heartbeat:backup", 3 * 60 * 60)


class Heartbeat:
    def __init__(self, redis_url: RedisDsn) -> None:
        self._redis = Redis.from_url(
            str(redis_url), socket_timeout=MAX_WAIT_SECONDS, socket_connect_timeout=MAX_WAIT_SECONDS
        )

    async def beat(self, sign: Sign) -> None:
        await self._redis.set(sign.key, "alive", ex=sign.lasts_seconds)

    async def is_there(self, sign: Sign) -> bool:
        """Raises an error if Redis itself does not answer."""
        return bool(await self._redis.exists(sign.key))

    async def close(self) -> None:
        await self._redis.aclose()
