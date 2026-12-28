"""Shared test setup. pytest loads this file by itself."""

import asyncio
from collections.abc import Iterator

import pytest

from app.core.config import Settings, get_settings


@pytest.fixture(autouse=True)
def clean_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Give each test fake settings, so tests never depend on your own .env file."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:secret-pw@localhost:5432/test")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setenv("S3_URL", "http://localhost:8333")
    monkeypatch.setenv("S3_ACCESS_KEY", "dev-access-key")
    monkeypatch.setenv("S3_SECRET_KEY", "dev-secret-key")
    monkeypatch.setenv("S3_BUCKET", "dinevoice-test")
    monkeypatch.setenv("SARVAM_API_KEY", "secret-key")
    monkeypatch.setenv("GEMINI_API_KEY", "secret-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def anyio_backend() -> str:
    """Lets pytest run "async def" tests (they are marked with pytest.mark.anyio)."""
    return "asyncio"


@pytest.fixture
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Write down each wait between two tries and skip it, so the tests stay fast."""
    seconds: list[float] = []
    real_sleep = asyncio.sleep

    async def fake_sleep(delay: float) -> None:
        seconds.append(delay)
        await real_sleep(0)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    return seconds
