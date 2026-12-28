from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.feedback.models import Feedback, TranscriptRow


async def find_by_submission(
    session: AsyncSession, restaurant_id: UUID, client_submission_id: UUID
) -> UUID | None:
    return await session.scalar(
        select(Feedback.id).where(
            Feedback.restaurant_id == restaurant_id,
            Feedback.client_submission_id == client_submission_id,
        )
    )


async def add_once(
    session: AsyncSession,
    *,
    restaurant_id: UUID,
    device_id: UUID,
    client_submission_id: UUID,
    audio_key: str,
    consent_version: str,
) -> UUID | None:
    """Gives back None if this recording is already saved.

    Postgres decides that, in one step. "Look first, then insert" in Python is not safe,
    because another request can insert between the two.
    """
    return await session.scalar(
        insert(Feedback)
        .values(
            restaurant_id=restaurant_id,
            device_id=device_id,
            client_submission_id=client_submission_id,
            audio_key=audio_key,
            consent_version=consent_version,
        )
        .on_conflict_do_nothing(
            index_elements=[Feedback.restaurant_id, Feedback.client_submission_id]
        )
        .returning(Feedback.id)
    )


@dataclass(frozen=True)
class FeedbackForReview:
    status: str
    created_at: datetime
    transcript: str | None


async def find_for_review(
    session: AsyncSession, restaurant_id: UUID, feedback_id: UUID
) -> FeedbackForReview | None:
    result = await session.execute(
        select(Feedback.status, Feedback.created_at, TranscriptRow.text)
        .outerjoin(TranscriptRow, TranscriptRow.feedback_id == Feedback.id)
        .where(Feedback.id == feedback_id, Feedback.restaurant_id == restaurant_id)
    )
    row = result.one_or_none()
    return FeedbackForReview(row.status, row.created_at, row.text) if row else None


async def approve(
    session: AsyncSession, restaurant_id: UUID, feedback_id: UUID, status: str, summary: str
) -> bool:
    """False means that someone else approved it first."""
    changed = await session.scalar(
        update(Feedback)
        .where(
            Feedback.id == feedback_id,
            Feedback.restaurant_id == restaurant_id,
            Feedback.status == "needs_review",
        )
        .values(
            status=status,
            summary=summary,
            attempts=0,
            error_code=None,
            next_attempt_at=func.now() + timedelta(minutes=1),
        )
        .returning(Feedback.id)
    )
    return changed is not None
