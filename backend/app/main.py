"""Starts the FastAPI app."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from pydantic import BaseModel

from app.core.api import set_up_api
from app.core.config import get_settings
from app.core.db import Database, create_engine
from app.core.health import database_answers, redis_answers
from app.core.heartbeat import Heartbeat
from app.core.logs import set_up_logs
from app.core.queue import RedisJobQueue, create_broker
from app.core.rate_limit import RateLimiter
from app.dependencies import check_origin
from app.modules.analytics.router import router as analytics_router
from app.modules.assistant.router import router as assistant_router
from app.modules.auth.managers import ManagerService
from app.modules.auth.passwords import Passwords
from app.modules.auth.router import managers_router
from app.modules.auth.router import router as auth_router
from app.modules.auth.service import AuthService
from app.modules.devices.router import router as devices_router
from app.modules.devices.service import DeviceService
from app.modules.feedback.reading import FeedbackReader
from app.modules.feedback.removal import FeedbackRemover
from app.modules.feedback.review import ReviewService
from app.modules.feedback.router import router as feedback_router
from app.modules.feedback.service import FeedbackService
from app.modules.reports.router import router as reports_router
from app.modules.restaurants.router import router as restaurant_router
from app.modules.usage.budget import DailyBudget
from app.modules.usage.router import router as usage_router
from app.providers.s3_storage import S3Storage, create_s3_client
from app.services import create_assistant


class HealthStatus(BaseModel):
    status: str


class Readiness(BaseModel):
    database: bool
    redis: bool


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Before "yield" runs once at the start, after "yield" runs once at the end."""
    # Read settings now, so a missing one stops the app at start and not at the first request.
    settings = get_settings()
    engine = create_engine(settings.database_url)
    database = Database(engine)
    storage = S3Storage(create_s3_client(settings), settings.s3_bucket)
    broker = create_broker(settings)
    jobs = RedisJobQueue(broker)
    limiter = RateLimiter(settings.redis_url)
    passwords = Passwords()
    app.state.auth = AuthService(database, limiter, passwords)
    app.state.managers = ManagerService(database, passwords)
    app.state.devices = DeviceService(database, limiter)
    app.state.database = database
    app.state.heartbeat = Heartbeat(settings.redis_url)
    app.state.limiter = limiter
    app.state.budget = DailyBudget(database, settings.max_rupees_per_day)
    app.state.reader = FeedbackReader(database, storage)
    app.state.feedback = FeedbackService(database, storage, jobs)
    app.state.remover = FeedbackRemover(database, storage)
    app.state.reviews = ReviewService(database, jobs)
    app.state.assistant = create_assistant(settings, database, limiter)
    yield
    await limiter.close()
    await app.state.heartbeat.close()
    await broker.shutdown()
    await engine.dispose()


set_up_logs()
app = FastAPI(title="DineVoice API", lifespan=lifespan)
set_up_api(app)
# The check is here and not at each route, so a new route can't forget it.
api = APIRouter(prefix="/api/v1", dependencies=[Depends(check_origin)])


@api.get("/health/live")
async def live() -> HealthStatus:
    """The process runs. It checks nothing else, on purpose."""
    return HealthStatus(status="ok")


@api.get("/health/ready", responses={503: {"model": Readiness}})
async def ready(request: Request, response: Response) -> Readiness:
    """Can we take a recording? Without Redis we can, because it is saved in Postgres and S3.
    Sarvam and Gemini are not asked. If they are down, a recording simply waits."""
    database, redis = await asyncio.gather(
        database_answers(request.app.state.database), redis_answers(request.app.state.heartbeat)
    )
    if not database:
        response.status_code = 503
    return Readiness(database=database, redis=redis)


api.include_router(auth_router)
api.include_router(managers_router)
api.include_router(devices_router)
api.include_router(feedback_router)
api.include_router(restaurant_router)
api.include_router(analytics_router)
api.include_router(reports_router)
api.include_router(assistant_router)
api.include_router(usage_router)
app.include_router(api)
