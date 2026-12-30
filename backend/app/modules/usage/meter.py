"""Writes down the cost and time of every AI call. It never sees the customer's words."""

import asyncio
import json
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal, Protocol
from uuid import UUID

from sqlalchemy import insert

from app.core.db import Database
from app.modules.usage.models import AiUsage
from app.modules.usage.prices import find_price

# Each kind of work that costs money. The page with the costs needs a name for each one.
Step = Literal[
    "transcription",
    "extraction",
    "embedding",
    "search_question",
    "weekly_report",
    "assistant_plan",
    "assistant_answer",
]


@dataclass
class AiCall:
    step: Step
    provider: str
    model: str
    prompt_version: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    audio_seconds: float = 0.0
    cost_inr: Decimal = Decimal(0)
    latency_ms: int = 0
    ok: bool = False
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class UsageLog(Protocol):
    async def save(self, call: AiCall) -> None: ...


class UsageList:
    """Keeps the calls in memory."""

    def __init__(self) -> None:
        self.calls: list[AiCall] = []

    async def save(self, call: AiCall) -> None:
        self.calls.append(call)

    def total_rupees(self) -> Decimal:
        return sum((call.cost_inr for call in self.calls), Decimal(0))


class UsageFile(UsageList):
    """Also adds one line of JSON to a file for each call."""

    def __init__(self, path: Path) -> None:
        super().__init__()
        self._path = path

    async def save(self, call: AiCall) -> None:
        await super().save(call)
        line = json.dumps(asdict(call), default=str)
        await asyncio.to_thread(self._add_line, line)

    def _add_line(self, line: str) -> None:
        with self._path.open("a", encoding="utf-8") as file:
            file.write(line + "\n")


class UsageTable:
    """Saves the calls in the database. A weekly report belongs to no single feedback."""

    def __init__(
        self, database: Database, restaurant_id: UUID, feedback_id: UUID | None = None
    ) -> None:
        self._database = database
        self._restaurant_id = restaurant_id
        self._feedback_id = feedback_id

    async def save(self, call: AiCall) -> None:
        values = asdict(call) | {"audio_seconds": Decimal(str(round(call.audio_seconds, 2)))}
        async with self._database.for_restaurant(self._restaurant_id) as session:
            await session.execute(
                insert(AiUsage)
                .values(restaurant_id=self._restaurant_id, feedback_id=self._feedback_id, **values)
                .inline()  # no RETURNING, we don't need the new ID
            )


class UsageMeter:
    def __init__(self, log: UsageLog) -> None:
        self._log = log

    @asynccontextmanager
    async def measure(
        self, step: Step, provider: str, model: str, prompt_version: str | None = None
    ) -> AsyncIterator[AiCall]:
        """Use it around one AI call. Failed calls are saved too, with ok = False."""
        price = find_price(model)  # an unknown price must fail before we pay, not after
        call = AiCall(step, provider, model, prompt_version)
        started = time.perf_counter()
        try:
            yield call
            call.ok = True
        finally:
            call.latency_ms = round((time.perf_counter() - started) * 1000)
            call.cost_inr = price.rupees(call.input_tokens, call.output_tokens, call.audio_seconds)
            await self._log.save(call)
