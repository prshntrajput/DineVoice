"""The real worker, but Sarvam and Google are played by us. They only wait and then answer.

The waiting times are the middle values of my own real calls, from the ai_usage table.
"""

import asyncio
import random
from datetime import timedelta
from pathlib import Path
from typing import cast

from pydantic import BaseModel

from app import services
from app.core.config import Settings
from app.core.pace import NoPace, Pace, SharedPace
from app.core.rate_limit import RateLimiter
from app.modules.extraction.schemas import FeedbackAnalysis
from app.modules.pipeline import claims
from app.providers.interfaces import VECTOR_SIZE, LlmAnswer, Transcript, Vectors

SENTENCE = "Service अच्छी थी but coffee ठंडी थी"
ANALYSIS = FeedbackAnalysis.model_validate(
    {
        "summary": "Good service, but cold coffee.",
        "observations": [
            {
                "category": "drink_quality",
                "aspect": "coffee",
                "sentiment": "negative",
                "observation": "The coffee was cold.",
                "evidence": "coffee ठंडी थी",
            }
        ],
    }
)


async def work(pace: Pace, seconds: float) -> None:
    await pace.wait_turn()
    await asyncio.sleep(seconds * random.uniform(0.6, 1.8))  # noqa: S311


class FakeService:
    provider = "fake"

    def __init__(self, model: str, pace: Pace) -> None:
        self.model = model  # a real name, so that the price is found
        self._pace = pace

    async def transcribe(self, parts: list[Path], keyterms: list[str]) -> Transcript:
        for _ in parts:
            await work(self._pace, 1.2)
        return Transcript(text=SENTENCE, language_code="hi-IN", language_probability=0.9)

    async def ask[Shape: BaseModel](
        self, rules: str, data: str, shape: type[Shape]
    ) -> LlmAnswer[Shape]:
        await work(self._pace, 2.3)
        return LlmAnswer(cast(Shape, ANALYSIS), None, input_tokens=1000, output_tokens=100)

    async def embed_texts(self, texts: list[str]) -> Vectors:
        await work(self._pace, 1.0)
        one = [1.0] + [0.0] * (VECTOR_SIZE - 1)
        return Vectors([one for _ in texts], input_tokens=10 * len(texts))


class FakeAi:
    """Takes the place of services.Ai. The speed limit of Sarvam is the real one, because nobody
    can simply buy a higher one. Google's limit depends on what we pay."""

    def __init__(self, settings: Settings, limiter: RateLimiter | None = None) -> None:
        self._sarvam: Pace = NoPace()
        if limiter:
            self._sarvam = SharedPace(limiter, "sarvam", settings.sarvam_calls_per_minute)

    def speech_to_text(self) -> FakeService:
        return FakeService("saaras:v4", self._sarvam)

    def llm(self) -> FakeService:
        return FakeService("gemini-3.5-flash-lite", NoPace())

    def embedder(self) -> FakeService:
        return FakeService("gemini-embedding-2", NoPace())


services.Ai = FakeAi  # type: ignore[assignment, misc]
# After a crash, a recording is free again when the lock ends. 10 minutes is too long for a test.
claims.LOCK_TIME = timedelta(seconds=20)

from app.scheduler import scheduler  # noqa: E402 - only after our changes
from app.worker import broker  # noqa: E402

__all__ = ["broker", "scheduler"]
