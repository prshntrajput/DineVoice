from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Row, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.analytics.queries import IS_READ
from app.modules.extraction.schemas import Sentiment
from app.modules.feedback.models import Feedback, ObservationRow
from app.modules.reports.models import Report, WordsStatus
from app.modules.reports.schemas import Facts, WeeklyWords


async def find_week(
    session: AsyncSession, restaurant_id: UUID, from_day: date, to_day: date
) -> Report | None:
    found = await session.scalars(
        select(Report).where(
            Report.restaurant_id == restaurant_id,
            Report.period_start == from_day,
            Report.period_end == to_day,
        )
    )
    return found.one_or_none()


async def find(session: AsyncSession, restaurant_id: UUID, report_id: UUID) -> Report | None:
    found = await session.scalars(
        select(Report).where(Report.restaurant_id == restaurant_id, Report.id == report_id)
    )
    return found.one_or_none()


async def list_newest(session: AsyncSession, restaurant_id: UUID, limit: int) -> Sequence[Report]:
    found = await session.scalars(
        select(Report)
        .where(Report.restaurant_id == restaurant_id)
        .order_by(Report.period_start.desc())
        .limit(limit)
    )
    return found.all()


async def save_facts(
    session: AsyncSession, restaurant_id: UUID, facts: Facts, words_status: WordsStatus
) -> None:
    """If another job was faster, its report stays and ours is dropped."""
    await session.execute(
        insert(Report)
        .values(
            restaurant_id=restaurant_id,
            period_start=facts.now.from_day,
            period_end=facts.now.to_day,
            facts=facts.model_dump(mode="json"),
            words_status=words_status,
        )
        .on_conflict_do_nothing(index_elements=["restaurant_id", "period_start", "period_end"])
    )


async def save_words(
    session: AsyncSession,
    report: Report,
    words: WeeklyWords | None,
    prompt_version: str,
    model: str,
) -> None:
    """Without words, the AI has failed. Only the first answer counts."""
    status: WordsStatus = "done" if words else "failed"
    changes = {"words": words.model_dump(mode="json")} if words else {}
    await session.execute(
        update(Report)
        .where(
            Report.restaurant_id == report.restaurant_id,
            Report.id == report.id,
            Report.words_status == "waiting",
        )
        .values(words_status=status, prompt_version=prompt_version, model=model, **changes)
    )


async def newest_feedback_about(
    session: AsyncSession,
    restaurant_id: UUID,
    sentiment: Sentiment,
    aspect: str,
    *,
    since: datetime,
    until: datetime,
    limit: int,
) -> list[UUID]:
    """Each customer once, even if they said it three times."""
    found = await session.scalars(
        select(ObservationRow.feedback_id)
        .join(Feedback, Feedback.id == ObservationRow.feedback_id)
        .where(
            IS_READ,
            ObservationRow.restaurant_id == restaurant_id,
            ObservationRow.sentiment == sentiment,
            ObservationRow.aspect == aspect,
            ObservationRow.feedback_at >= since,
            ObservationRow.feedback_at < until,
        )
        .group_by(ObservationRow.feedback_id)
        .order_by(func.max(ObservationRow.feedback_at).desc(), ObservationRow.feedback_id)
        .limit(limit)
    )
    return list(found)


async def what_they_said(
    session: AsyncSession, restaurant_id: UUID, feedback_ids: list[UUID]
) -> Sequence[Row[UUID, datetime, str, str, str, str]]:
    """The good and bad points of these feedbacks. Deleted ones are simply not there."""
    found = await session.execute(
        select(
            ObservationRow.feedback_id,
            ObservationRow.feedback_at,
            ObservationRow.sentiment,
            ObservationRow.aspect,
            ObservationRow.observation,
            ObservationRow.evidence,
        )
        .where(
            ObservationRow.restaurant_id == restaurant_id,
            ObservationRow.feedback_id.in_(feedback_ids),
        )
        .order_by(ObservationRow.id)
    )
    return found.all()
