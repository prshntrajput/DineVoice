"""Making the vectors and searching, with a real Postgres. Only the AI is fake."""

import asyncio
import logging
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.db import Database
from app.core.errors import PermanentProviderError, TemporaryProviderError
from app.modules.feedback.points import PointFilter
from app.modules.search import index
from app.modules.search.index import SearchIndex, ask_for_missing_vectors
from app.modules.search.queries import Scope
from app.modules.search.schemas import SearchFilter
from app.modules.search.service import SearchService, search
from app.modules.usage.prices import PRICES
from app.providers.interfaces import JobQueue
from app.tables import AiUsage, Device, Embedding, Feedback, ObservationRow, Restaurant
from tests.fake_embedder import FakeEmbedder, vector_at
from tests.integration.conftest import OWNER_URL

pytestmark = pytest.mark.anyio

EVERYTHING = SearchFilter()
NOON = datetime(2026, 12, 15, 6, 30, tzinfo=UTC)  # 12:00 in India


def only(**wanted: Any) -> SearchFilter:
    return SearchFilter(points=PointFilter(**wanted))


class Cafe:
    """One restaurant with points. Each point has its place on the clock, see vector_at."""

    def __init__(self, owner: AsyncEngine, database: Database, embedder: FakeEmbedder) -> None:
        self.id = uuid4()
        self.feedback_id = uuid4()
        self.embedder = embedder
        self.index = SearchIndex(database, embedder)
        self.service = SearchService(database, embedder)
        self._owner = owner

    async def open(self) -> "Cafe":
        device = uuid4()
        async with self._owner.begin() as connection:
            await connection.execute(insert(Restaurant).values(id=self.id, name="Test"))
            await connection.execute(
                insert(Device).values(id=device, restaurant_id=self.id, name="T1")
            )
            await connection.execute(
                insert(Feedback).values(
                    id=self.feedback_id,
                    restaurant_id=self.id,
                    device_id=device,
                    client_submission_id=uuid4(),
                    consent_version="v1",
                )
            )
        return self

    async def add(
        self, observation: str, degrees: float = 90, copies: int = 1, **values: Any
    ) -> None:
        self.embedder.degrees[f"thing: {observation}"] = degrees
        row = {
            "restaurant_id": self.id,
            "feedback_id": self.feedback_id,
            "category": "other",
            "aspect": "thing",
            "sentiment": "neutral",
            "observation": observation,
            "evidence": "Something in Hindi",
            "feedback_at": NOON,
        }
        async with self._owner.begin() as connection:
            await connection.execute(insert(ObservationRow), [row | values] * copies)

    async def find(self, question: str, wanted: SearchFilter = EVERYTHING) -> list[str]:
        """The question itself points to 0 degrees."""
        self.embedder.degrees[question] = 0
        found = await self.service.find(self.id, question, wanted)
        return [point.observation for point in found]

    async def vectors(self) -> Sequence[Any]:
        """The truth: which point has a vector of which model."""
        async with self._owner.connect() as connection:
            rows = await connection.execute(
                select(ObservationRow.observation, Embedding.model)
                .join(Embedding, Embedding.observation_id == ObservationRow.id)
                .where(Embedding.restaurant_id == self.id)
                .order_by(ObservationRow.observation, Embedding.model)
            )
            return rows.all()


@pytest.fixture
def embedder(monkeypatch: pytest.MonkeyPatch) -> FakeEmbedder:
    for model in ("old-model", "new-model"):
        monkeypatch.setitem(PRICES, model, PRICES["gemini-embedding-2"])
    return FakeEmbedder()


@pytest.fixture
async def cafe(owner: AsyncEngine, database: Database, embedder: FakeEmbedder) -> Cafe:
    return await Cafe(owner, database, embedder).open()


# ---------- search ----------


async def test_the_closest_meaning_comes_first_and_far_points_never(cafe: Cafe) -> None:
    await cafe.add("Tea was cold", 30)
    await cafe.add("Music was loud", 80)
    await cafe.add("Coffee was cold", 10)
    await cafe.index.fill(cafe.id)

    assert await cafe.find("drinks not hot enough") == ["Coffee was cold", "Tea was cold"]


async def test_a_question_nobody_talked_about_finds_nothing(cafe: Cafe) -> None:
    await cafe.add("Coffee was cold", 80)
    await cafe.index.fill(cafe.id)
    assert await cafe.find("parking") == []


