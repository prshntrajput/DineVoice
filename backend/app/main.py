"""Starts the FastAPI app."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from app.core.config import get_settings


class HealthStatus(BaseModel):
    status: str


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Read settings now, so a missing one stops the app at start and not at the first request.
    get_settings()
    yield


app = FastAPI(title="DineVoice API", lifespan=lifespan)
api = APIRouter(prefix="/api/v1")


@api.get("/health/live")
async def live() -> HealthStatus:
    """The process runs. It checks nothing else, on purpose."""
    return HealthStatus(status="ok")


app.include_router(api)
