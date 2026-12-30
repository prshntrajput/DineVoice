"""Shared test setup. pytest loads this file by itself."""

import asyncio
import io
import json
import logging
import os
from collections.abc import Iterator
from typing import Any

import pytest

from app.core.config import Settings, get_settings
from app.core.logs import JsonLines

# Each number has its own database, bucket and Redis. So parts of the tests can run side by side:
# TEST_SLOT=1 uv run pytest tests/unit & TEST_SLOT=2 uv run pytest tests/integration
SLOT = int(os.environ.get("TEST_SLOT", "0"))


@pytest.fixture(autouse=True)
def clean_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Give each test fake settings, so tests never depend on your own .env file."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:secret-pw@localhost:5432/test")
    monkeypatch.setenv("REDIS_URL", f"redis://localhost:6379/{15 - SLOT}")
    monkeypatch.setenv("S3_URL", "http://localhost:8333")
    monkeypatch.setenv("S3_ACCESS_KEY", "dev-access-key")
    monkeypatch.setenv("S3_SECRET_KEY", "dev-secret-key")
    monkeypatch.setenv("S3_BUCKET", f"dinevoice-test-{SLOT}")
    monkeypatch.setenv("SARVAM_API_KEY", "secret-key")
    monkeypatch.setenv("GEMINI_API_KEY", "secret-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def anyio_backend() -> str:
    """Lets pytest run "async def" tests (they are marked with pytest.mark.anyio)."""
    return "asyncio"


class Logs:
    """What the program writes into its logs, exactly as in production."""

    def __init__(self) -> None:
        self.stream = io.StringIO()

    @property
    def text(self) -> str:
        return self.stream.getvalue()

    def of(self, event: str) -> list[dict[str, Any]]:
        lines = [json.loads(line) for line in self.text.splitlines()]
        return [line for line in lines if line["event"] == event]


@pytest.fixture
def logs() -> Iterator[Logs]:
    """All packages at their most talkative level. So "this is not in the logs" means a lot."""
    logs = Logs()
    handler = logging.StreamHandler(logs.stream)
    handler.setFormatter(JsonLines())
    root = logging.getLogger()
    level_before = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    yield logs
    root.setLevel(level_before)
    root.removeHandler(handler)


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
