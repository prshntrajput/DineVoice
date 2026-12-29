"""What happened last week. Everything here comes from Postgres, nothing from the AI."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.days import start_of
from app.core.db import Database
from app.modules.analytics.schemas import Counts, Topic
from app.modules.analytics.service import summary_of_days
from app.modules.extraction.schemas import Sentiment
from app.modules.reports import repository
from app.modules.reports.schemas import (
    TOP_TOPICS,
    ExampleInReport,
    Facts,
    TopicFacts,
    TopicWithExamples,
)

# Feedback from Sunday night can need more than an hour, if a service was down.
READY_AT = time(6)
EXAMPLES = 3


@dataclass(frozen=True)
class Week:
    """All that the AI may know about the week."""

    now: Counts
    before: Counts
    complaints: list[TopicWithExamples]
    praise: list[TopicWithExamples]


def last_week(now: datetime) -> tuple[date, date] | None:
    """Monday to Sunday. "now" is the time in the restaurant. None = Monday, but too early."""
    monday = now.date() - timedelta(days=now.weekday())
    if now.date() == monday and now.time() < READY_AT:
        return None
    return monday - timedelta(days=7), monday - timedelta(days=1)


async def count_week(
    database: Database, restaurant_id: UUID, zone: ZoneInfo, from_day: date, to_day: date
) -> Facts:
    summary = await summary_of_days(database, restaurant_id, zone, from_day, to_day, TOP_TOPICS)
    since, until = start_of(from_day, zone), start_of(to_day, zone, days_later=1)

    async with database.for_restaurant(restaurant_id) as session:

        async def add_examples(topics: list[Topic], sentiment: Sentiment) -> list[TopicFacts]:
            return [
                TopicFacts(
                    **topic.model_dump(),
                    feedback_ids=await repository.newest_feedback_about(
                        session,
                        restaurant_id,
                        sentiment,
                        topic.name,
                        since=since,
                        until=until,
                        limit=EXAMPLES,
                    ),
                )
                for topic in topics
            ]

        return Facts(
            now=summary.now,
            before=summary.before,
            not_read=summary.not_read,
            complaints=await add_examples(summary.complaints, "negative"),
            praise=await add_examples(summary.praise, "positive"),
        )


async def look_up_examples(session: AsyncSession, restaurant_id: UUID, facts: Facts) -> Week:
    """Reads what the customers said now, because the report has only their IDs."""
    ids = {one for topic in facts.complaints + facts.praise for one in topic.feedback_ids}
    said = await repository.what_they_said(session, restaurant_id, list(ids))

    def with_examples(topics: list[TopicFacts], sentiment: Sentiment) -> list[TopicWithExamples]:
        result = []
        for topic in topics:
            # A dict keeps one point for each customer.
            points = {
                point.feedback_id: point
                for point in said
                if (point.sentiment, point.aspect) == (sentiment, topic.name)
            }
            examples = [
                ExampleInReport(
                    feedback_id=one,
                    created_at=points[one].feedback_at,
                    observation=points[one].observation,
                    evidence=points[one].evidence,
                )
                for one in topic.feedback_ids
                if one in points
            ]
            result.append(
                TopicWithExamples(
                    name=topic.name, now=topic.now, before=topic.before, examples=examples
                )
            )
        return result

    return Week(
        now=facts.now,
        before=facts.before,
        complaints=with_examples(facts.complaints, "negative"),
        praise=with_examples(facts.praise, "positive"),
    )
