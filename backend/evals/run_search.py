"""Measures how good the search is, with real vectors. The first run needs a few minutes.

uv run python -m evals.run_search                    by meaning, by words, and both together
uv run python -m evals.run_search --distances        other limits for the distance, to choose one
uv run python -m evals.run_search --split test       only the questions we never tune with

The made-up points live in one transaction that is never saved, so your database stays the same.
"""

import argparse
import asyncio
import sys
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.extraction.schemas import Category, Sentiment
from app.modules.search.index import text_of
from app.modules.search.queries import Scope, by_meaning, by_words
from app.modules.search.service import BEST, MAX_DISTANCE, search
from app.providers.gemini_embedder import create_embedder
from app.providers.interfaces import Embedder
from app.tables import Device, Embedding, Feedback, ObservationRow, Restaurant
from evals.metrics import recall_at, reciprocal_rank
from evals.saved_vectors import SavedVectors

GOLDEN = Path(__file__).parent / "golden"
DISTANCES = [0.20, 0.24, 0.28, 0.30, 0.32, 0.34, 0.36, 0.40, 0.50, 1.0]

Split = Literal["dev", "test"]


class MadeUpPoint(BaseModel):
    id: str
    category: Category
    aspect: str
    sentiment: Sentiment
    days_ago: int
    observation: str


class QuestionFilter(BaseModel):
    category: Category | None = None
    sentiment: Sentiment | None = None
    last_days: int | None = None


class Question(BaseModel):
    """No expected points means: nobody talked about this, so the search must find nothing."""

    id: str
    kind: Literal["meaning", "words", "hindi", "filter", "nothing"]
    split: Split
    question: str
    filter: QuestionFilter
    expected: list[str]


@dataclass(frozen=True)
class Asked:
    question: Question
    vector: list[float]
    scope: Scope


# One way to search: it gets a question and gives back the names of the points, best first.
Way = Callable[[Asked], Awaitable[list[str]]]


@dataclass(frozen=True)
class Result:
    question: Question
    found: list[str]


@dataclass(frozen=True)
class Marks:
    recall: float
    rank: float
    quiet: float  # part of the questions without an answer where nothing was found


def load[Row: BaseModel](name: str, shape: type[Row]) -> list[Row]:
    lines = (GOLDEN / name).read_text(encoding="utf-8").splitlines()
    return [shape.model_validate_json(line) for line in lines]


def average(numbers: Sequence[float]) -> float:
    return sum(numbers) / len(numbers) if numbers else 0.0


def mark(results: Sequence[Result]) -> Marks:
    with_answer = [r for r in results if r.question.expected]
    without = [r for r in results if not r.question.expected]
    return Marks(
        recall=average([recall_at(BEST, r.question.expected, r.found) for r in with_answer]),
        rank=average([reciprocal_rank(r.question.expected, r.found) for r in with_answer]),
        quiet=average([float(not r.found) for r in without]),
    )


async def save_points(
    session: AsyncSession, points: list[MadeUpPoint], vectors: list[list[float]], model: str
) -> tuple[UUID, dict[UUID, str]]:
    """Gives back the made-up restaurant and the name of each point."""
    restaurant, device, feedback = uuid4(), uuid4(), uuid4()
    now = datetime.now(UTC)
    ids = [uuid4() for _ in points]
    await session.execute(insert(Restaurant).values(id=restaurant, name="Search eval"))
    await session.execute(
        insert(Device).values(id=device, restaurant_id=restaurant, name="Search eval")
    )
    await session.execute(
        insert(Feedback).values(
            id=feedback,
            restaurant_id=restaurant,
            device_id=device,
            client_submission_id=uuid4(),
            consent_version="eval",
        )
    )
    await session.execute(
        insert(ObservationRow),
        [
            {
                "id": point_id,
                "restaurant_id": restaurant,
                "feedback_id": feedback,
                "evidence": point.observation,
                "feedback_at": now - timedelta(days=point.days_ago),
                **point.model_dump(include={"category", "aspect", "sentiment", "observation"}),
            }
            for point_id, point in zip(ids, points, strict=True)
        ],
    )
    await session.execute(
        insert(Embedding),
        [
            {
                "observation_id": point_id,
                "restaurant_id": restaurant,
                "model": model,
                "embedding": vector,
            }
            for point_id, vector in zip(ids, vectors, strict=True)
        ],
    )
    return restaurant, {point_id: point.id for point_id, point in zip(ids, points, strict=True)}