async def test_the_found_point_has_its_proof(cafe: Cafe) -> None:
    await cafe.add("Coffee was cold", 0, evidence="coffee ठंडी थी", category="drink_quality")
    await cafe.index.fill(cafe.id)
    cafe.embedder.degrees["coffee"] = 0

    (point,) = await cafe.service.find(cafe.id, "coffee", EVERYTHING)

    assert (point.evidence, point.category, point.feedback_id, point.feedback_at) == (
        "coffee ठंडी थी",
        "drink_quality",
        cafe.feedback_id,
        NOON,
    )


async def test_exact_words_find_a_point_without_a_vector(cafe: Cafe) -> None:
    await cafe.add("The dal makhani was creamy")
    await cafe.add("The dal was thin")
    await cafe.add("The waiter was rude")

    assert await cafe.find("Dal Makhani") == ["The dal makhani was creamy"]
    assert await cafe.find("the waiters") == ["The waiter was rude"]


async def test_a_point_found_in_both_ways_wins(cafe: Cafe) -> None:
    await cafe.add("The espresso was cold", 5)
    await cafe.add("The coffee was cold", 20)
    await cafe.index.fill(cafe.id)

    assert await cafe.find("coffee") == ["The coffee was cold", "The espresso was cold"]


async def test_never_more_than_eight(cafe: Cafe) -> None:
    await cafe.add("Coffee was cold", 0, copies=30)
    await cafe.index.fill(cafe.id)
    assert len(await cafe.find("coffee")) == 8


@pytest.mark.parametrize(
    "question", ["", "   ", "???", "'; DROP TABLE feedback; --", "a | b & !(c) <-> :*", "ठंडी \\ '"]
)
async def test_strange_questions_break_nothing(cafe: Cafe, question: str) -> None:
    await cafe.add("Coffee was cold", 80)
    await cafe.index.fill(cafe.id)
    assert await cafe.find(question) == []


async def test_days_are_counted_in_the_timezone_of_the_restaurant(cafe: Cafe) -> None:
    """In India the 15th starts at 18:30 UTC on the 14th."""
    for name, moment in {
        "last second of the 14th": datetime(2026, 12, 14, 18, 29, 59, tzinfo=UTC),
        "first second of the 15th": datetime(2026, 12, 14, 18, 30, tzinfo=UTC),
        "last second of the 15th": datetime(2026, 12, 15, 18, 29, 59, tzinfo=UTC),
        "first second of the 16th": datetime(2026, 12, 15, 18, 30, tzinfo=UTC),
    }.items():
        await cafe.add(name, 0, feedback_at=moment)
    await cafe.index.fill(cafe.id)
    the_15th = date(2026, 12, 15)

    def of_day(**days: date) -> SearchFilter:
        return SearchFilter(**cast(Any, days))

    one_day = await cafe.find("x", of_day(from_day=the_15th, to_day=the_15th))
    since = await cafe.find("x", of_day(from_day=the_15th))
    until = await cafe.find("x", of_day(to_day=the_15th))

    assert set(one_day) == {"first second of the 15th", "last second of the 15th"}
    assert set(since) == {*one_day, "first second of the 16th"}
    assert set(until) == {*one_day, "last second of the 14th"}


@pytest.mark.parametrize("has_vectors", [True, False], ids=["by meaning", "by words"])
async def test_filters_work_inside_the_search(cafe: Cafe, has_vectors: bool) -> None:
    """30 closer points in another category must not push the right one out."""
    await cafe.add("Coffee coffee coffee", 0, copies=30, category="price", sentiment="negative")
    await cafe.add("Coffee was cold", 30, category="drink_quality", sentiment="negative")
    await cafe.add("Coffee was great", 30, category="drink_quality", sentiment="positive")
    if has_vectors:
        await cafe.index.fill(cafe.id)
    question = "hot drinks" if has_vectors else "coffee"

    drinks = await cafe.find(question, only(categories=("drink_quality",)))
    praise = await cafe.find(question, only(sentiment="positive"))
    both = await cafe.find(question, only(categories=("price",), sentiment="positive"))

    assert (set(drinks), praise, both) == (
        {"Coffee was cold", "Coffee was great"},
        ["Coffee was great"],
        [],
    )


