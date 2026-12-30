"""The weekly report with a real Postgres. Only the AI is made up."""

import asyncio
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.db import Database
from app.core.errors import PermanentProviderError, TemporaryProviderError
from app.core.queue import MAKE_REPORT
from app.modules.reports.schemas import WeeklyWords
from app.modules.reports.service import ReportMaker, ask_for_reports
from app.modules.reports.writer import ReportWriter
from app.modules.usage.budget import DailyBudget
from app.providers.interfaces import LlmAnswer
from tests.integration.conftest import RestaurantForTest, error_code, from_ip, log_in
from tests.integration.test_dashboard import COFFEE, SERVICE, WORDS, add
from tests.integration.test_sweeper import FakeQueue
from tests.unit.test_extraction_service import FakeLlm

pytestmark = pytest.mark.anyio

MONDAY = datetime.fromisoformat("2026-12-28T06:00:00+05:30")
LAST_WEEK = datetime.fromisoformat("2026-12-23T12:00:00+05:30")
BILL = ("waiting_time", "bill", "negative", "The bill took long.", "थी")
WORDS_FROM_AI = WeeklyWords(
    overall="4 of 5 customers had a complaint.",
    complaints=["Customers reported cold coffee.", "Customers waited for the bill."],
    praise=["Customers liked the service."],
)
WRONG = WORDS_FROM_AI.model_copy(update={"overall": "77 customers had a complaint."})


class SlowLlm(FakeLlm):
    """Slow enough that a second job starts before the first one has its answer."""

    async def ask[Shape: BaseModel](
        self, rules: str, data: str, shape: type[Shape]
    ) -> LlmAnswer[Shape]:
        await asyncio.sleep(0.3)
        return await super().ask(rules, data, shape)


async def my_cafe(owner: AsyncEngine) -> UUID:
    async with owner.connect() as connection:
        found = await connection.scalar(text("SELECT id FROM restaurants WHERE name = 'My Cafe'"))
    assert isinstance(found, UUID)
    return found


async def add_a_normal_week(owner: AsyncEngine) -> list[str]:
    """5 customers: 3 with cold coffee, 2 waited for the bill, 1 liked the service."""
    hours = [LAST_WEEK + timedelta(hours=n) for n in range(5)]
    return [
        await add(owner, COFFEE, COFFEE, at=hours[0]),  # says it twice, counts once
        await add(owner, COFFEE, at=hours[1]),
        await add(owner, COFFEE, BILL, at=hours[2]),
        await add(owner, BILL, at=hours[3]),
        await add(owner, SERVICE, at=hours[4]),
    ]


async def make(
    database: Database, owner: AsyncEngine, llm: FakeLlm, now: datetime = MONDAY
) -> None:
    maker = ReportMaker(
        database, ReportWriter(llm, "report_v1"), DailyBudget(database, Decimal(200))
    )
    await maker.make(await my_cafe(owner), now)


async def only_report(client: httpx.AsyncClient) -> dict[str, Any]:
    reports = (await client.get("/reports")).json()
    assert len(reports) == 1
    answer = await client.get(f"/reports/{reports[0]['id']}")
    assert answer.status_code == 200, answer.text
    report: dict[str, Any] = answer.json()
    return report


async def test_the_report_of_last_week(
    boss: httpx.AsyncClient, database: Database, owner: AsyncEngine
) -> None:
    said = await add_a_normal_week(owner)
    await add(owner, COFFEE, at=LAST_WEEK - timedelta(days=7))
    await add(owner, COFFEE, at=MONDAY)  # this week, so it comes next Monday
    await add(owner, at=LAST_WEEK, status="needs_review")
    llm = FakeLlm(WORDS_FROM_AI)

    await make(database, owner, llm)

    report = await only_report(boss)
    assert report["now"] == {
        "from_day": "2026-12-21",
        "to_day": "2026-12-27",
        "feedbacks": 5,
        "with_complaint": 4,
        "with_praise": 1,
    }
    assert (report["before"]["feedbacks"], report["not_read"]) == (1, 1)
    assert (report["words_status"], report["overall"]) == ("done", WORDS_FROM_AI.overall)
    coffee, bill = report["complaints"]
    assert (coffee["name"], coffee["now"], coffee["before"]) == ("coffee", 3, 1)
    assert coffee["sentence"] == "Customers reported cold coffee."
    assert [e["feedback_id"] for e in coffee["examples"]] == [said[2], said[1], said[0]]
    assert coffee["examples"][0]["evidence"] == "coffee ठंडी थी"
    assert (bill["name"], bill["now"], bill["sentence"]) == ("bill", 2, WORDS_FROM_AI.complaints[1])
    assert [topic["name"] for topic in report["praise"]] == ["service"]
    assert (await boss.get("/reports")).json()[0]["with_complaint"] == 4


