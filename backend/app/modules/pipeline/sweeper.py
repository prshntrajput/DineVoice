"""Finds feedback that is stuck and puts it back in the queue.

One simple job for three problems: Redis lost the job, a worker died, or a retry is due.
"""

import logging
from datetime import timedelta
from uuid import UUID

from sqlalchemy import and_, case, func, null, or_, select, update
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.sql.dml import ReturningUpdate

from app.core.errors import TemporaryProviderError
from app.modules.feedback.models import Feedback
from app.modules.pipeline.claims import MAX_ATTEMPTS
from app.providers.interfaces import JobQueue

logger = logging.getLogger(__name__)

ROWS_PER_SWEEP = 100
# If the job gets lost again, look at it again after this time.
LOOK_AGAIN = timedelta(minutes=5)


class Sweeper:
    def __init__(self, engine: AsyncEngine, jobs: JobQueue) -> None:
        """The engine uses a database user that sees all restaurants, but only this one table."""
        self._engine = engine
        self._jobs = jobs

    async def sweep(self) -> None:
        async with self._engine.begin() as connection:
            rows = (await connection.execute(release_stuck_rows())).all()

        waiting = [row for row in rows if row.status == "queued"]
        for row in waiting:
            try:
                await self._jobs.add_feedback(row.restaurant_id, row.id)
            except TemporaryProviderError as error:
                logger.warning("sweep_stopped", extra={"reason": error.code})
                return  # Redis is down. The rows are still queued, so a later sweep finds them.
        if rows:
            logger.info("sweep", extra={"queued": len(waiting), "failed": len(rows) - len(waiting)})


def release_stuck_rows() -> ReturningUpdate[UUID, UUID, str]:
    nobody_works_on_it = or_(
        Feedback.status == "queued",
        and_(Feedback.status == "processing", Feedback.locked_until < func.now()),
    )
    due = (
        select(Feedback.id)
        .where(
            Feedback.status.in_(["queued", "processing"]),
            Feedback.next_attempt_at <= func.now(),
            nobody_works_on_it,
        )
        .order_by(Feedback.next_attempt_at)
        .limit(ROWS_PER_SWEEP)
        # If another sweep holds a row, don't wait for it. Take the next one.
        .with_for_update(skip_locked=True)
        .cte("due")
    )
    used_up = Feedback.attempts >= MAX_ATTEMPTS
    return (
        update(Feedback)
        .where(Feedback.id == due.c.id)
        .values(
            status=case((used_up, "failed"), else_="queued"),
            # An empty error_code tells the worker that the waiting is over.
            error_code=case(
                (used_up, func.coalesce(Feedback.error_code, "too_many_attempts")), else_=null()
            ),
            finished_at=case((used_up, func.now()), else_=Feedback.finished_at),
            lock_token=None,
            locked_until=None,
            next_attempt_at=func.now() + LOOK_AGAIN,
        )
        .returning(Feedback.id, Feedback.restaurant_id, Feedback.status)
    )
