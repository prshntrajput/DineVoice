"""The owner's assistant with a real Postgres and Redis. Only the AI is made up."""

import asyncio
import logging
import random
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import Settings
from app.core.db import Database
from app.core.errors import PermanentProviderError, TemporaryProviderError
from app.core.rate_limit import RateLimiter
from app.main import app
from app.modules.assistant.nodes import AssistantNodes
from app.modules.assistant.planner import Planner
from app.modules.assistant.service import Assistant
from app.modules.assistant.writer import AnswerWriter, SourcedPoint, WrittenAnswer
from app.modules.search.index import SearchIndex
from app.modules.search.service import SearchService
from app.modules.usage.budget import DailyBudget
from app.providers.interfaces import LlmAnswer
from app.tables import AiUsage, AssistantLog
from tests.fake_embedder import FakeEmbedder
from tests.integration.conftest import error_code, from_ip, log_in
from tests.integration.test_dashboard import COFFEE, SERVICE, add, ids
from tests.unit.test_assistant import plan
from tests.unit.test_extraction_service import FakeLlm

pytestmark = pytest.mark.anyio

INDIA = ZoneInfo("Asia/Kolkata")
BILL = ("waiting_time", "bill", "negative", "The bill took 30 minutes.", "थी")
COFFEE_PRICE = ("price", "coffee", "negative", "The coffee is expensive.", "coffee")
FILTER_COFFEE = ("drink_quality", "filter coffee", "positive", "Great filter coffee.", "coffee")
ABOUT_COFFEE = plan(
    full_question="Why do customers complain about the coffee?",
    route="reasons",
    search_text="coffee",
    sentiment="negative",
)
TALK = "11111111-0000-0000-0000-000000000000"


def noon(days_ago: int) -> datetime:
    day = datetime.now(INDIA).date() - timedelta(days=days_ago)
    return datetime.combine(day, time(12), tzinfo=INDIA)


def says(*points: tuple[str, list[int]]) -> WrittenAnswer:
    return WrittenAnswer(
        answers_question=bool(points),
        points=[SourcedPoint(text=text, sources=sources) for text, sources in points],
    )


COLD = says(("Customers said that the coffee was cold.", [1]))
FAKE = says(("Customers said that the coffee was cold.", [99]))


class Desk:
    """The assistant with made-up AI. `prepare` says what the AI will answer."""

    def __init__(self, client: httpx.AsyncClient, database: Database, limiter: RateLimiter) -> None:
        self.client = client
        self.database = database
        self.embedder = FakeEmbedder()
        self._limiter = limiter
        self.prepare()

    def prepare(self, *answers: BaseModel | str | Exception, llm: FakeLlm | None = None) -> None:
        self.llm = llm or FakeLlm(*answers)
        nodes = AssistantNodes(
            self.database,
            Planner(self.llm, "plan_v1"),
            SearchService(self.database, self.embedder),
            AnswerWriter(self.llm, "answer_v1"),
        )
        self.assistant = Assistant(
            self.database, self._limiter, nodes, DailyBudget(self.database, Decimal(200))
        )
        app.state.assistant = self.assistant

    async def index(self, restaurant_id: UUID) -> None:
        """Everything in these tests has a similar meaning, except for the bill."""
        for topic, _, _, words, _ in (COFFEE, COFFEE_PRICE, FILTER_COFFEE, SERVICE):
            self.embedder.degrees[f"{topic}: {words}"] = 0
        for _, aspect, _, words, _ in (COFFEE, COFFEE_PRICE, FILTER_COFFEE):
            self.embedder.degrees[f"{aspect}: {words}"] = 10
        self.embedder.degrees["coffee"] = 0
        await SearchIndex(self.database, self.embedder).fill(restaurant_id)

    async def post(self, question: str = "?", talk: str = TALK) -> httpx.Response:
        return await self.client.post(
            "/assistant/ask", json={"question": question, "conversation_id": talk}
        )

    async def ask(self, question: str = "?", talk: str = TALK) -> dict[str, Any]:
        answer = await self.post(question, talk)
        assert answer.status_code == 200, answer.text
        result: dict[str, Any] = answer.json()
        return result