async def test_the_next_hours_change_nothing(
    boss: httpx.AsyncClient, database: Database, owner: AsyncEngine
) -> None:
    await add_a_normal_week(owner)
    llm = FakeLlm(WORDS_FROM_AI)
    await make(database, owner, llm)
    before = await only_report(boss)
    await add(owner, COFFEE, at=LAST_WEEK)

    for hour in range(1, 30):
        await make(database, owner, llm, MONDAY + timedelta(hours=hour))

    assert await only_report(boss) == before
    assert len(llm.messages) == 1  # one question to the AI, so we pay once


async def test_ten_jobs_at_once_make_one_report(
    boss: httpx.AsyncClient, database: Database, owner: AsyncEngine
) -> None:
    await add_a_normal_week(owner)
    answers = [WORDS_FROM_AI.model_copy(update={"praise": [f"Text {n}."]}) for n in "ABCDEFGHIJ"]
    await asyncio.gather(*(make(database, owner, SlowLlm(answer)) for answer in answers))
    report = await only_report(boss)
    assert report["praise"][0]["sentence"] in {answer.praise[0] for answer in answers}


async def test_a_slow_job_can_not_replace_the_text(
    boss: httpx.AsyncClient, database: Database, owner: AsyncEngine
) -> None:
    """The owner may have read it already."""
    await add_a_normal_week(owner)
    slow, fast = SlowLlm(WRONG, WRONG, WRONG), FakeLlm(WORDS_FROM_AI)
    await asyncio.gather(make(database, owner, slow), make(database, owner, fast))
    assert (len(slow.messages), len(fast.messages)) == (3, 1)  # both were really asked
    report = await only_report(boss)
    assert (report["words_status"], report["overall"]) == ("done", WORDS_FROM_AI.overall)


@pytest.mark.parametrize(
    "error", [TemporaryProviderError("llm_unavailable"), PermanentProviderError("llm_auth")]
)
async def test_the_numbers_do_not_wait_for_the_ai(
    boss: httpx.AsyncClient, database: Database, owner: AsyncEngine, error: Exception
) -> None:
    await add_a_normal_week(owner)
    await make(database, owner, FakeLlm(error))
    early = await only_report(boss)
    assert (early["words_status"], early["overall"]) == ("waiting", None)
    assert (early["now"]["with_complaint"], early["complaints"][0]["sentence"]) == (4, None)

    await make(database, owner, FakeLlm(WORDS_FROM_AI), MONDAY + timedelta(hours=1))
    later = await only_report(boss)
    assert (later["id"], later["words_status"]) == (early["id"], "done")


async def test_a_made_up_number_never_reaches_the_owner(
    boss: httpx.AsyncClient, database: Database, owner: AsyncEngine
) -> None:
    await add_a_normal_week(owner)
    llm = FakeLlm(WRONG, WRONG, WRONG)
    await make(database, owner, llm)
    await make(database, owner, llm)  # it gave up, so it does not ask again
    report = await only_report(boss)
    assert (report["words_status"], report["overall"]) == ("failed", None)
    async with owner.connect() as connection:
        saved = await connection.execute(text("SELECT words, prompt_version, model FROM reports"))
        assert saved.one() == (None, "report_v1", FakeLlm.model)
        spent = await connection.execute(text("SELECT step, feedback_id FROM ai_usage"))
        assert spent.all() == [("weekly_report", None)] * 3


