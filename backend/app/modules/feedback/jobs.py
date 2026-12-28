import logging
from uuid import UUID

from app.core.errors import TemporaryProviderError
from app.providers.interfaces import JobQueue

logger = logging.getLogger(__name__)


async def ask_for_processing(jobs: JobQueue, restaurant_id: UUID, feedback_id: UUID) -> None:
    """Tell the worker about a feedback that is already saved as "queued"."""
    try:
        await jobs.add_feedback(restaurant_id, feedback_id)
    except TemporaryProviderError as error:
        # Nothing is lost. The row waits in Postgres, and the sweeper adds the job later.
        logger.warning("job not added: code=%s feedback_id=%s", error.code, feedback_id)
