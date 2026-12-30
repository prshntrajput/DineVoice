"""Turns "the last 7 days" into exact moments, and the counted rows into answers."""

from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from app.core.days import start_of
from app.core.db import Database
from app.modules.analytics import queries
from app.modules.analytics.schemas import Counts, Summary, Topic, Trend, TrendDay, TrendFilter
from app.modules.feedback.points import PointFilter
from app.modules.restaurants.service import get_settings_of

TOP = 5


async def summary(database: Database, restaurant_id: UUID, days: int) -> Summary:
    zone = ZoneInfo((await get_settings_of(database, restaurant_id)).timezone)
    today = datetime.now(zone).date()  # today counts as a full day
    first_day = today - timedelta(days=days - 1)
    return await summary_of_days(database, restaurant_id, zone, first_day, today, TOP)


async def summary_of_days(
    database: Database,
    restaurant_id: UUID,
    zone: ZoneInfo,
    first_day: date,
    last_day: date,
    top: int,
) -> Summary:
    """These days, and the same number of days right before them."""
    first_day_before = first_day - (last_day - first_day) - timedelta(days=1)
    before, since = start_of(first_day_before, zone), start_of(first_day, zone)
    until = start_of(last_day, zone, days_later=1)

    async with database.for_restaurant(restaurant_id) as session:
        *now, not_read = await queries.count_feedback(session, restaurant_id, since, until)
        *earlier, _ = await queries.count_feedback(session, restaurant_id, before, since)
        complaints, praise = [
            await queries.top_topics(
                session,
                restaurant_id,
                wanted,
                before=before,
                since=since,
                until=until,
                limit=top,
            )
            for wanted in (queries.COMPLAINT, queries.PRAISE)
        ]
    return Summary(
        now=counts(first_day, last_day, *now),
        before=counts(first_day_before, first_day - timedelta(days=1), *earlier),
        not_read=not_read,
        complaints=[Topic(name=name, now=now, before=old) for name, now, old in complaints],
        praise=[Topic(name=name, now=now, before=old) for name, now, old in praise],
    )


def counts(
    from_day: date, to_day: date, feedbacks: int, with_complaint: int, with_praise: int
) -> Counts:
    return Counts(
        from_day=from_day,
        to_day=to_day,
        feedbacks=feedbacks,
        with_complaint=with_complaint,
        with_praise=with_praise,
    )


async def trend(database: Database, restaurant_id: UUID, wanted: TrendFilter) -> Trend:
    timezone = (await get_settings_of(database, restaurant_id)).timezone
    zone = ZoneInfo(timezone)
    today = datetime.now(zone).date()
    days = [today - timedelta(days=ago) for ago in reversed(range(wanted.days))]

    async with database.for_restaurant(restaurant_id) as session:
        rows = await queries.count_by_day(
            session,
            restaurant_id,
            PointFilter("negative", (wanted.category,) if wanted.category else ()),
            since=start_of(days[0], zone),
            until=start_of(today, zone, days_later=1),
            timezone=timezone,
        )
    counted = {day: (feedbacks, with_complaint) for day, feedbacks, with_complaint in rows}
    # A quiet day is a fact too. Without it, the chart would put Monday next to Thursday.
    return Trend(
        days=[
            TrendDay(day=day, feedbacks=feedbacks, with_complaint=with_complaint)
            for day in days
            for feedbacks, with_complaint in [counted.get(day, (0, 0))]
        ]
    )