async def test_a_few_customers_get_no_ai_text(
    boss: httpx.AsyncClient, database: Database, owner: AsyncEngine
) -> None:
    for hour in range(4):
        await add(owner, COFFEE, at=LAST_WEEK + timedelta(hours=hour))
    llm = FakeLlm()
    await make(database, owner, llm)
    report = await only_report(boss)
    assert (report["words_status"], llm.messages) == ("too_few", [])
    assert (report["complaints"][0]["now"], len(report["complaints"][0]["examples"])) == (4, 3)


async def test_a_week_without_feedback_has_no_report(
    boss: httpx.AsyncClient, database: Database, owner: AsyncEngine
) -> None:
    await add(owner, COFFEE, at=MONDAY)
    await make(database, owner, FakeLlm())
    assert (await boss.get("/reports")).json() == []


async def test_monday_morning_is_in_the_restaurants_own_time(
    boss: httpx.AsyncClient, database: Database, owner: AsyncEngine
) -> None:
    """At 6 o'clock in India, it is still Sunday evening in New York."""
    async with owner.begin() as connection:
        await connection.execute(text("UPDATE restaurants SET timezone = 'America/New_York'"))
    await add_a_normal_week(owner)
    await make(database, owner, FakeLlm())
    assert (await boss.get("/reports")).json() == []  # last week there is 14 to 20 December
    await make(database, owner, FakeLlm(WORDS_FROM_AI), MONDAY + timedelta(hours=10, minutes=30))
    assert (await only_report(boss))["now"]["from_day"] == "2026-12-21"


async def test_the_report_holds_no_words_of_a_customer(
    boss: httpx.AsyncClient, database: Database, owner: AsyncEngine
) -> None:
    said = await add_a_normal_week(owner)
    await make(database, owner, FakeLlm(WORDS_FROM_AI))
    async with owner.begin() as connection:
        saved = await connection.scalar(text("SELECT facts::text FROM reports"))
        assert saved is not None
        assert not any(words in saved for words in (COFFEE[4], COFFEE[3], WORDS))
        await connection.execute(text("DELETE FROM feedback WHERE id = :id"), {"id": said[2]})

    coffee = (await only_report(boss))["complaints"][0]
    assert coffee["now"] == 3  # the week was like that
    assert [e["feedback_id"] for e in coffee["examples"]] == [said[1], said[0]]


async def test_only_the_own_restaurant_can_read_it(
    boss: httpx.AsyncClient, database: Database, owner: AsyncEngine
) -> None:
    await add_a_normal_week(owner)
    await make(database, owner, FakeLlm(WORDS_FROM_AI))
    report_id = (await only_report(boss))["id"]

    async with from_ip("9.9.9.9") as stranger:
        assert error_code(await stranger.get("/reports")) == (401, "not_logged_in")
        await log_in(stranger, "Other Cafe", "other@example.com", "owner")
        assert (await stranger.get("/reports")).json() == []
        answer = await stranger.get(f"/reports/{report_id}")
        assert error_code(answer) == (404, "report_not_found")
    assert error_code(await boss.get(f"/reports/{uuid4()}")) == (404, "report_not_found")

    async with from_ip("9.9.9.8") as manager:
        await log_in(manager, "My Cafe", "manager@example.com", "manager")
        assert (await manager.get(f"/reports/{report_id}")).status_code == 200


async def test_each_restaurant_gets_its_own_job(
    database: Database, two_restaurants: tuple[RestaurantForTest, RestaurantForTest]
) -> None:
    queue = FakeQueue()
    await ask_for_reports(database, queue)
    assert sorted(queue.reports) == sorted(restaurant.id for restaurant in two_restaurants)


def test_the_worker_knows_the_job() -> None:
    """It is sent by its name, so a wrong name would only fail on a Monday."""
    from app.worker import broker  # not at the top, because it needs the settings at once

    assert MAKE_REPORT in broker.get_all_tasks()
