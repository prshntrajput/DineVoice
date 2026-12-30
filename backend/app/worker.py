"""Takes jobs from the queue and does the slow work. scheduler.py adds the timed jobs.

uv run taskiq worker app.worker:broker --workers 1 --max-async-tasks 20
"""

from typing import Annotated
from uuid import UUID

from taskiq import TaskiqDepends, TaskiqEvents, TaskiqState

import app.tables  # noqa: F401 - SQLAlchemy must know all tables before the first query
from app.core.config import get_settings
from app.core.db import Database, create_engine
from app.core.heartbeat import SWEEP, Heartbeat
from app.core.logs import set_up_logs
from app.core.queue import (
    MAKE_REPORT,
    MAKE_VECTORS,
    PROCESS_FEEDBACK,
    RedisJobQueue,
    create_broker,
)
from app.core.rate_limit import RateLimiter
from app.modules.feedback.removal import FeedbackRemover, delete_old_audio_everywhere
from app.modules.pipeline.sweeper import Sweeper
from app.modules.reports.service import ask_for_reports
from app.modules.search.index import ask_for_missing_vectors
from app.providers.s3_storage import S3Storage, create_s3_client
from app.services import create_pipeline, create_report_maker, create_search_index

set_up_logs()
broker = create_broker(get_settings())


@broker.on_event(TaskiqEvents.WORKER_STARTUP)
async def start(state: TaskiqState) -> None:
    settings = get_settings()
    if settings.sweeper_database_url is None:
        raise RuntimeError("Set SWEEPER_DATABASE_URL first. See .env.example")
    state.engine = create_engine(settings.database_url)
    state.sweeper_engine = create_engine(settings.sweeper_database_url, pool_size=1)
    state.database = Database(state.engine)
    state.jobs = RedisJobQueue(broker)
    state.limiter = RateLimiter(settings.redis_url)
    state.pipeline = create_pipeline(settings, state.database, state.limiter)
    state.reports = create_report_maker(settings, state.database, state.limiter)
    state.search_index = create_search_index(settings, state.database, state.limiter)
    storage = S3Storage(create_s3_client(settings), settings.s3_bucket)
    state.remover = FeedbackRemover(state.database, storage)
    state.sweeper = Sweeper(state.sweeper_engine, state.jobs)
    state.heartbeat = Heartbeat(settings.redis_url)


@broker.on_event(TaskiqEvents.WORKER_SHUTDOWN)
async def stop(state: TaskiqState) -> None:
    await state.limiter.close()
    await state.heartbeat.close()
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
    # It proves that the scheduler, Redis, the worker and Postgres all work.
    await state.heartbeat.beat(SWEEP)


@broker.task(MAKE_REPORT)
async def make_report(restaurant_id: UUID, state: Annotated[TaskiqState, TaskiqDepends()]) -> None:
    await state.reports.make(restaurant_id)


@broker.task("weekly_reports", schedule=[{"cron": "0 * * * *"}])
async def weekly_reports(state: Annotated[TaskiqState, TaskiqDepends()]) -> None:
    """Every hour, because Monday morning comes at a different time in each country. If the AI or
    this job was down on Monday, the next hour does it."""
    await ask_for_reports(state.database, state.jobs)


@broker.task("old_audio", schedule=[{"cron": "20 * * * *"}])
async def old_audio(state: Annotated[TaskiqState, TaskiqDepends()]) -> None:
    """Every hour, so nothing is late when this computer was off at night."""
    await delete_old_audio_everywhere(state.database, state.remover)


@broker.task(MAKE_VECTORS)
async def make_vectors(restaurant_id: UUID, state: Annotated[TaskiqState, TaskiqDepends()]) -> None:
    await state.search_index.fill(restaurant_id)


@broker.task("missing_vectors", schedule=[{"cron": "*/10 * * * *"}])
async def missing_vectors(state: Annotated[TaskiqState, TaskiqDepends()]) -> None:
    """New feedback gets its vectors at once. This is for old feedback, for a new model, and for
    the times when Google was down."""
    await ask_for_missing_vectors(state.database, state.jobs)
