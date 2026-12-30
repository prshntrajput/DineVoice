"""Do the two things answer that we can't work without? Asked every few seconds by Docker."""

import asyncio
from collections.abc import Awaitable

from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.db import Database
from app.core.heartbeat import SWEEP, Heartbeat

MAX_WAIT_SECONDS = 2


async def answers(question: Awaitable[object]) -> bool:
    try:
        async with asyncio.timeout(MAX_WAIT_SECONDS):
            await question
    except (OSError, TimeoutError, SQLAlchemyError, RedisError):
        return False
    return True


async def database_answers(database: Database) -> bool:
    async def ask() -> None:
        async with database.before_restaurant_is_known() as session:
            await session.execute(text("SELECT 1"))

    return await answers(ask())


async def redis_answers(heartbeat: Heartbeat) -> bool:
    return await answers(heartbeat.is_there(SWEEP))
