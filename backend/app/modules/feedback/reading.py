"""What the dashboard shows. Every method works only for the restaurant of the user."""

import base64
import binascii
from datetime import date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from app.core.db import Database
from app.core.errors import BadInput, NotFound
from app.modules.extraction.evidence import find_in_transcript
from app.modules.feedback import repository
from app.modules.feedback.schemas import (
    AudioLink,
    FeedbackDetail,
    FeedbackFilter,
    FeedbackInList,
    FeedbackPage,
    PointInDetail,
    PointInList,
)
from app.modules.restaurants.service import get_settings_of
from app.providers.interfaces import FileStorage

PAGE_SIZE = 20
LINK_WORKS_FOR = timedelta(minutes=5)


class FeedbackReader:
    def __init__(self, database: Database, storage: FileStorage) -> None:
        self._database = database
        self._storage = storage

    async def list(self, restaurant_id: UUID, wanted: FeedbackFilter) -> FeedbackPage:
        restaurant = await get_settings_of(self._database, restaurant_id)
        zone = ZoneInfo(restaurant.timezone)
        async with self._database.for_restaurant(restaurant_id) as session:
            # One more than we show. If it is there, a next page exists.
            rows = await repository.list_page(
                session,
                restaurant_id,
                wanted,
                since=start_of(wanted.from_day, zone),
                until=start_of(wanted.to_day, zone, days_later=1),
                after=read_cursor(wanted.cursor),
                limit=PAGE_SIZE + 1,
            )
            shown = rows[:PAGE_SIZE]
            points = await repository.points_of(session, restaurant_id, [row.id for row in shown])

        by_feedback: dict[UUID, list[PointInList]] = {row.id: [] for row in shown}
        for point in points:
            by_feedback[point.feedback_id].append(PointInList.model_validate(point))
        items = [
            FeedbackInList(
                id=row.id,
                created_at=row.created_at,
                status=row.status,
                tablet=row.tablet,
                summary=row.summary,
                points=by_feedback[row.id],
            )
            for row in shown
        ]
        has_more = len(rows) > PAGE_SIZE
        return FeedbackPage(
            items=items,
            next_cursor=write_cursor(shown[-1].created_at, shown[-1].id) if has_more else None,
        )

    async def detail(self, restaurant_id: UUID, feedback_id: UUID) -> FeedbackDetail:
        async with self._database.for_restaurant(restaurant_id) as session:
            row = await repository.find_detail(session, restaurant_id, feedback_id)
            if row is None:
                raise NotFound("feedback_not_found")
            points = await repository.points_of(session, restaurant_id, [feedback_id])

        transcript = row.transcript or ""
        return FeedbackDetail(
            id=row.id,
            created_at=row.created_at,
            status=row.status,
            tablet=row.tablet,
            summary=row.summary,
            audio_seconds=float(row.audio_seconds) if row.audio_seconds is not None else None,
            has_audio=row.audio_key is not None,
            transcript=transcript,
            points=[
                PointInDetail(
                    id=point.id,
                    category=point.category,
                    aspect=point.aspect,
                    sentiment=point.sentiment,
                    observation=point.observation,
                    evidence=point.evidence,
                    source=point.source,
                    place=find_in_transcript(point.evidence, transcript),
                )
                for point in points
            ],
        )

    async def audio_link(self, restaurant_id: UUID, feedback_id: UUID) -> AudioLink:
        """A link that works without a login, but only for some minutes."""
        async with self._database.for_restaurant(restaurant_id) as session:
            row = await repository.find_detail(session, restaurant_id, feedback_id)
        if row is None:
            raise NotFound("feedback_not_found")
        if row.audio_key is None:
            raise NotFound("audio_deleted")
        return AudioLink(url=await self._storage.link(row.audio_key, LINK_WORKS_FOR))


def start_of(day: date | None, zone: ZoneInfo, days_later: int = 0) -> datetime | None:
    """Midnight in the restaurant, not in UTC. In India a day starts 5.5 hours earlier."""
    if day is None:
        return None
    return datetime.combine(day + timedelta(days=days_later), time.min, tzinfo=zone)


def write_cursor(created_at: datetime, feedback_id: UUID) -> str:
    """The last row of this page. Page numbers would jump when new feedback arrives."""
    return base64.urlsafe_b64encode(f"{created_at.isoformat()}|{feedback_id}".encode()).decode()


def read_cursor(cursor: str | None) -> tuple[datetime, UUID] | None:
    if cursor is None:
        return None
    try:
        created_at, feedback_id = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        when = datetime.fromisoformat(created_at)
        if when.tzinfo is None:
            raise ValueError("no timezone")
        return when, UUID(feedback_id)
    except (ValueError, binascii.Error) as error:
        raise BadInput("bad_cursor") from error
