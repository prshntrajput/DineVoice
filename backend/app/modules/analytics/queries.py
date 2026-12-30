"""The counting. These queries read, and never change anything."""

from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Date, Row, cast, distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.feedback.models import Feedback, ObservationRow
from app.modules.feedback.points import PointFilter, talks_about

IS_READ = Feedback.status == "done"
COMPLAINT = PointFilter("negative")
PRAISE = PointFilter("positive")


async def count_feedback(
    session: AsyncSession, restaurant_id: UUID, since: datetime, until: datetime
) -> Row[int, int, int, int]:
    """Read feedbacks, those with a complaint, those with praise, and those nobody read yet."""
    found = await session.execute(
        select(
            func.count().filter(IS_READ),
            func.count().filter(IS_READ, talks_about(COMPLAINT)),
            func.count().filter(IS_READ, talks_about(PRAISE)),
            func.count().filter(~IS_READ),
        ).where(
            Feedback.restaurant_id == restaurant_id,
            Feedback.created_at >= since,
            Feedback.created_at < until,
        )
    )
    return found.one()


async def count_matching(
    session: AsyncSession,
    restaurant_id: UUID,
    wanted: PointFilter,
    since: datetime,
    until: datetime,
) -> Row[int, int, int]:
    """Read feedbacks with such a point, all read feedbacks, and those nobody read yet."""
    found = await session.execute(
        select(
            func.count().filter(IS_READ, talks_about(wanted)),
            func.count().filter(IS_READ),
            func.count().filter(~IS_READ),
        ).where(
            Feedback.restaurant_id == restaurant_id,
            Feedback.created_at >= since,
            Feedback.created_at < until,
        )
    )
    return found.one()


async def count_by_category(
    session: AsyncSession,
    restaurant_id: UUID,
    wanted: PointFilter,
    since: datetime,
    until: datetime,
) -> Sequence[Row[str, int]]:
    """How many customers talked about each area. One customer can be in more than one."""
    people = func.count(distinct(ObservationRow.feedback_id))
    found = await session.execute(
        select(ObservationRow.category, people)
        .join(Feedback, Feedback.id == ObservationRow.feedback_id)
        .where(
            IS_READ,
            *wanted.conditions(),
            ObservationRow.restaurant_id == restaurant_id,
            ObservationRow.feedback_at >= since,
            ObservationRow.feedback_at < until,
        )
        .group_by(ObservationRow.category)
        .order_by(people.desc(), ObservationRow.category)
    )
    return found.all()


async def known_topics(session: AsyncSession, restaurant_id: UUID, limit: int) -> list[str]:
    """Everything that customers have talked about, the most common first."""
    people = func.count(distinct(ObservationRow.feedback_id))
    found = await session.scalars(
        select(ObservationRow.aspect)
        .where(ObservationRow.restaurant_id == restaurant_id)
        .group_by(ObservationRow.aspect)
        .order_by(people.desc(), ObservationRow.aspect)
        .limit(limit)
    )
    return list(found)


async def first_moment(session: AsyncSession, restaurant_id: UUID) -> datetime | None:
    """When the first feedback came in. "All the time" starts here."""
    return await session.scalar(
        select(func.min(Feedback.created_at)).where(Feedback.restaurant_id == restaurant_id)
    )


async def top_topics(
    session: AsyncSession,
    restaurant_id: UUID,
    wanted: PointFilter,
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
            *wanted.conditions(),
            ObservationRow.restaurant_id == restaurant_id,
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
    wanted: PointFilter,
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
            func.count().filter(talks_about(wanted)),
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
