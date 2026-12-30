"""What we need from outside services, without naming any company."""

from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel


class Transcript(BaseModel):
    text: str
    language_code: str | None = None
    language_probability: float | None = None


class SpeechToText(Protocol):
    provider: str
    model: str

    async def transcribe(self, parts: list[Path], keyterms: list[str]) -> Transcript:
        """Turn the audio parts into one text, in the same order."""
        ...


# The size of the vector column in Postgres. A new model must be able to make this size.
VECTOR_SIZE = 768


@dataclass(frozen=True)
class Vectors:
    """One vector for each text, in the same order."""

    values: list[list[float]]
    input_tokens: int


class Embedder(Protocol):
    provider: str
    model: str

    async def embed_texts(self, texts: list[str]) -> Vectors:
        """For texts that we save and want to find later."""
        ...

    async def embed_question(self, question: str) -> Vectors:
        """For the question that looks for them."""
        ...


class FileStorage(Protocol):
    async def save(self, key: str, content: bytes, content_type: str) -> None:
        """Save a file. Saving the same key again replaces it."""
        ...

    async def load(self, key: str) -> bytes: ...

    async def delete(self, key: str) -> None:
        """Deleting a file that is not there is fine."""
        ...

    async def link(self, key: str, works_for: timedelta) -> str:
        """A web address of the file. Everybody who has it can open it, until the time is over."""
        ...


class JobQueue(Protocol):
    async def add_feedback(self, restaurant_id: UUID, feedback_id: UUID) -> None:
        """Ask a worker to process this feedback."""
        ...

    async def add_report(self, restaurant_id: UUID) -> None:
        """Ask a worker to make the report of last week, if it is not finished yet."""
        ...

    async def add_missing_vectors(self, restaurant_id: UUID) -> None:
        """Ask a worker to make all points of this restaurant findable by meaning."""
        ...


@dataclass(frozen=True)
class LlmAnswer[Shape: BaseModel]:
    """One answer of the LLM. Exactly one of `value` and `problem` is filled."""

    value: Shape | None
    problem: str | None  # why the answer did not fit the shape
    input_tokens: int
    output_tokens: int


class StructuredLlm(Protocol):
    provider: str
    model: str

    async def ask[Shape: BaseModel](
        self, rules: str, data: str, shape: type[Shape]
    ) -> LlmAnswer[Shape]:
        """Ask the LLM to fill `shape`. `rules` are ours, `data` can come from a customer."""
        ...
