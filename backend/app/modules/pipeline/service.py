"""Takes one job, sends it through the graph, and decides what happens after an error."""

import asyncio
import logging
from uuid import UUID

from app.core.config import Settings
from app.core.db import Database
from app.core.errors import (
    BadAudio,
    OwnLimitReached,
    PermanentProviderError,
    TemporaryProviderError,
)
from app.core.logs import add_to_log_context
from app.modules.pipeline import claims
from app.modules.pipeline.claims import Claim, LostLock
from app.modules.pipeline.graph import MAX_STEPS, build_graph
from app.modules.pipeline.nodes import PipelineNodes
from app.modules.search.index import SearchIndex
from app.modules.usage.budget import DailyBudget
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
        search_index: SearchIndex,
        budget: DailyBudget,
        settings: Settings,
        job_seconds: float = JOB_SECONDS,
    ) -> None:
        self._database = database
        self._graph = build_graph(
            PipelineNodes(database, storage, stt, llm, search_index, budget, settings)
        )
        self._job_seconds = job_seconds

    async def process(self, restaurant_id: UUID, feedback_id: UUID) -> None:
        """Safe to call many times for the same feedback, also at the same moment."""
        async with self._database.for_restaurant(restaurant_id) as session:
            job = await claims.claim(session, restaurant_id, feedback_id)
        if job is None:
            logger.info("feedback_skipped")
            return
        try:
            status = await self._run_and_handle_errors(job)
        except LostLock:
            status = "lost_lock"
        logger.info("feedback_read", extra={"attempt": job.attempts, "status": status})

    async def _run_and_handle_errors(self, job: Claim) -> str:
        """An unplanned error is not caught here. The lock ends later, and then it is retried."""
        try:
            async with asyncio.timeout(self._job_seconds):
                return await self._run(job)
        except (BadAudio, PermanentProviderError) as error:
            async with self._database.for_restaurant(job.restaurant_id) as session:
                await claims.finish(session, job, "failed", error_code=error.code)
            add_to_log_context(code=error.code)
            return "failed"
        except OwnLimitReached as error:
            async with self._database.for_restaurant(job.restaurant_id) as session:
                await claims.wait_for_limit(session, job, error.code, error.retry_after or 0)
            add_to_log_context(code=error.code)
            return "waits"
        except TemporaryProviderError as error:
            return await self._try_later(job, error.code, error.retry_after)
        except TimeoutError:
            return await self._try_later(job, "job_too_slow")

    async def _try_later(self, job: Claim, code: str, at_least: float | None = None) -> str:
        async with self._database.for_restaurant(job.restaurant_id) as session:
            status = await claims.try_later(session, job, code, at_least)
        add_to_log_context(code=code)
        return status

    async def _run(self, job: Claim) -> str:
        end = await self._graph.ainvoke({"job": job}, {"recursion_limit": MAX_STEPS})
        return str(end["outcome"])
