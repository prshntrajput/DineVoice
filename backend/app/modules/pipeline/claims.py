"""Who works on which feedback. Postgres decides, so two workers can never both win.

A claim is a lock with a time limit. The worker gets a secret lock_token, and every later save
checks it. If a worker was too slow and another one took over, its old token matches nothing.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, func, or_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.feedback.models import Feedback

# Must be longer than the time limit of one job. If not, two workers do the same work.
LOCK_TIME = timedelta(minutes=10)
MAX_ATTEMPTS = 5
# How long to wait after attempt 1, 2, 3 and 4.
WAITS = (
    timedelta(minutes=1),
    timedelta(minutes=5),
    timedelta(minutes=15),
    timedelta(minutes=60),
)


class LostLock(Exception):
    """Another worker owns this job now. Our result must not be saved."""


@dataclass(frozen=True)
class Claim:
    restaurant_id: UUID
    feedback_id: UUID
    lock_token: UUID
    attempts: int
    audio_key: str | None
    created_at: datetime


async def claim(session: AsyncSession, restaurant_id: UUID, feedback_id: UUID) -> Claim | None:
    """Take the job. None means: it is done, someone else works on it, or it has to wait.

    A queued row with an error_code failed before and waits for its next time. Without this
    check, copies of the job in the queue would use up all attempts within seconds.
    """
    result = await session.execute(
        update(Feedback)
        .where(
            Feedback.id == feedback_id,
            Feedback.restaurant_id == restaurant_id,
            or_(
                and_(
                    Feedback.status == "queued",
                    or_(Feedback.error_code.is_(None), Feedback.next_attempt_at <= func.now()),
                ),
                and_(Feedback.status == "processing", Feedback.locked_until < func.now()),
            ),
        )
        .values(
            status="processing",
            attempts=Feedback.attempts + 1,
            lock_token=func.gen_random_uuid(),
            locked_until=func.now() + LOCK_TIME,
        )
        .returning(Feedback.lock_token, Feedback.attempts, Feedback.audio_key, Feedback.created_at)
    )
    row = result.one_or_none()
    if row is None:
        return None
    return Claim(
        restaurant_id, feedback_id, row.lock_token, row.attempts, row.audio_key, row.created_at
    )


async def update_if_mine(session: AsyncSession, job: Claim, **values: object) -> None:
    """Change the feedback only if we still own it.

    Call it first in each transaction that saves something. LostLock then undoes all of it.
    """
    changed = await session.scalar(
        update(Feedback)
        .where(
            Feedback.id == job.feedback_id,
            Feedback.restaurant_id == job.restaurant_id,
            Feedback.lock_token == job.lock_token,
        )
        .values(**values)
        .returning(Feedback.id)
    )
    if changed is None:
        raise LostLock


async def finish(
    session: AsyncSession,
    job: Claim,
    status: str,
    error_code: str | None = None,
    **other_values: object,
) -> None:
    """The work on this feedback ends here, and the lock is free again."""
    await update_if_mine(
        session,
        job,
        status=status,
        error_code=error_code,
        lock_token=None,
        locked_until=None,
        **other_values,
    )


async def wait_for_limit(
    session: AsyncSession, job: Claim, error_code: str, seconds: float
) -> None:
    """One of our own limits is full. That is not a failed attempt, so we give it back."""
    await update_if_mine(
        session,
        job,
        status="queued",
        error_code=error_code,
        attempts=Feedback.attempts - 1,
        next_attempt_at=func.now() + timedelta(seconds=seconds),
        lock_token=None,
        locked_until=None,
    )


async def try_later(
    session: AsyncSession, job: Claim, error_code: str, at_least: float | None = None
) -> str:
    """Put the job back with a longer wait each time. After the last attempt it has failed."""
    if job.attempts >= MAX_ATTEMPTS:
        await finish(session, job, "failed", error_code=error_code)
        return "failed"
    wait = max(WAITS[job.attempts - 1], timedelta(seconds=at_least or 0))
    await update_if_mine(
        session,
        job,
        status="queued",
        error_code=error_code,
        next_attempt_at=func.now() + wait,
        lock_token=None,
        locked_until=None,
    )
    return "queued"