async def test_an_overview_shows_the_biggest_topics_first(cafe: Cafe) -> None:
    for number in range(5):
        when = NOON + timedelta(hours=number)
        await cafe.add(f"Coffee {number}", aspect="coffee", feedback_at=when)
    for number in range(3):
        await cafe.add(f"Tea {number}", aspect="tea", sentiment="negative")
    await cafe.add("Bill 0", aspect="bill")

    async def overview(wanted: SearchFilter) -> list[str]:
        return [p.observation for p in await cafe.service.overview(cafe.id, wanted)]

    everything = await overview(EVERYTHING)
    assert everything[:2] == ["Coffee 4", "Coffee 3"]
    assert [name.split()[0] for name in everything] == [
        *("Coffee", "Coffee", "Tea", "Tea", "Bill"),  # two of each topic, then the rest
        *("Coffee", "Coffee", "Tea"),
    ]
    assert len(await overview(only(sentiment="negative"))) == 3
    assert await overview(SearchFilter(to_day=date(2020, 1, 1))) == []
    assert cafe.embedder.calls == []


async def test_points_of_another_restaurant_are_never_found(
    cafe: Cafe, owner: AsyncEngine, database: Database, embedder: FakeEmbedder
) -> None:
    other = await Cafe(owner, database, embedder).open()
    await other.add("Coffee of the others", 0)
    await other.index.fill(other.id)
    await cafe.add("My coffee", 20)
    await cafe.index.fill(cafe.id)

    assert await cafe.find("coffee") == ["My coffee"]
    # This user sees all rows, so here only our own WHERE protects the others.
    async with AsyncSession(owner) as session:
        found = await search(session, Scope(cafe.id), "coffee", vector_at(0), embedder.model)
    assert len(found) == 1


async def test_vectors_of_another_model_are_not_compared(cafe: Cafe, database: Database) -> None:
    await cafe.add("Coffee was cold", 0)
    await SearchIndex(database, FakeEmbedder("old-model", cafe.embedder.degrees)).fill(cafe.id)
    assert await cafe.find("hot drinks") == []


async def test_a_question_is_paid_by_the_right_restaurant(cafe: Cafe, owner: AsyncEngine) -> None:
    await cafe.find("coffee")
    async with owner.connect() as connection:
        (usage,) = (await connection.execute(select(AiUsage))).all()
    assert (usage.restaurant_id, usage.step, usage.input_tokens, usage.ok) == (
        cafe.id,
        "search_question",
        10,
        True,
    )


async def test_a_problem_with_the_ai_is_not_shown_as_nothing_found(cafe: Cafe) -> None:
    cafe.embedder.error = TemporaryProviderError("embedder_unavailable")
    with pytest.raises(TemporaryProviderError):
        await cafe.find("coffee")


async def test_no_database_connection_is_held_while_the_ai_works(
    cafe: Cafe, app_engine: AsyncEngine
) -> None:
    held: list[int] = []

    async def look() -> None:
        held.append(cast(Any, app_engine.pool).checkedout())

    cafe.embedder.during = look
    await cafe.add("Coffee was cold", 0)
    await cafe.index.fill(cafe.id)
    await cafe.find("coffee")
    assert held == [0, 0]


# ---------- making the vectors ----------


async def test_only_missing_vectors_are_made(cafe: Cafe) -> None:
    await cafe.add("First")
    await cafe.index.fill(cafe.id)
    await cafe.index.fill(cafe.id)
    await cafe.add("Second")
    await cafe.index.fill(cafe.id)

    assert cafe.embedder.calls == [["thing: First"], ["thing: Second"]]


async def test_the_job_of_one_feedback_makes_only_its_vectors(cafe: Cafe) -> None:
    await cafe.add("First")
    await cafe.index.fill(cafe.id, uuid4())
    assert cafe.embedder.calls == []
    await cafe.index.fill(cafe.id, cafe.feedback_id)
    assert cafe.embedder.calls == [["thing: First"]]


async def test_ten_workers_at_once_make_one_vector_each(cafe: Cafe) -> None:
    await cafe.add("First")
    await cafe.add("Second")
    await asyncio.gather(*(cafe.index.fill(cafe.id) for _ in range(10)))
    assert [row.observation for row in await cafe.vectors()] == ["First", "Second"]


async def test_many_points_go_in_packs(cafe: Cafe) -> None:
    await cafe.add("Same words", copies=120)
    await cafe.index.fill(cafe.id)
    assert [len(call) for call in cafe.embedder.calls] == [50, 50, 20]
    assert len(await cafe.vectors()) == 120


