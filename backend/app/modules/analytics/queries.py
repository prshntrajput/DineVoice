"""The counting. These queries read, and never change anything."""

from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Date, Exists, Row, cast, distinct, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.extraction.schemas import Category, Sentiment
from app.modules.feedback.models import Feedback, ObservationRow

IS_READ = Feedback.status == "done"


def talks_about(sentiment: Sentiment, category: Category | None = None) -> Exists:
    """True or false for each feedback. So a customer who says it three times counts once."""
    fits = [
        ObservationRow.feedback_id == Feedback.id,
        ObservationRow.sentiment == sentiment,
    ]
    if category:
        fits.append(ObservationRow.category == category)
    return exists().where(*fits)


async def count_feedback(
    session: AsyncSession, restaurant_id: UUID, since: datetime, until: datetime
) -> Row[int, int, int, int]:
    """Read feedbacks, those with a complaint, those with praise, and those nobody read yet."""
    found = await session.execute(
        select(
            func.count().filter(IS_READ),
            func.count().filter(IS_READ, talks_about("negative")),
            func.count().filter(IS_READ, talks_about("positive")),
            func.count().filter(~IS_READ),
        ).where(
            Feedback.restaurant_id == restaurant_id,
            Feedback.created_at >= since,
            Feedback.created_at < until,
        )
    )
    return found.one()


async def top_topics(
    session: AsyncSession,
    restaurant_id: UUID,
    sentiment: Sentiment,
    *,
    before: datetime,
    since: datetime,
    until: datetime,
    limit: int,
) -> Sequence[Row[str, int, int]]:
    """What most customers talk about since "since", and how many did in the time before."""
    people = func.count(distinct(ObservationRow.feedback_id))
    now = people.filter(ObservationRow.feedback_at >= since)
    earlier = people.filter(ObservationRow.feedback_at < since)
    found = await session.execute(
        select(ObservationRow.aspect, now, earlier)
        .join(Feedback, Feedback.id == ObservationRow.feedback_id)
        .where(
            IS_READ,
            ObservationRow.restaurant_id == restaurant_id,
            ObservationRow.sentiment == sentiment,
            ObservationRow.feedback_at >= before,
            ObservationRow.feedback_at < until,
        )
        .group_by(ObservationRow.aspect)
        .having(now > 0)
        # The name decides when two are equal. So the list does not jump at each reload.
        .order_by(now.desc(), ObservationRow.aspect)
        .limit(limit)
    )
    return found.all()


async def count_by_day(
    session: AsyncSession,
    restaurant_id: UUID,
    category: Category | None,
    *,
    since: datetime,
    until: datetime,
    timezone: str,
) -> Sequence[Row[date, int, int]]:
    """Days without any feedback are missing here. The caller fills them with zero."""
    found = await session.execute(
        select(
            cast(func.timezone(timezone, Feedback.created_at), Date).label("day"),
            func.count(),
            func.count().filter(talks_about("negative", category)),
        )
        .where(
            IS_READ,
            Feedback.restaurant_id == restaurant_id,
            Feedback.created_at >= since,
            Feedback.created_at < until,
        )
        .group_by("day")
    )
    return found.all()