def scope_of(question: Question, restaurant_id: UUID) -> Scope:
    wanted = question.filter
    since = datetime.now(UTC) - timedelta(days=wanted.last_days) if wanted.last_days else None
    return Scope(restaurant_id, since, None, wanted.category, wanted.sentiment)


async def ask_all(asked: list[Asked], way: Way) -> list[Result]:
    return [Result(one.question, await way(one)) for one in asked]


def print_line(name: str, marks: Marks) -> None:
    print(f"{name:<22}{marks.recall:>10.2f}{marks.rank:>8.2f}{marks.quiet:>13.2f}")


def print_kinds(results: dict[str, list[Result]]) -> None:
    kinds = sorted({r.question.kind for r in results["both"] if r.question.expected})
    print(f"\n{f'recall@{BEST} by kind':<22}" + "".join(f"{kind:>10}" for kind in kinds))
    for name, some in results.items():
        line = [mark([r for r in some if r.question.kind == kind]).recall for kind in kinds]
        print(f"{name:<22}" + "".join(f"{number:>10.2f}" for number in line))


def print_mistakes(results: list[Result]) -> None:
    print("\nnot perfect with both:")
    for result in results:
        expected, found = set(result.question.expected), result.found
        if expected - set(found) or (not expected and found):
            missed = " ".join(sorted(expected - set(found))) or "-"
            print(f"  {result.question.id:<12}{result.question.question}")
            print(f"{'':<14}missed: {missed}   found: {' '.join(found)}")


async def run(database_url: str, embedder: Embedder, split: Split | None, limits: bool) -> None:
    points = load("points_v1.jsonl", MadeUpPoint)
    questions = [one for one in load("questions_v1.jsonl", Question) if split in (None, one.split)]
    print(f"{len(points)} points, {len(questions)} questions, model {embedder.model}", flush=True)
    saved = SavedVectors(embedder)
    vectors = await saved.of_texts([text_of(point.aspect, point.observation) for point in points])
    question_vectors = await saved.of_questions([one.question for one in questions])

    engine = create_async_engine(database_url)
    try:
        async with AsyncSession(engine) as session:
            restaurant_id, names = await save_points(session, points, vectors, embedder.model)
            asked = [
                Asked(question, vector, scope_of(question, restaurant_id))
                for question, vector in zip(questions, question_vectors, strict=True)
            ]

            async def meaning(one: Asked) -> list[str]:
                found = await by_meaning(
                    session, one.scope, one.vector, embedder.model, MAX_DISTANCE
                )
                return [names[point] for point in found[:BEST]]

            async def words(one: Asked) -> list[str]:
                found = await by_words(session, one.scope, one.question.question)
                return [names[point] for point in found[:BEST]]

            def both(max_distance: float) -> Way:
                async def way(one: Asked) -> list[str]:
                    found = await search(
                        session,
                        one.scope,
                        one.question.question,
                        one.vector,
                        embedder.model,
                        max_distance,
                    )
                    return [names[point] for point in found]

                return way

            print(f"\n{'':<22}{f'recall@{BEST}':>10}{'MRR':>8}{'kept quiet':>13}")
            if limits:
                for limit in DISTANCES:
                    print_line(f"both, up to {limit:.2f}", mark(await ask_all(asked, both(limit))))
                return
            ways = {"by meaning": meaning, "by words": words, "both": both(MAX_DISTANCE)}
            results = {name: await ask_all(asked, way) for name, way in ways.items()}
            for name, some in results.items():
                print_line(name, mark(some))
            print_kinds(results)
            print_mistakes(results["both"])
            # No commit: the made-up restaurant disappears here.
    finally:
        await engine.dispose()


def main() -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Ask made-up questions about made-up points.")
    parser.add_argument("--split", choices=["dev", "test"])
    parser.add_argument("--distances", action="store_true", help="compare limits")
    args = parser.parse_args()
    if settings.migration_database_url is None:
        print("Set MIGRATION_DATABASE_URL first. See .env.example", file=sys.stderr)
        return 1
    try:
        asyncio.run(
            run(
                str(settings.migration_database_url),
                create_embedder(settings),
                args.split,
                args.distances,
            )
        )
    except AppError as error:
        print(f"stopped: {error.code}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
