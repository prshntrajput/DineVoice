"""The two ways to search. Both get the same filters inside the query, never after it.

If we filtered later, the best 20 could all belong to the wrong month, and nothing would be left.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, and_, func, literal_column, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.extraction.schemas import Category, Sentiment
from app.modules.feedback.models import ObservationRow
from app.modules.search.models import Embedding

CANDIDATES = 20
# The usual number for RRF. It stops the first place from winning by too much.
RRF_CONSTANT = 60
ENGLISH: ColumnElement[str] = literal_column("'english'::regconfig")


@dataclass(frozen=True)
class Scope:
    """Where to look. The restaurant comes from the login, never from the question."""

    restaurant_id: UUID
    since: datetime | None = None
    until: datetime | None = None
    category: Category | None = None
    sentiment: Sentiment | None = None

    def conditions(self) -> list[ColumnElement[bool]]:
        found = [ObservationRow.restaurant_id == self.restaurant_id]
        if self.since:
            found.append(ObservationRow.feedback_at >= self.since)
        if self.until:
            found.append(ObservationRow.feedback_at < self.until)
        if self.category:
            found.append(ObservationRow.category == self.category)
        if self.sentiment:
            found.append(ObservationRow.sentiment == self.sentiment)
        return found


async def by_meaning(
    session: AsyncSession, scope: Scope, vector: list[float], model: str, max_distance: float
) -> list[UUID]:
    """The points with the closest meaning. This always finds something, so there is a limit for
    the distance: 0 is the same meaning, 1 is no connection."""
    distance = Embedding.embedding.cosine_distance(vector)
    found = await session.scalars(
        select(ObservationRow.id)
        .join(
            Embedding,
            and_(
                Embedding.observation_id == ObservationRow.id,
                Embedding.restaurant_id == scope.restaurant_id,
                Embedding.model == model,
            ),
        )
        .where(*scope.conditions(), distance <= max_distance)
        .order_by(distance, ObservationRow.id)
        .limit(CANDIDATES)
    )
    return list(found)


async def by_words(session: AsyncSession, scope: Scope, question: str) -> list[UUID]:
    """The points with all important words of the question, good for the name of a dish.
    Postgres ignores words like "the" and endings, so "waiters" also finds "waiter"."""
    words = func.plainto_tsquery(ENGLISH, question)
    found = await session.scalars(
        select(ObservationRow.id)
        .where(*scope.conditions(), ObservationRow.search_text.bool_op("@@")(words))
        .order_by(func.ts_rank(ObservationRow.search_text, words).desc(), ObservationRow.id)
        .limit(CANDIDATES)
    )
    return list(found)


def fuse(*rankings: Sequence[UUID]) -> list[UUID]:
    """Reciprocal Rank Fusion: only the places count, because the two scores can't be compared.
    A point that is in both lists moves up."""
    scores: dict[UUID, float] = defaultdict(float)
    for ranking in rankings:
        for place, point_id in enumerate(ranking, start=1):
            scores[point_id] += 1 / (RRF_CONSTANT + place)
    return sorted(scores, key=lambda point_id: scores[point_id], reverse=True)
