"""Makes the points findable by meaning: one vector for each point.

There is only one question here: which points have no vector yet? So new feedback, old feedback,
a failed call and a new model are all the same case, and doing it twice changes nothing.
"""

import logging
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import Row, exists, select
from sqlalchemy.dialects.postgresql import insert

from app.core.db import Database
from app.core.errors import PermanentProviderError, TemporaryProviderError
from app.modules.feedback.models import ObservationRow
from app.modules.restaurants.service import list_restaurant_ids
from app.modules.search.models import Embedding
from app.modules.usage.meter import UsageMeter, UsageTable
from app.providers.interfaces import Embedder, JobQueue

logger = logging.getLogger(__name__)

# Google takes up to 100 texts in one call. But it also counts each text as one request, and the
# free tier allows 100 in a minute. A full call would only work when nobody else needs one.
POINTS_PER_CALL = 50
# A restaurant with very many old points gets the rest in the next run.
CALLS_PER_RUN = 10

Point = Row[UUID, str, str]


async def ask_for_missing_vectors(database: Database, jobs: JobQueue) -> None:
    for restaurant_id in await list_restaurant_ids(database):
        await jobs.add_missing_vectors(restaurant_id)


class SearchIndex:
    def __init__(self, database: Database, embedder: Embedder) -> None:
        self._database = database
        self._embedder = embedder

    async def fill(self, restaurant_id: UUID, feedback_id: UUID | None = None) -> None:
        """Make the missing vectors, of one feedback or of all.

        If Google has a problem, nothing breaks. The points only can't be found by meaning until
        the next run.
        """
        made = 0
        try:
            for _ in range(CALLS_PER_RUN):
                points = await self._without_vector(restaurant_id, feedback_id)
                if points:
                    vectors = await self._embed(restaurant_id, points)
                    await self._save(restaurant_id, points, vectors)
                    made += len(points)
                if len(points) < POINTS_PER_CALL:
                    break
        except (TemporaryProviderError, PermanentProviderError) as error:
            logger.warning("restaurant_id=%s misses vectors: code=%s", restaurant_id, error.code)
        if made:
            logger.info("restaurant_id=%s got %s new vectors", restaurant_id, made)

    async def _without_vector(
        self, restaurant_id: UUID, feedback_id: UUID | None
    ) -> Sequence[Point]:
        has_vector = exists().where(
            Embedding.observation_id == ObservationRow.id,
            Embedding.restaurant_id == restaurant_id,
            Embedding.model == self._embedder.model,
        )
        wanted = (
            select(ObservationRow.id, ObservationRow.aspect, ObservationRow.observation)
            .where(ObservationRow.restaurant_id == restaurant_id, ~has_vector)
            .order_by(ObservationRow.feedback_at.desc())  # new feedback is asked about first
            .limit(POINTS_PER_CALL)
        )
        if feedback_id:
            wanted = wanted.where(ObservationRow.feedback_id == feedback_id)
        async with self._database.for_restaurant(restaurant_id) as session:
            return (await session.execute(wanted)).all()

    async def _embed(self, restaurant_id: UUID, points: Sequence[Point]) -> list[list[float]]:
        usage = UsageMeter(UsageTable(self._database, restaurant_id))
        async with usage.measure(
            "embedding", self._embedder.provider, self._embedder.model
        ) as call:
            made = await self._embedder.embed_texts(
                [text_of(p.aspect, p.observation) for p in points]
            )
            call.input_tokens = made.input_tokens
        return made.values

    async def _save(
        self, restaurant_id: UUID, points: Sequence[Point], vectors: list[list[float]]
    ) -> None:
        by_id = dict(zip([point.id for point in points], vectors, strict=True))
        async with self._database.for_restaurant(restaurant_id) as session:
            # A manager may have replaced a point while Google was working. The lock makes sure
            # that the others stay until we are finished.
            still_there = await session.scalars(
                select(ObservationRow.id)
                .where(ObservationRow.restaurant_id == restaurant_id, ObservationRow.id.in_(by_id))
                .with_for_update(key_share=True, read=True)
            )
            rows = [
                {
                    "observation_id": point_id,
                    "restaurant_id": restaurant_id,
                    "model": self._embedder.model,
                    "embedding": by_id[point_id],
                }
                for point_id in still_there
            ]
            if rows:
                await session.execute(insert(Embedding).on_conflict_do_nothing(), rows)


def text_of(aspect: str, observation: str) -> str:
    """Short and in English, also if the customer spoke Hindi. A change here needs new vectors."""
    return f"{aspect}: {observation}"
