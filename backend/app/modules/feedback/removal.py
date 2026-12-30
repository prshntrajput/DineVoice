"""Deletes what customers said: one feedback when the owner wants it, and old recordings alone.

The privacy notice on the tablet promises both.
"""

import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from app.core.db import Database
from app.core.errors import NotFound, TemporaryProviderError
from app.modules.feedback import repository
from app.modules.restaurants.service import list_restaurant_ids
from app.providers.interfaces import FileStorage

logger = logging.getLogger(__name__)

KEEP_AUDIO_FOR = timedelta(days=30)
FILES_AT_ONCE = 100


class FeedbackRemover:
    """The file always goes first. If we stop in between, the row still knows the file, and the
    next try deletes it again. The other way round, a voice could stay forever without a trace."""

    def __init__(self, database: Database, storage: FileStorage) -> None:
        self._database = database
        self._storage = storage

    async def delete(self, restaurant_id: UUID, feedback_id: UUID) -> None:
        """The recording, the text, the points and their vectors. Nothing of it comes back."""
        async with self._database.for_restaurant(restaurant_id) as session:
            feedback = await repository.find_detail(session, restaurant_id, feedback_id)
        if feedback is None:
            raise NotFound("feedback_not_found")
        if feedback.audio_key:
            await self._storage.delete(feedback.audio_key)
        # The other tables follow by themselves (ON DELETE CASCADE). A worker that is busy with
        # this feedback finds no row to save to, and stops.
        async with self._database.for_restaurant(restaurant_id) as session:
            await repository.delete(session, restaurant_id, feedback_id)

    async def delete_old_audio(self, restaurant_id: UUID, now: datetime | None = None) -> int:
        """The text and the points stay, because they have no voice in them."""
        too_old = (now or datetime.now(UTC)) - KEEP_AUDIO_FOR
        deleted = 0
        while True:
            async with self._database.for_restaurant(restaurant_id) as session:
                files = await repository.old_audio(session, restaurant_id, too_old, FILES_AT_ONCE)
            for _, audio_key in files:
                await self._storage.delete(audio_key)
            async with self._database.for_restaurant(restaurant_id) as session:
                ids = [feedback_id for feedback_id, _ in files]
                await repository.forget_audio(session, restaurant_id, ids)
            deleted += len(files)
            if len(files) < FILES_AT_ONCE:
                return deleted


async def delete_old_audio_everywhere(database: Database, remover: FeedbackRemover) -> None:
    """If the storage is down, the next hour does it."""
    deleted = 0
    try:
        for restaurant_id in await list_restaurant_ids(database):
            deleted += await remover.delete_old_audio(restaurant_id)
    except TemporaryProviderError as error:
        logger.warning("old recordings are not deleted yet: code=%s", error.code)
    if deleted:
        logger.info("deleted %s recordings that were older than 30 days", deleted)
