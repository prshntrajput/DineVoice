"""Starts the FastAPI app."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from app.core.api import set_up_api
from app.core.config import get_settings
from app.core.db import Database, create_engine
from app.core.queue import RedisJobQueue, create_broker
from app.modules.auth.service import AuthService
from app.modules.devices.service import DeviceService
from app.modules.feedback.review import ReviewService
from app.modules.feedback.router import router as feedback_router
from app.modules.feedback.service import FeedbackService
from app.providers.s3_storage import S3Storage, create_s3_client


class HealthStatus(BaseModel):
    status: str


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Before "yield" runs once at the start, after "yield" runs once at the end."""
    # Read settings now, so a missing one stops the app at start and not at the first request.
    settings = get_settings()
    engine = create_engine(settings.database_url)
    database = Database(engine)
    storage = S3Storage(create_s3_client(settings), settings.s3_bucket)
    app.state.devices = DeviceService(database)
    broker = create_broker(settings)
    jobs = RedisJobQueue(broker)
    app.state.auth = AuthService(database)
    app.state.feedback = FeedbackService(database, storage, jobs)
    app.state.reviews = ReviewService(database, jobs)
    yield
    await broker.shutdown()
    await engine.dispose()


app = FastAPI(title="DineVoice API", lifespan=lifespan)
set_up_api(app)
api = APIRouter(prefix="/api/v1")


@api.get("/health/live")
async def live() -> HealthStatus:
    """The process runs. It checks nothing else, on purpose."""
    return HealthStatus(status="ok")


api.include_router(feedback_router)
app.include_router(api)
