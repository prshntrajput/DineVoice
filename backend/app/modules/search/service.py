"""A question goes in, the points of customers that fit best come out."""

from collections.abc import Sequence
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.days import start_of
from app.core.db import Database
from app.modules.feedback.models import ObservationRow
from app.modules.restaurants.service import get_settings_of
from app.modules.search.queries import (
    Scope,
    by_meaning,
    by_words,
    examples_of_top_topics,
    fuse,
)
from app.modules.search.schemas import FoundPoint, SearchFilter
from app.modules.usage.meter import UsageMeter, UsageTable
from app.providers.interfaces import Embedder

BEST = 8
# 0 is the same meaning. Without a limit, a question about parking would find the closest eight
# points about something else. Chosen with "python -m evals.run_search --distances". Another model
# or another text for the vectors needs a new choice.
MAX_DISTANCE = 0.32


class SearchService:
    def __init__(self, database: Database, embedder: Embedder) -> None:
        self._database = database
        self._embedder = embedder

    async def find(
        self, restaurant_id: UUID, question: str, wanted: SearchFilter
    ) -> list[FoundPoint]:
        """The best 8, or fewer. An empty list means: nobody talked about this."""
        scope = await self._scope(restaurant_id, wanted)
        vector = await self._embed(restaurant_id, question)  # no transaction is open here
        async with self._database.for_restaurant(restaurant_id) as session:
            best = await search(session, scope, question, vector, self._embedder.model)
            return await load_points(session, restaurant_id, best)

    async def overview(self, restaurant_id: UUID, wanted: SearchFilter) -> list[FoundPoint]:
        """For a question about everything. No AI is needed to find these."""
        scope = await self._scope(restaurant_id, wanted)
        async with self._database.for_restaurant(restaurant_id) as session:
            best = await examples_of_top_topics(session, scope)
            return await load_points(session, restaurant_id, best[:BEST])

    async def _scope(self, restaurant_id: UUID, wanted: SearchFilter) -> Scope:
        zone = ZoneInfo((await get_settings_of(self._database, restaurant_id)).timezone)
        return Scope(
            restaurant_id,
            since=start_of(wanted.from_day, zone) if wanted.from_day else None,
            until=start_of(wanted.to_day, zone, days_later=1) if wanted.to_day else None,
            points=wanted.points,
        )

    async def _embed(self, restaurant_id: UUID, question: str) -> list[float]:
        usage = UsageMeter(UsageTable(self._database, restaurant_id))
        async with usage.measure(
            "search_question", self._embedder.provider, self._embedder.model
        ) as call:
            made = await self._embedder.embed_question(question)
            call.input_tokens = made.input_tokens
        return made.values[0]


async def search(
    session: AsyncSession,
    scope: Scope,
    question: str,
    vector: list[float],
    model: str,
    max_distance: float = MAX_DISTANCE,
) -> list[UUID]:
    """The evals call this too, so they measure the real search."""
    meaning = await by_meaning(session, scope, vector, model, max_distance)
    words = await by_words(session, scope, question)
    return fuse(meaning, words)[:BEST]


async def load_points(
    session: AsyncSession, restaurant_id: UUID, ids: Sequence[UUID]
) -> list[FoundPoint]:
    found = await session.scalars(
        select(ObservationRow).where(
            ObservationRow.restaurant_id == restaurant_id, ObservationRow.id.in_(ids)
        )
    )
    points = {row.id: FoundPoint.model_validate(row) for row in found}
    return [points[one] for one in ids if one in points]  # SQL gives them in any order
