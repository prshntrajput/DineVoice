"""The only place that writes observations. The worker and the review both use it."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.extraction.schemas import Observation
from app.modules.feedback.models import ObservationRow, Source


async def replace_observations(
    session: AsyncSession,
    *,
    restaurant_id: UUID,
    feedback_id: UUID,
    feedback_at: datetime,
    points: list[Observation],
    source: Source,
    prompt_version: str | None = None,
) -> None:
    """Old points out, new points in. So doing it twice gives the same result."""
    await session.execute(
        delete(ObservationRow).where(
            ObservationRow.feedback_id == feedback_id,
            ObservationRow.restaurant_id == restaurant_id,
        )
    )
    if points:
        same_for_all = {
            "restaurant_id": restaurant_id,
            "feedback_id": feedback_id,
            "feedback_at": feedback_at,
            "source": source,
            "prompt_version": prompt_version,
        }
        await session.execute(
            insert(ObservationRow),
            [
                same_for_all | point.model_dump() | {"aspect": tidy(point.aspect)}
                for point in points
            ],
        )


def tidy(aspect: str) -> str:
    """The dashboard counts by this name, so "Coffee " and "coffee" must be the same thing."""
    return " ".join(aspect.split()).lower()
