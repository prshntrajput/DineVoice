"""Remembers vectors in a file, so an eval pays and waits for each text only once.

The same text and the same model always give the same vector. Delete the file to start again.
"""

import asyncio
import json
from collections.abc import Awaitable, Callable
from pathlib import Path

from app.providers.interfaces import Embedder, Vectors

FOLDER = Path(__file__).parent / "saved"
# The free tier of Google allows 100 texts in a minute. It counts texts, not calls.
TEXTS_PER_MINUTE = 90


class SavedVectors:
    def __init__(self, embedder: Embedder, folder: Path = FOLDER) -> None:
        self._embedder = embedder
        self._file = folder / f"{embedder.model}.json"
        self._known: dict[str, list[float]] = (
            json.loads(self._file.read_text(encoding="utf-8")) if self._file.exists() else {}
        )
        self._left_this_minute = TEXTS_PER_MINUTE

    async def of_texts(self, texts: list[str]) -> list[list[float]]:
        return await self._get("text", texts, self._embedder.embed_texts, together=45)

    async def of_questions(self, questions: list[str]) -> list[list[float]]:
        async def embed(one: list[str]) -> Vectors:
            return await self._embedder.embed_question(one[0])

        return await self._get("question", questions, embed, together=1)

    async def _get(
        self,
        kind: str,
        texts: list[str],
        embed: Callable[[list[str]], Awaitable[Vectors]],
        together: int,
    ) -> list[list[float]]:
        new = [text for text in dict.fromkeys(texts) if f"{kind}: {text}" not in self._known]
        for start in range(0, len(new), together):
            some = new[start : start + together]
            if self._left_this_minute < len(some):
                print("waiting one minute, because of the free limit", flush=True)
                await asyncio.sleep(60)
                self._left_this_minute = TEXTS_PER_MINUTE
            made = await embed(some)
            self._left_this_minute -= len(some)
            for text, vector in zip(some, made.values, strict=True):
                self._known[f"{kind}: {text}"] = vector
        if new:
            self._file.parent.mkdir(exist_ok=True)
            self._file.write_text(json.dumps(self._known, ensure_ascii=False), encoding="utf-8")
        return [self._known[f"{kind}: {text}"] for text in texts]
