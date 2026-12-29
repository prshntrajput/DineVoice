"""Stands in for Google. The test decides which words are close to each other."""

import math
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from app.providers.interfaces import VECTOR_SIZE, Vectors


def vector_at(degrees: float) -> list[float]:
    """Like the hand of a clock. Two hands that are 0 degrees apart have the same meaning, and
    90 degrees apart means no connection."""
    angle = math.radians(degrees)
    return [math.cos(angle), math.sin(angle)] + [0.0] * (VECTOR_SIZE - 2)


@dataclass
class FakeEmbedder:
    provider = "gemini"
    model: str = "gemini-embedding-2"
    degrees: dict[str, float] = field(default_factory=dict)  # text -> where it points to
    error: Exception | None = None
    during: Callable[[], Awaitable[None]] | None = None
    calls: list[list[str]] = field(default_factory=list)

    async def embed_texts(self, texts: list[str]) -> Vectors:
        self.calls.append(texts)
        if self.during:
            await self.during()
        if self.error:
            raise self.error
        vectors = [vector_at(self.degrees.get(text, 90)) for text in texts]
        return Vectors(vectors, input_tokens=10 * len(texts))

    async def embed_question(self, question: str) -> Vectors:
        return await self.embed_texts([question])
