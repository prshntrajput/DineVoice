"""The steps of the graph.

Every step opens its own short transaction. While we wait for Sarvam or the LLM, no database
connection is held. If not, a few slow calls would block the whole app.
"""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from app.core.config import Settings
from app.core.db import Database
from app.core.errors import PermanentProviderError
from app.modules.extraction.service import ExtractionService, find_problems
from app.modules.pipeline import claims, repository
from app.modules.pipeline.claims import Claim
from app.modules.pipeline.state import PipelineState
from app.modules.restaurants.service import get_settings_of
from app.modules.search.index import SearchIndex
from app.modules.transcription.service import TranscriptionService
from app.modules.usage.budget import DailyBudget
from app.modules.usage.meter import UsageMeter, UsageTable
from app.providers.interfaces import FileStorage, SpeechToText, StructuredLlm


class PipelineNodes:
    def __init__(
        self,
        database: Database,
        storage: FileStorage,
        stt: SpeechToText,
        llm: StructuredLlm,
        search_index: SearchIndex,
        budget: DailyBudget,
        settings: Settings,
    ) -> None:
        self._database = database
        self._storage = storage
        self._stt = stt
        self._llm = llm
        self._search_index = search_index
        self._budget = budget
        self._settings = settings

    async def load(self, state: PipelineState) -> PipelineState:
        """What did an earlier attempt already save? We never pay for it again."""
        job = state["job"]
        async with self._database.for_restaurant(job.restaurant_id) as session:
            has_observations = await repository.has_observations(session, job)
            loaded: PipelineState = {
                "transcript": await repository.load_transcript(session, job),
                "has_observations": has_observations,
                "llm_calls": await repository.count_llm_calls(session, job),
                "problems": [],
                "tries": 0,
            }
        if not has_observations:  # everything from here on costs money
            await self._budget.check(job.restaurant_id)
        return loaded

    async def transcribe(self, state: PipelineState) -> PipelineState:
        job = state["job"]
        if job.audio_key is None:
            raise PermanentProviderError("audio_missing")
        audio = await self._storage.load(job.audio_key)
        restaurant = await get_settings_of(self._database, job.restaurant_id)
        service = TranscriptionService(
            self._stt,
            max_recording_seconds=self._settings.max_recording_seconds,
            max_part_seconds=self._settings.max_audio_part_seconds,
            usage=self._usage(job),
        )
        with TemporaryDirectory(prefix="dinevoice-job-") as folder:
            recording = Path(folder) / "recording"
            await asyncio.to_thread(recording.write_bytes, audio)
            heard = await service.transcribe(recording, restaurant.menu_words)

        async with self._database.for_restaurant(job.restaurant_id) as session:
            await repository.save_transcript(
                session, job, heard, self._stt.provider, self._stt.model
            )
        return {"transcript": heard.transcript.text}

    async def extract(self, state: PipelineState) -> PipelineState:
        """Ask the LLM. From the second try on, it also sees what was wrong."""
        service = ExtractionService(
            self._llm, self._settings.extraction_prompt, self._usage(state["job"])
        )
        answer = await service.ask_once(transcript_of(state), state["problems"])
        return {
            "answer": answer,
            "tries": state["tries"] + 1,
            "llm_calls": state["llm_calls"] + 1,
        }

    async def validate(self, state: PipelineState) -> PipelineState:
        """Plain code checks the AI. An invented quote never gets past this step."""
        return {"problems": find_problems(state["answer"], transcript_of(state))}

    async def save(self, state: PipelineState) -> PipelineState:
        job, analysis = state["job"], state["answer"].value
        if analysis is None:
            raise RuntimeError("validate must not let an empty answer pass")
        async with self._database.for_restaurant(job.restaurant_id) as session:
            await repository.save_analysis(session, job, analysis, self._settings.extraction_prompt)
        return {"outcome": "done"}

    async def flag(self, state: PipelineState) -> PipelineState:
        """The AI failed too often, so a person decides. We don't save data that we don't trust."""
        return await self._finish(state["job"], "needs_review", error_code="bad_ai_answer")

    async def close(self, state: PipelineState) -> PipelineState:
        """The points are already saved, for example by a manager. Nothing is left to do."""
        return await self._finish(state["job"], "done")

    async def embed(self, state: PipelineState) -> PipelineState:
        """Make the points findable by meaning. The feedback itself is already finished, so a
        problem here can't undo it. A timed job makes missing vectors later."""
        await self._search_index.fill(state["job"].restaurant_id, state["job"].feedback_id)
        return {"outcome": state["outcome"]}

    async def _finish(
        self, job: Claim, status: str, error_code: str | None = None
    ) -> PipelineState:
        async with self._database.for_restaurant(job.restaurant_id) as session:
            await claims.finish(session, job, status, error_code)
        return {"outcome": status}

    def _usage(self, job: Claim) -> UsageMeter:
        return UsageMeter(UsageTable(self._database, job.restaurant_id, job.feedback_id))


def transcript_of(state: PipelineState) -> str:
    transcript = state["transcript"]
    if transcript is None:
        raise RuntimeError("the graph must transcribe before it extracts")
    return transcript
