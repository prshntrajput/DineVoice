"""Processes one feedback: audio to text, text to observations.

Every step opens its own short transaction. While we wait for Sarvam or the LLM, no database
connection is held. If not, a few slow calls would block the whole app.
"""

import asyncio
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from app.core.config import Settings
from app.core.db import Database
from app.core.errors import BadAudio, PermanentProviderError, TemporaryProviderError
from app.modules.extraction.service import ExtractionService
from app.modules.pipeline import claims, repository
from app.modules.pipeline.claims import Claim, LostLock
from app.modules.restaurants.service import get_menu_words
from app.modules.transcription.service import TranscriptionService
from app.modules.usage.meter import UsageMeter, UsageTable
from app.providers.interfaces import FileStorage, SpeechToText, StructuredLlm

logger = logging.getLogger(__name__)

# Less than claims.LOCK_TIME, so the lock never ends while we still work.
JOB_SECONDS = 8 * 60


class FeedbackPipeline:
    def __init__(
        self,
        database: Database,
        storage: FileStorage,
        stt: SpeechToText,
        llm: StructuredLlm,
        settings: Settings,
        job_seconds: float = JOB_SECONDS,
    ) -> None:
        self._database = database
        self._storage = storage
        self._stt = stt
        self._llm = llm
        self._settings = settings
        self._job_seconds = job_seconds

    async def process(self, restaurant_id: UUID, feedback_id: UUID) -> None:
        """Safe to call many times for the same feedback, also at the same moment."""
        async with self._database.for_restaurant(restaurant_id) as session:
            job = await claims.claim(session, restaurant_id, feedback_id)
        if job is None:
            logger.info("feedback_id=%s skipped, nothing to do", feedback_id)
            return
        try:
            status = await self._run_and_handle_errors(job)
        except LostLock:
            status = "lost_lock"
        # Only IDs and states. Never the customer's words.
        logger.info("feedback_id=%s attempt=%s status=%s", feedback_id, job.attempts, status)

    async def _run_and_handle_errors(self, job: Claim) -> str:
        """An unplanned error is not caught here. The lock ends later, and then it is retried."""
        try:
            async with asyncio.timeout(self._job_seconds):
                return await self._run(job)
        except (BadAudio, PermanentProviderError) as error:
            async with self._database.for_restaurant(job.restaurant_id) as session:
                await claims.finish(session, job, "failed", error_code=error.code)
            return f"failed code={error.code}"
        except TemporaryProviderError as error:
            return await self._try_later(job, error.code, error.retry_after)
        except TimeoutError:
            return await self._try_later(job, "job_too_slow")

    async def _try_later(self, job: Claim, code: str, at_least: float | None = None) -> str:
        async with self._database.for_restaurant(job.restaurant_id) as session:
            status = await claims.try_later(session, job, code, at_least)
        return f"{status} code={code}"

    async def _run(self, job: Claim) -> str:
        usage = UsageMeter(UsageTable(self._database, job.restaurant_id, job.feedback_id))

        async with self._database.for_restaurant(job.restaurant_id) as session:
            transcript = await repository.load_transcript(session, job)
        if transcript is None:  # if an earlier attempt already saved it, we don't pay again
            transcript = await self._transcribe(job, usage)

        prompt = self._settings.extraction_prompt
        result = await ExtractionService(self._llm, prompt, usage).extract(transcript)

        async with self._database.for_restaurant(job.restaurant_id) as session:
            if result.analysis is None:
                await claims.finish(session, job, "needs_review", error_code="bad_ai_answer")
                return "needs_review"
            await repository.save_observations(session, job, result.analysis, prompt)
        return "done"

    async def _transcribe(self, job: Claim, usage: UsageMeter) -> str:
        if job.audio_key is None:
            raise PermanentProviderError("audio_missing")
        audio = await self._storage.load(job.audio_key)
        menu_words = await get_menu_words(self._database, job.restaurant_id)
        service = TranscriptionService(
            self._stt,
            max_recording_seconds=self._settings.max_recording_seconds,
            max_part_seconds=self._settings.max_audio_part_seconds,
            usage=usage,
        )
        with TemporaryDirectory(prefix="dinevoice-job-") as folder:
            recording = Path(folder) / "recording"
            await asyncio.to_thread(recording.write_bytes, audio)
            heard = await service.transcribe(recording, menu_words)

        async with self._database.for_restaurant(job.restaurant_id) as session:
            await repository.save_transcript(
                session, job, heard, self._stt.provider, self._stt.model
            )
        return heard.transcript.text