@pytest.fixture
async def desk(boss: httpx.AsyncClient, database: Database) -> Desk:
    return Desk(boss, database, app.state.assistant._limiter)


async def restaurant(owner: AsyncEngine, name: str = "My Cafe") -> UUID:
    async with owner.connect() as connection:
        found = await connection.scalar(
            text("SELECT id FROM restaurants WHERE name = :name"), {"name": name}
        )
    assert isinstance(found, UUID)
    return found


# ---------- numbers ----------


async def test_every_number_is_the_same_as_a_hand_count(desk: Desk, owner: AsyncEngine) -> None:
    chance = random.Random(8)  # noqa: S311 (the same data in every run)
    kinds = [COFFEE, COFFEE_PRICE, FILTER_COFFEE, SERVICE, BILL]
    everything: list[tuple[date, bool, Sequence[tuple[str, ...]], str]] = []
    await add(owner, at=noon(1))  # this customer said nothing useful
    everything.append((noon(1).date(), True, [], ""))
    for _ in range(50):
        ago, said = chance.randrange(70), chance.choices(kinds, k=chance.randrange(4))
        status = chance.choice(["done", "done", "done", "needs_review"])
        feedback_id = await add(owner, *said, at=noon(ago), status=status)
        everything.append((noon(ago).date(), status == "done", said, feedback_id))
    today = noon(0).date()
    first_of_month = today.replace(day=1)
    days: dict[str, tuple[date, date]] = {
        "last_7_days": (today - timedelta(days=6), today),
        "last_30_days": (today - timedelta(days=29), today),
        "this_month": (first_of_month, today),
        "yesterday": (today - timedelta(days=1), today - timedelta(days=1)),
        "all_time": (min(day for day, *_ in everything), today),
    }
    wishes: list[dict[str, Any]] = [
        {},
        {"sentiment": "negative"},
        {"topics": ["coffee", "filter coffee"]},
        {"topics": ["coffee"], "sentiment": "positive"},
        {"categories": ["price", "waiting_time"], "sentiment": "negative"},
    ]
    for number, (period, (first, last)) in enumerate(days.items()):
        wanted = wishes[number]
        desk.prepare(plan(period=period, **wanted))
        answer = await desk.ask()

        def fits(point: tuple[str, ...], wanted: dict[str, Any] = wanted) -> bool:
            return (
                wanted.get("sentiment") in (None, point[2])
                and (not wanted.get("topics") or point[1] in wanted["topics"])
                and (not wanted.get("categories") or point[0] in wanted["categories"])
            )

        read = [one for one in everything if one[1] and first <= one[0] <= last]
        behind = {
            feedback_id for _, _, said, feedback_id in read if any(fits(point) for point in said)
        }
        # "How many customers?" also counts the ones who said nothing useful.
        expected = len(behind) if wanted else len(read)
        now = answer["numbers"]["now"]
        assert (now["matching"], now["feedbacks"]) == (expected, len(read)), period
        assert (now["from_day"], now["to_day"]) == (str(first), str(last))

        if wanted:  # the list behind the number has exactly these customers
            link = {"aspect": wanted.get("topics", []), "category": wanted.get("categories", [])}
            if "sentiment" in wanted:
                link["sentiment"] = wanted["sentiment"]
            days_shown = {"from_day": str(first), "to_day": str(last)}
            assert set(await ids(desk.client, status="done", **days_shown, **link)) == behind


