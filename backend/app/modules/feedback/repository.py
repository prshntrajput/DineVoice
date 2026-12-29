from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Row, exists, func, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.devices.models import Device
from app.modules.feedback.models import Feedback, ObservationRow, TranscriptRow
from app.modules.feedback.schemas import FeedbackFilter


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


async def list_page(
    session: AsyncSession,
    restaurant_id: UUID,
    wanted: FeedbackFilter,
    *,
    since: datetime | None,
    until: datetime | None,
    after: tuple[datetime, UUID] | None,
    limit: int,
) -> Sequence[Row[UUID, datetime, str, str | None, str]]:
    """Newest first. The ID decides when two came in the same moment."""
    query = (
        select(
            Feedback.id,
            Feedback.created_at,
            Feedback.status,
            Feedback.summary,
            Device.name.label("tablet"),
        )
        .join(Device, Device.id == Feedback.device_id)
        .where(Feedback.restaurant_id == restaurant_id)
        .order_by(Feedback.created_at.desc(), Feedback.id.desc())
        .limit(limit)
    )
    if wanted.status:
        query = query.where(Feedback.status == wanted.status)
    if since:
        query = query.where(Feedback.created_at >= since)
    if until:
        query = query.where(Feedback.created_at < until)
    if after:
        query = query.where(tuple_(Feedback.created_at, Feedback.id) < tuple_(*after))
    if wanted.category or wanted.sentiment or wanted.aspect:
        # All must be true for the same point. "Bad service" must not find a feedback with
        # good service and bad coffee.
        fits = [ObservationRow.feedback_id == Feedback.id]
        if wanted.category:
            fits.append(ObservationRow.category == wanted.category)
        if wanted.sentiment:
            fits.append(ObservationRow.sentiment == wanted.sentiment)
        if wanted.aspect:
            fits.append(ObservationRow.aspect == wanted.aspect)
        query = query.where(exists().where(*fits))
    return (await session.execute(query)).all()


async def points_of(
    session: AsyncSession, restaurant_id: UUID, feedback_ids: list[UUID]
) -> Sequence[ObservationRow]:
    """One query for the whole page, not one for each feedback. Bad points come first."""
    found = await session.scalars(
        select(ObservationRow)
        .where(
            ObservationRow.restaurant_id == restaurant_id,
            ObservationRow.feedback_id.in_(feedback_ids),
        )
        .order_by(ObservationRow.sentiment, ObservationRow.aspect, ObservationRow.id)
    )
    return found.all()


async def find_detail(
    session: AsyncSession, restaurant_id: UUID, feedback_id: UUID
) -> Row[UUID, datetime, str, str | None, Decimal | None, str | None, str, str] | None:
    result = await session.execute(
        select(
            Feedback.id,
            Feedback.created_at,
            Feedback.status,
            Feedback.summary,
            Feedback.audio_seconds,
            Feedback.audio_key,
            Device.name.label("tablet"),
            TranscriptRow.text.label("transcript"),
        )
        .join(Device, Device.id == Feedback.device_id)
        .outerjoin(TranscriptRow, TranscriptRow.feedback_id == Feedback.id)
        .where(Feedback.id == feedback_id, Feedback.restaurant_id == restaurant_id)
    )
    return result.one_or_none()
