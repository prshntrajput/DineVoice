"""Saves a new recording: first the audio, then the row, then a job for the worker."""

import logging
from uuid import UUID

from app.core.db import Database
from app.core.errors import NotAudio, TemporaryProviderError
from app.modules.devices.service import KnownDevice
from app.modules.feedback import repository
from app.modules.feedback.file_type import is_audio
from app.providers.interfaces import FileStorage, JobQueue

logger = logging.getLogger(__name__)


class FeedbackService:
    def __init__(self, database: Database, storage: FileStorage, jobs: JobQueue) -> None:
        self._database = database
        self._storage = storage
        self._jobs = jobs

    async def save_recording(
        self,
        device: KnownDevice,
        client_submission_id: UUID,
        consent_version: str,
        audio: bytes,
    ) -> UUID:
        """The same recording can come many times. It is saved once and gives the same ID."""
        if not is_audio(audio):
            raise NotAudio("not_audio")

        saved = await self._find(device.restaurant_id, client_submission_id)
        if saved:
            return saved

        # Our own IDs make the path, never the file name from the customer.
        audio_key = f"audio/{device.restaurant_id}/{client_submission_id}"
        # Audio first. If we stop here, a file without a row is only wasted space. The other
        # way round we could have a feedback without its audio, and that would be lost.
        await self._storage.save(audio_key, audio)

        async with self._database.for_restaurant(device.restaurant_id) as session:
            added = await repository.add_once(
                session,
                restaurant_id=device.restaurant_id,
                device_id=device.id,
                client_submission_id=client_submission_id,
                audio_key=audio_key,
                consent_version=consent_version,
            )
        if added:
            await self._ask_for_processing(device.restaurant_id, added)
            return added

        # The same recording came a second time and was a little faster.
        feedback_id = await self._find(device.restaurant_id, client_submission_id)
        if feedback_id is None:
            raise RuntimeError("Postgres refused the row as a copy, but the first one is missing")
        return feedback_id

    async def _ask_for_processing(self, restaurant_id: UUID, feedback_id: UUID) -> None:
        try:
            await self._jobs.add_feedback(restaurant_id, feedback_id)
        except TemporaryProviderError as error:
            # The recording is safe in Postgres and waits there as "queued". So the customer
            # still gets a "thank you", and the job is added later.
            logger.warning("job not added: code=%s feedback_id=%s", error.code, feedback_id)

    async def _find(self, restaurant_id: UUID, client_submission_id: UUID) -> UUID | None:
        async with self._database.for_restaurant(restaurant_id) as session:
            return await repository.find_by_submission(session, restaurant_id, client_submission_id)