async def test_a_day_starts_at_midnight_in_india(desk: Desk, owner: AsyncEngine) -> None:
    yesterday = noon(1).replace(hour=0)
    minute, day = timedelta(minutes=1), timedelta(days=1)
    for first_minute, customers in ((yesterday, 3), (yesterday - day, 2)):
        for _ in range(customers - 1):
            await add(owner, COFFEE, at=first_minute)
        await add(owner, COFFEE, at=first_minute + day - minute)
    await add(owner, COFFEE, at=yesterday + day)  # today
    await add(owner, COFFEE, at=yesterday - day - minute)

    desk.prepare(plan(period="yesterday", sentiment="negative", show="top_topics"))
    numbers = (await desk.ask())["numbers"]

    days = [(numbers[part]["from_day"], numbers[part]["to_day"]) for part in ("now", "before")]
    dates = [str(yesterday.date()), str((yesterday - day).date())]
    assert days == [(date, date) for date in dates]
    assert (numbers["now"]["matching"], numbers["before"]["matching"]) == (3, 2)
    assert numbers["top_topics"] == [{"name": "coffee", "now": 3, "before": 2}]


async def test_top_topics_areas_and_days(desk: Desk, owner: AsyncEngine) -> None:
    await add(owner, COFFEE, COFFEE, BILL, at=noon(0))
    await add(owner, COFFEE_PRICE, at=noon(2))
    await add(owner, SERVICE, at=noon(2))
    await add(owner, COFFEE, at=noon(8))
    await add(owner, at=noon(1))  # said nothing useful, but was there
    negative = {"sentiment": "negative", "period": "last_7_days"}

    desk.prepare(*(plan(show=s, **negative) for s in ("top_topics", "by_category", "by_day")))
    topics, areas, by_day = [(await desk.ask())["numbers"] for _ in range(3)]

    assert topics["top_topics"] == [
        {"name": "coffee", "now": 2, "before": 1},
        {"name": "bill", "now": 1, "before": 0},
    ]
    assert areas["by_category"] == [
        {"name": "drink_quality", "now": 1},
        {"name": "price", "now": 1},
        {"name": "waiting_time", "now": 1},
    ]
    assert [(day["matching"], day["feedbacks"]) for day in by_day["by_day"]] == [
        *[(0, 0)] * 4,
        (1, 2),
        (0, 1),
        (1, 1),
    ]
    assert (topics["now"]["matching"], topics["before"]["matching"]) == (2, 1)

    desk.prepare(plan(show="by_day", period="last_7_days"))
    everybody = (await desk.ask())["numbers"]["by_day"]
    assert [day["matching"] for day in everybody] == [0, 0, 0, 0, 2, 1, 1]


async def test_no_feedback_at_all(desk: Desk) -> None:
    desk.prepare(plan(period="all_time"), plan(show="by_day"), plan(route="reasons"))
    for _ in range(3):
        assert (await desk.ask())["outcome"] == "no_feedback"


async def test_a_number_never_goes_through_the_ai(desk: Desk, owner: AsyncEngine) -> None:
    for _ in range(3):
        await add(owner, COFFEE, at=noon(1))
    await desk.index(await restaurant(owner))
    desk.prepare(ABOUT_COFFEE.model_copy(update={"route": "both", "topics": ["coffee"]}), COLD)

    answer = await desk.ask("How many, and why?")

    assert answer["numbers"]["now"]["matching"] == 3
    _, message = desk.llm.messages
    assert "3 " not in message.replace("3. ", "")

    desk.prepare(ABOUT_COFFEE.model_copy(update={"route": "both", "topics": ["coffee"]}), says())
    answer = await desk.ask("How many, and why?")
    assert (answer["outcome"], answer["no_reasons"]) == ("answered", True)  # the number is enough


async def test_a_thing_without_a_topic_gets_no_number(desk: Desk, owner: AsyncEngine) -> None:
    await add(owner, COFFEE, at=noon(1))
    desk.prepare(plan(search_text="parking"))
    answer = await desk.ask("How many people talked about parking?")
    assert (answer["outcome"], answer["numbers"]) == ("no_feedback", None)
    assert answer["could_not_count"] is True


# ---------- reasons ----------


