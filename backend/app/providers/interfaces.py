"""What we need from outside services, without naming any company."""

from pathlib import Path
from typing import Protocol

from pydantic import BaseModel


class Transcript(BaseModel):
    text: str
    language_code: str | None = None
    language_probability: float | None = None


class SpeechToText(Protocol):
    async def transcribe(self, parts: list[Path], keyterms: list[str]) -> Transcript:
        """Turn the audio parts into one text, in the same order."""
        ...