async def test_one_run_has_an_end(cafe: Cafe, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(index, "POINTS_PER_CALL", 1)
    await cafe.add("Same words", copies=12)

    await cafe.index.fill(cafe.id)
    assert len(await cafe.vectors()) == 10
    await cafe.index.fill(cafe.id)
    assert len(await cafe.vectors()) == 12


@pytest.mark.parametrize(
    "error", [TemporaryProviderError("embedder_unavailable"), PermanentProviderError("bad_vectors")]
)
async def test_after_an_error_the_next_run_makes_the_rest(
    cafe: Cafe, caplog: pytest.LogCaptureFixture, error: Exception
) -> None:
    async def fail_from_the_second_call_on() -> None:
        cafe.embedder.error = error if len(cafe.embedder.calls) > 1 else None

    cafe.embedder.during = fail_from_the_second_call_on
    await cafe.add("Same words", copies=70)
    with caplog.at_level(logging.DEBUG):
        await cafe.index.fill(cafe.id)

    assert len(await cafe.vectors()) == 50
    assert f"restaurant_id={cafe.id} misses vectors" in caplog.text
    assert "Same words" not in caplog.text

    cafe.embedder.during = cafe.embedder.error = None
    await cafe.index.fill(cafe.id)
    assert len(await cafe.vectors()) == 70


async def test_a_point_disappears_while_the_ai_works(cafe: Cafe, owner: AsyncEngine) -> None:
    async def a_manager_deletes_one() -> None:
        async with owner.begin() as connection:
            await connection.execute(
                delete(ObservationRow).where(ObservationRow.observation == "Wrong")
            )

    await cafe.add("Wrong")
    await cafe.add("Right")
    cafe.embedder.during = a_manager_deletes_one
    await cafe.index.fill(cafe.id)
    assert [row.observation for row in await cafe.vectors()] == ["Right"]


async def test_a_deleted_point_takes_its_vector_with_it(cafe: Cafe, owner: AsyncEngine) -> None:
    await cafe.add("Coffee was cold")
    await cafe.index.fill(cafe.id)
    async with owner.begin() as connection:
        await connection.execute(delete(Feedback))
        assert await connection.scalar(select(func.count()).select_from(Embedding)) == 0


async def test_a_new_model_gets_its_own_vectors(cafe: Cafe, database: Database) -> None:
    """So the old ones still work until all new ones are ready."""
    await cafe.add("Coffee was cold")
    await cafe.index.fill(cafe.id)
    await SearchIndex(database, FakeEmbedder("new-model")).fill(cafe.id)
    assert [row.model for row in await cafe.vectors()] == ["gemini-embedding-2", "new-model"]


async def test_the_same_vector_comes_back(cafe: Cafe, owner: AsyncEngine) -> None:
    await cafe.add("Coffee was cold", 25)
    await cafe.index.fill(cafe.id)
    async with AsyncSession(owner) as session:
        saved = await session.scalar(select(Embedding.embedding))
    assert saved is not None
    assert list(saved) == pytest.approx(vector_at(25))


async def test_every_restaurant_is_asked_about_missing_vectors(
    cafe: Cafe, owner: AsyncEngine, database: Database, embedder: FakeEmbedder
) -> None:
    other = await Cafe(owner, database, embedder).open()

    class Queue:
        asked: list[UUID] = []

        async def add_missing_vectors(self, restaurant_id: UUID) -> None:
            self.asked.append(restaurant_id)

    queue = Queue()
    await ask_for_missing_vectors(database, cast(JobQueue, queue))
    assert set(queue.asked) == {cafe.id, other.id}


def test_the_worker_knows_the_job_for_vectors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", OWNER_URL)
    from app.core.queue import MAKE_VECTORS
    from app.worker import broker

    assert broker.find_task(MAKE_VECTORS) is not None


async def test_the_search_uses_the_index_for_words(owner: AsyncEngine) -> None:
    async with owner.begin() as connection:
        await connection.execute(text("SET LOCAL enable_seqscan = off"))
        plan = await connection.scalars(
            text(
                "EXPLAIN SELECT id FROM observations"
                " WHERE search_text @@ plainto_tsquery('english'::regconfig, 'coffee')"
            )
        )
        assert "ix_observations_search" in "\n".join(plan)
