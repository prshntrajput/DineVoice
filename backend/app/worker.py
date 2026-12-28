"""Takes jobs from the queue and does the slow work. scheduler.py adds the timed jobs.

uv run taskiq worker app.worker:broker --workers 1 --max-async-tasks 10
"""

from typing import Annotated
from uuid import UUID

from taskiq import TaskiqDepends, TaskiqEvents, TaskiqState

import app.tables  # noqa: F401 - SQLAlchemy must know all tables before the first query
from app.core.config import get_settings
from app.core.db import Database, create_engine
from app.core.queue import PROCESS_FEEDBACK, RedisJobQueue, create_broker
from app.modules.pipeline.sweeper import Sweeper
from app.services import create_pipeline

broker = create_broker(get_settings())


@broker.on_event(TaskiqEvents.WORKER_STARTUP)
async def start(state: TaskiqState) -> None:
    settings = get_settings()
    if settings.sweeper_database_url is None:
        raise RuntimeError("Set SWEEPER_DATABASE_URL first. See .env.example")
    state.engine = create_engine(settings.database_url)
    state.sweeper_engine = create_engine(settings.sweeper_database_url, pool_size=1)
    state.pipeline = create_pipeline(settings, Database(state.engine))
    state.sweeper = Sweeper(state.sweeper_engine, RedisJobQueue(broker))


@broker.on_event(TaskiqEvents.WORKER_SHUTDOWN)
async def stop(state: TaskiqState) -> None:
    await state.engine.dispose()
    await state.sweeper_engine.dispose()


@broker.task(PROCESS_FEEDBACK)
async def process_feedback(
    restaurant_id: UUID, feedback_id: UUID, state: Annotated[TaskiqState, TaskiqDepends()]
) -> None:
    await state.pipeline.process(restaurant_id, feedback_id)


@broker.task("sweep", schedule=[{"cron": "* * * * *"}])
async def sweep(state: Annotated[TaskiqState, TaskiqDepends()]) -> None:
    """Every minute. Two sweeps at the same time are fine."""
    await state.sweeper.sweep()