async def test_every_sentence_has_its_proof(desk: Desk, owner: AsyncEngine) -> None:
    cold = await add(owner, COFFEE, at=noon(1))
    await add(owner, BILL, at=noon(1))
    await add(owner, FILTER_COFFEE, at=noon(1))  # praise, and the question is about complaints
    await add(owner, COFFEE, at=noon(40))  # too old
    await desk.index(await restaurant(owner))
    desk.prepare(ABOUT_COFFEE, COLD)

    answer = await desk.ask("why?")

    assert answer["outcome"] == "answered"
    assert answer["points"] == [{"text": COLD.points[0].text, "sources": [1]}]
    (source,) = answer["sources"]
    assert (source["number"], source["feedback_id"]) == (1, cold)
    assert (source["evidence"], source["sentiment"]) == ("coffee ठंडी थी", "negative")
    # The second step gets the full question and not the "why?" that nobody could understand.
    assert "Why do customers complain about the coffee?" in desk.llm.messages[1]


async def test_a_question_about_everything_needs_no_search_text(
    desk: Desk, owner: AsyncEngine
) -> None:
    await add(owner, COFFEE, BILL, at=noon(1))
    await add(owner, COFFEE, at=noon(2))
    desk.prepare(plan(route="reasons", sentiment="negative"), COLD)
    answer = await desk.ask("Why are people unhappy?")
    assert [source["aspect"] for source in answer["sources"]] == ["coffee", "coffee", "bill"]
    assert desk.embedder.calls == []


async def test_nothing_found_means_no_question_to_the_ai(desk: Desk, owner: AsyncEngine) -> None:
    await add(owner, BILL, at=noon(1))
    await desk.index(await restaurant(owner))
    desk.prepare(ABOUT_COFFEE)
    answer = await desk.ask()
    assert (answer["outcome"], answer["sources"]) == ("no_feedback", [])
    assert len(desk.llm.messages) == 1


async def test_found_points_that_do_not_answer_are_not_shown(
    desk: Desk, owner: AsyncEngine
) -> None:
    await add(owner, COFFEE, at=noon(1))
    await desk.index(await restaurant(owner))
    desk.prepare(ABOUT_COFFEE, says())
    answer = await desk.ask()
    assert (answer["outcome"], answer["points"], answer["sources"]) == ("no_feedback", [], [])


async def test_a_fake_source_never_reaches_the_owner(desk: Desk, owner: AsyncEngine) -> None:
    await add(owner, COFFEE, at=noon(1))
    await desk.index(await restaurant(owner))

    desk.prepare(ABOUT_COFFEE, FAKE, COLD)
    assert (await desk.ask())["points"][0]["sources"] == [1]
    assert "there is no note 99" in desk.llm.messages[2]

    desk.prepare(ABOUT_COFFEE, FAKE, "Not JSON.", FAKE, COLD)
    answer = await desk.ask()
    assert (answer["outcome"], answer["points"]) == ("only_sources", [])
    assert [source["aspect"] for source in answer["sources"]] == ["coffee"]
    assert len(desk.llm.messages) == 4  # one plan, three texts, and no fourth one


async def test_not_understood_and_not_our_topic(desk: Desk, owner: AsyncEngine) -> None:
    await add(owner, COFFEE, at=noon(1))
    desk.prepare(plan(topics=["pizza"]), "Not JSON.", plan(topics=["pizza"]))
    assert (await desk.ask())["outcome"] == "not_understood"
    assert '"pizza" is not in' in desk.llm.messages[1]

    desk.prepare(plan(route="not_about_feedback"))
    answer = await desk.ask("Write me a poem")
    assert answer == {
        "outcome": "not_about_feedback",
        "from_day": None,
        "to_day": None,
        "numbers": None,
        "could_not_count": False,
        "no_reasons": False,
        "points": [],
        "sources": [],
    }


# ---------- two restaurants ----------


