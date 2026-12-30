"""The answer to "how many". The plan says what to count, and our own SQL counts it."""

from datetime import date, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.days import start_of
from app.core.db import Database
from app.modules.analytics import queries
from app.modules.analytics.schemas import Topic
from app.modules.assistant.plan import QueryPlan
from app.modules.assistant.schemas import CategoryCount, DayCount, Numbers, PartOfAll

TOP = 5
LONGEST_CHART = 90


async def count(
    database: Database,
    restaurant_id: UUID,
    zone: ZoneInfo,
    plan: QueryPlan,
    from_day: date | None,
    to_day: date,
) -> Numbers:
    async with database.for_restaurant(restaurant_id) as session:
        counter = Counter(session, restaurant_id, zone, plan)
        first_day = from_day or await counter.very_first_day(to_day)
        last_day_before = first_day - timedelta(days=1)
        first_day_before = last_day_before - (to_day - first_day)

        now, not_read = await counter.part_of_all(first_day, to_day)
        before = None
        if from_day:
            before, _ = await counter.part_of_all(first_day_before, last_day_before)
        numbers = Numbers(
            show=plan.show,
            sentiment=plan.sentiment,
            categories=plan.categories,
            topics=plan.topics,
            now=now,
            before=before,
            not_read=not_read,
        )
        if plan.show == "top_topics":
            numbers.top_topics = await counter.top_topics(first_day_before, first_day, to_day)
        elif plan.show == "by_category":
            numbers.by_category = await counter.by_category(first_day, to_day)
        elif plan.show == "by_day":
            numbers.by_day = await counter.by_day(first_day, to_day)
    return numbers


class Counter:
    """All numbers of one question, in one transaction. So they fit together."""

    def __init__(
        self, session: AsyncSession, restaurant_id: UUID, zone: ZoneInfo, plan: QueryPlan
    ) -> None:
        self._session = session
        self._restaurant_id = restaurant_id
        self._zone = zone
        self._wanted = plan.points_to_count

    async def very_first_day(self, today: date) -> date:
        first = await queries.first_moment(self._session, self._restaurant_id)
        return first.astimezone(self._zone).date() if first else today

    async def part_of_all(self, first_day: date, last_day: date) -> tuple[PartOfAll, int]:
        matching, feedbacks, not_read = await queries.count_matching(
            self._session,
            self._restaurant_id,
            self._wanted,
            start_of(first_day, self._zone),
            start_of(last_day, self._zone, days_later=1),
        )
        part = PartOfAll(
            from_day=first_day, to_day=last_day, matching=matching, feedbacks=feedbacks
        )
        return part, not_read

    async def top_topics(self, before: date, first_day: date, last_day: date) -> list[Topic]:
        rows = await queries.top_topics(
            self._session,
            self._restaurant_id,
            self._wanted,
            before=start_of(before, self._zone),
            since=start_of(first_day, self._zone),
            until=start_of(last_day, self._zone, days_later=1),
            limit=TOP,
        )
        return [Topic(name=name, now=now, before=before) for name, now, before in rows]

    async def by_category(self, first_day: date, last_day: date) -> list[CategoryCount]:
        rows = await queries.count_by_category(
            self._session,
            self._restaurant_id,
            self._wanted,
            start_of(first_day, self._zone),
            start_of(last_day, self._zone, days_later=1),
        )
        return [CategoryCount.model_validate({"name": name, "now": now}) for name, now in rows]

    async def by_day(self, first_day: date, last_day: date) -> list[DayCount]:
        """The newest 90 days. A day without feedback is there too, with zero."""
        length = min((last_day - first_day).days + 1, LONGEST_CHART)
        days = [last_day - timedelta(days=ago) for ago in reversed(range(length))]
        rows = await queries.count_by_day(
            self._session,
            self._restaurant_id,
            self._wanted,
            since=start_of(days[0], self._zone),
            until=start_of(last_day, self._zone, days_later=1),
            timezone=self._zone.key,
        )
        counted = {day: (feedbacks, matching) for day, feedbacks, matching in rows}
        return [
            DayCount(day=day, feedbacks=feedbacks, matching=matching)
            for day in days
            for feedbacks, matching in [counted.get(day, (0, 0))]
        ]
