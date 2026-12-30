"""A made-up restaurant for the evals. It lives in one transaction that is never saved, so your
own data stays the same, and nobody can meet this restaurant in the dashboard."""

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import BaseModel
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from app.modules.extraction.schemas import Category, Sentiment
from app.modules.search.index import text_of
from app.providers.interfaces import Embedder
from app.tables import Device, Embedding, Feedback, ObservationRow, Restaurant, User
from evals.saved_vectors import SavedVectors

GOLDEN = Path(__file__).parent / "golden"


class MadeUpPoint(BaseModel):
    """What one customer said. Each customer says one thing, so counting by hand is easy."""

    id: str
    category: Category
    aspect: str
    sentiment: Sentiment
    days_ago: int
    observation: str


@dataclass(frozen=True)
class MadeUpCafe:
    connection: AsyncConnection
    restaurant_id: UUID
    user_id: UUID
    names: dict[UUID, str]  # ID of a point or of its feedback -> its name in the file


def load[Row: BaseModel](name: str, shape: type[Row]) -> list[Row]:
    lines = (GOLDEN / name).read_text(encoding="utf-8").splitlines()
    return [shape.model_validate_json(line) for line in lines]


@asynccontextmanager
async def made_up_cafe(
    database_url: str, embedder: Embedder, points: Sequence[MadeUpPoint], now: datetime
) -> AsyncIterator[MadeUpCafe]:
    vectors = await SavedVectors(embedder).of_texts(
        [text_of(point.aspect, point.observation) for point in points]
    )
    engine = create_async_engine(database_url)
    try:
        async with engine.connect() as connection:
            yield await save(connection, embedder.model, points, vectors, now)
            await connection.rollback()  # the restaurant disappears here
    finally:
        await engine.dispose()


async def save(
    connection: AsyncConnection,
    model: str,
    points: Sequence[MadeUpPoint],
    vectors: list[list[float]],
    now: datetime,
) -> MadeUpCafe:
    restaurant_id, device_id, user_id = uuid4(), uuid4(), uuid4()
    names: dict[UUID, str] = {}
    feedbacks, observations, embeddings = [], [], []
    for point, vector in zip(points, vectors, strict=True):
        point_id, feedback_id = uuid4(), uuid4()
        names |= {point_id: point.id, feedback_id: point.id}
        when = now - timedelta(days=point.days_ago)
        belongs = {"restaurant_id": restaurant_id}
        feedbacks.append(
            belongs
            | {
                "id": feedback_id,
                "device_id": device_id,
                "client_submission_id": uuid4(),
                "consent_version": "v1",
                "status": "done",
                "created_at": when,
            }
        )
        observations.append(
            belongs
            | {
                "id": point_id,
                "feedback_id": feedback_id,
                "evidence": point.observation,
                "feedback_at": when,
            }
            | point.model_dump(include={"category", "aspect", "sentiment", "observation"})
        )
        embeddings.append(
            belongs | {"observation_id": point_id, "model": model, "embedding": vector}
        )
    await connection.execute(insert(Restaurant).values(id=restaurant_id, name="Eval"))
    await connection.execute(
        insert(Device).values(id=device_id, restaurant_id=restaurant_id, name="Eval")
    )
    await connection.execute(
        insert(User).values(
            id=user_id,
            restaurant_id=restaurant_id,
            email=f"{user_id}@example.com",
            password_hash="nobody can log in with this",  # noqa: S106
            role="owner",
        )
    )
    await connection.execute(insert(Feedback), feedbacks)
    await connection.execute(insert(ObservationRow), observations)
    await connection.execute(insert(Embedding), embeddings)
    return MadeUpCafe(connection, restaurant_id, user_id, names)