async def test_the_same_question_in_two_restaurants(desk: Desk, owner: AsyncEngine) -> None:
    mine = await add(owner, COFFEE, at=noon(1))
    async with from_ip("10.0.0.2") as other:
        await log_in(other, "Other Cafe", "other@example.com", "owner")
        for name in ("My Cafe", "Other Cafe"):
            await desk.index(await restaurant(owner, name))
        both = ABOUT_COFFEE.model_copy(update={"route": "both", "topics": ["coffee"]})
        desk.prepare(both, COLD, both.model_copy(update={"topics": []}))

        answer = await desk.ask()
        desk.client = other
        nothing = await desk.ask()

    assert [source["feedback_id"] for source in answer["sources"]] == [mine]
    assert (nothing["outcome"], nothing["numbers"], nothing["sources"]) == ("no_feedback", None, [])
    assert "coffee" in desk.llm.messages[0]
    assert "<topics>\n</topics>" in desk.llm.messages[2]  # not even the names of topics


# ---------- conversation ----------


async def test_a_follow_up_knows_the_last_three_questions(desk: Desk, owner: AsyncEngine) -> None:
    desk.prepare(*[plan(sentiment="negative")] * 5)
    for number in range(1, 6):
        await desk.ask(f"question {number}")
    last = desk.llm.messages[-1]
    assert [f"Question: question {n}" in last for n in range(1, 5)] == [False, True, True, True]
    assert last.index("question 2") < last.index("question 3") < last.index("question 4")
    assert '"sentiment":"negative"' in last


async def test_a_conversation_belongs_to_one_person(desk: Desk) -> None:
    desk.prepare(*[plan()] * 4)
    await desk.ask("my secret question")
    await desk.ask("new talk", talk=str(uuid4()))
    async with from_ip("10.0.0.2") as other:
        await log_in(other, "My Cafe", "manager@example.com", "manager")
        desk.client = other
        await desk.ask("a colleague with the same ID")
    assert [("my secret" in message) for message in desk.llm.messages] == [True, False, False]


async def test_a_refused_question_is_not_remembered(desk: Desk) -> None:
    desk.prepare(plan(route="not_about_feedback"), plan())
    await desk.ask("a poem please")
    await desk.ask("how many complaints?")
    assert "poem" not in desk.llm.messages[1]


# ---------- what we save ----------


