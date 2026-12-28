from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.feedback.models import Feedback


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
