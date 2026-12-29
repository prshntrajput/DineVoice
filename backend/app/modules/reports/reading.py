"""What the dashboard shows of the weekly reports."""

from uuid import UUID

from app.core.db import Database
from app.core.errors import NotFound
from app.modules.reports import repository
from app.modules.reports.facts import look_up_examples
from app.modules.reports.schemas import (
    Facts,
    ReportInList,
    TopicInReport,
    TopicWithExamples,
    WeeklyReport,
    WeeklyWords,
)

ONE_YEAR = 52


async def list_reports(database: Database, restaurant_id: UUID) -> list[ReportInList]:
    async with database.for_restaurant(restaurant_id) as session:
        rows = await repository.list_newest(session, restaurant_id, limit=ONE_YEAR)
    reports = [(row.id, Facts.model_validate(row.facts)) for row in rows]
    return [
        ReportInList(
            id=report_id,
            from_day=facts.now.from_day,
            to_day=facts.now.to_day,
            feedbacks=facts.now.feedbacks,
            with_complaint=facts.now.with_complaint,
        )
        for report_id, facts in reports
    ]


async def read_report(database: Database, restaurant_id: UUID, report_id: UUID) -> WeeklyReport:
    async with database.for_restaurant(restaurant_id) as session:
        row = await repository.find(session, restaurant_id, report_id)
        if row is None:
            raise NotFound("report_not_found")
        facts = Facts.model_validate(row.facts)
        week = await look_up_examples(session, restaurant_id, facts)

    words = WeeklyWords.model_validate(row.words) if row.words else None
    return WeeklyReport(
        id=row.id,
        created_at=row.created_at,
        now=facts.now,
        before=facts.before,
        not_read=facts.not_read,
        words_status=row.words_status,
        overall=words.overall if words else None,
        complaints=add_sentences(week.complaints, words.complaints if words else None),
        praise=add_sentences(week.praise, words.praise if words else None),
    )


def add_sentences(
    topics: list[TopicWithExamples], sentences: list[str] | None
) -> list[TopicInReport]:
    """The sentences were saved in the same order as the topics, and their number was checked."""
    if sentences is None:
        return [TopicInReport(**topic.model_dump(), sentence=None) for topic in topics]
    return [
        TopicInReport(**topic.model_dump(), sentence=sentence)
        for topic, sentence in zip(topics, sentences, strict=True)
    ]