async def test_the_log_has_ids_and_no_customer_words(
    desk: Desk, owner: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    feedback_id = await add(owner, COFFEE, COFFEE_PRICE, at=noon(1))
    await desk.index(await restaurant(owner))
    desk.prepare(ABOUT_COFFEE, COLD)
    with caplog.at_level(logging.DEBUG):
        await desk.ask("why the coffee?")

    async with owner.connect() as connection:
        (log,) = (await connection.execute(select(AssistantLog))).all()
        steps = await connection.scalars(select(AiUsage.step).order_by(AiUsage.id))
        assert list(steps)[-3:] == ["assistant_plan", "search_question", "assistant_answer"]
    assert (log.question, log.outcome) == ("why the coffee?", "answered")
    assert log.feedback_ids == [UUID(feedback_id)]
    saved = str(log)
    assert "cold" not in saved and "ठंडी" not in saved
    assert "why the coffee" not in caplog.text and "ठंडी" not in caplog.text


async def test_a_removed_manager_leaves_only_the_question(
    desk: Desk, owner: AsyncEngine, boss: httpx.AsyncClient
) -> None:
    desk.prepare(plan())
    async with from_ip("10.0.0.2") as other:
        await log_in(other, "My Cafe", "manager@example.com", "manager")
        desk.client = other
        await desk.ask("how many?")
    (manager,) = (await boss.get("/managers")).json()
    assert (await boss.delete(f"/managers/{manager['id']}")).status_code == 204
    async with owner.connect() as connection:
        (log,) = (await connection.execute(select(AssistantLog))).all()
    assert (log.question, log.user_id) == ("how many?", None)


# ---------- limits and problems ----------


async def test_ten_questions_in_a_minute(desk: Desk) -> None:
    desk.prepare(*[plan()] * 12)
    answers = await asyncio.gather(*(desk.post() for _ in range(12)))
    assert sorted(answer.status_code for answer in answers) == [200] * 10 + [429] * 2
    assert len(desk.llm.messages) == 10  # the others cost nothing
    refused = await desk.post()
    assert error_code(refused) == (429, "rate_limited")
    assert 1 <= int(refused.headers["retry-after"]) <= 60


async def test_one_restaurant_has_a_limit_for_the_day(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    counted: list[tuple[str, ...]] = []

    async def count(limit: str, *counter: str) -> None:
        counted.append((limit, *counter))

    monkeypatch.setattr(desk.assistant._limiter, "count", count)
    desk.prepare(plan())
    await desk.ask()
    (_, _, user), (per_day, name, its_restaurant) = counted[-2:]
    assert (per_day, name) == ("200/day", "assistant")
    assert user != its_restaurant


async def test_without_redis_nobody_spends_money(
    desk: Desk, database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REDIS_URL", "redis://localhost:1/0")
    limiter = RateLimiter(Settings().redis_url)
    desk = Desk(desk.client, database, limiter)
    desk.prepare(plan())
    assert error_code(await desk.post()) == (503, "limits_unavailable")
    assert desk.llm.messages == []
    await limiter.close()


@pytest.mark.parametrize(
    "error", [TemporaryProviderError("llm_unavailable", 30), PermanentProviderError("llm_auth")]
)
async def test_the_ai_is_down_but_the_dashboard_works(
    desk: Desk, owner: AsyncEngine, error: Exception
) -> None:
    await add(owner, COFFEE, at=noon(1))
    desk.prepare(error)
    assert error_code(await desk.post()) == (503, "assistant_unavailable")
    assert (await desk.client.get("/analytics/summary")).json()["now"]["with_complaint"] == 1


class SlowLlm(FakeLlm):
    async def ask[Shape: BaseModel](
        self, rules: str, data: str, shape: type[Shape]
    ) -> LlmAnswer[Shape]:
        await asyncio.sleep(30)
        return await super().ask(rules, data, shape)


async def test_a_slow_ai_is_stopped(desk: Desk) -> None:
    desk.prepare(llm=SlowLlm())
    desk.assistant._max_seconds = 0.2
    assert error_code(await desk.post()) == (503, "assistant_unavailable")


async def test_no_database_connection_is_held_while_the_ai_works(
    desk: Desk, owner: AsyncEngine, app_engine: Any
) -> None:
    held: list[int] = []

    class LookingLlm(FakeLlm):
        async def ask[Shape: BaseModel](
            self, rules: str, data: str, shape: type[Shape]
        ) -> LlmAnswer[Shape]:
            held.append(app_engine.pool.checkedout())
            return await super().ask(rules, data, shape)

    await add(owner, COFFEE, at=noon(1))
    await desk.index(await restaurant(owner))
    desk.prepare(llm=LookingLlm(ABOUT_COFFEE, COLD))
    await desk.ask()
    assert held == [0, 0]


@pytest.mark.parametrize(
    "body",
    [
        {"question": "", "conversation_id": TALK},
        {"question": "   ", "conversation_id": TALK},
        {"question": "x" * 501, "conversation_id": TALK},
        {"question": "a\x00b", "conversation_id": TALK},
        {"question": "how many?"},
        {"question": "how many?", "conversation_id": "mine"},
    ],
)
async def test_strange_questions_are_refused(desk: Desk, body: dict[str, str]) -> None:
    answer = await desk.client.post("/assistant/ask", json=body)
    assert error_code(answer) == (422, "bad_input")
    assert desk.llm.messages == []


async def test_a_restaurant_in_the_question_changes_nothing(desk: Desk, owner: AsyncEngine) -> None:
    desk.prepare(plan())
    body = {"question": "?", "conversation_id": TALK, "restaurant_id": str(uuid4())}
    assert (await desk.client.post("/assistant/ask", json=body)).status_code == 200
    async with owner.connect() as connection:
        saved = await connection.scalar(select(AssistantLog.restaurant_id))
        assert await connection.scalar(select(func.count()).select_from(AssistantLog)) == 1
    assert saved == await restaurant(owner)
