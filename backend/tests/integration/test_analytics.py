"""The numbers on the home page. Postgres counts, and the tests count again by hand."""

import random
from collections import Counter
from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.integration.conftest import log_in
from tests.integration.test_dashboard import COFFEE, SERVICE, add, ids

pytestmark = pytest.mark.anyio

INDIA = ZoneInfo("Asia/Kolkata")
COFFEE_PRICE = ("price", "coffee", "negative", "The coffee is expensive.", "coffee ठंडी थी")
SLOW = ("waiting_time", "bill", "negative", "The bill took long.", "थी")


def day(ago: int, at: time = time(12)) -> datetime:
    """A moment in the restaurant, some days ago."""
    return datetime.combine(datetime.now(INDIA).date() - timedelta(days=ago), at, tzinfo=INDIA)


async def get(client: httpx.AsyncClient, path: str, **wanted: Any) -> dict[str, Any]:
    answer = await client.get(f"/analytics/{path}", params=wanted)
    assert answer.status_code == 200, answer.text
    result: dict[str, Any] = answer.json()
    return result


async def test_the_numbers_are_the_same_as_a_hand_count(
    boss: httpx.AsyncClient, owner: AsyncEngine
) -> None:
    chance = random.Random(7)  # noqa: S311 (the same data in every run)
    everything = []
    for _ in range(60):
        ago = chance.randrange(16)
        points = chance.choices([COFFEE, COFFEE_PRICE, SERVICE, SLOW], k=chance.randrange(4))
        status = chance.choice(["done", "done", "done", "needs_review"])
        await add(owner, *points, at=day(ago), status=status)
        everything.append((ago, status == "done", {(aspect, s) for _, aspect, s, _, _ in points}))

    def by_hand(first: int, last: int) -> tuple[list[int], Counter[tuple[str, str]]]:
        read = [said for ago, is_read, said in everything if is_read and first <= ago <= last]
        feelings = [{sentiment for _, sentiment in said} for said in read]
        numbers = [len(read), *(sum(f in s for s in feelings) for f in ("negative", "positive"))]
        return numbers, Counter(topic for said in read for topic in said)

    now, topics = by_hand(0, 6)
    before, topics_before = by_hand(7, 13)
    answer = await get(boss, "summary", days=7)
    for period, expected in (("now", now), ("before", before)):
        shown = answer[period]
        assert [shown["feedbacks"], shown["with_complaint"], shown["with_praise"]] == expected
    for name, sentiment in (("complaints", "negative"), ("praise", "positive")):
        assert {t["name"]: (t["now"], t["before"]) for t in answer[name]} == {
            aspect: (count, topics_before[aspect, sentiment])
            for (aspect, feeling), count in topics.items()
            if feeling == sentiment
        }

    trend = (await get(boss, "trend", days=16))["days"]
    assert [[d["feedbacks"], d["with_complaint"]] for d in trend] == [
        by_hand(ago, ago)[0][:2] for ago in reversed(range(16))
    ]


async def test_one_unhappy_customer_counts_once(
    boss: httpx.AsyncClient, owner: AsyncEngine
) -> None:
    await add(owner, COFFEE, COFFEE, COFFEE_PRICE, SLOW, at=day(0))
    answer = await get(boss, "summary")
    assert answer["now"]["with_complaint"] == 1
    assert answer["complaints"] == [
        {"name": "bill", "now": 1, "before": 0},
        {"name": "coffee", "now": 1, "before": 0},
    ]
    assert (await get(boss, "trend", days=1))["days"][0]["with_complaint"] == 1


async def test_a_day_starts_at_midnight_in_the_restaurant(
    boss: httpx.AsyncClient, owner: AsyncEngine
) -> None:
    await add(owner, COFFEE, at=day(1, time(23, 59, 59)))
    await add(owner, at=day(0, time(0)))  # in London, this is still yesterday
    await add(owner, at=day(6, time(0)))
    await add(owner, at=day(7, time(23, 59, 59)))

    trend = (await get(boss, "trend", days=7))["days"]
    assert [d["feedbacks"] for d in trend] == [1, 0, 0, 0, 0, 1, 1]
    assert [d["with_complaint"] for d in trend] == [0, 0, 0, 0, 0, 1, 0]
    assert trend[-1]["day"] == day(0).date().isoformat()

    answer = await get(boss, "summary", days=7)
    assert (answer["now"]["feedbacks"], answer["before"]["feedbacks"]) == (3, 1)
    assert answer["now"]["from_day"] == day(6).date().isoformat()
    assert answer["before"]["from_day"] == day(13).date().isoformat()
    assert answer["before"]["to_day"] == day(7).date().isoformat()


async def test_only_what_was_read_is_counted(boss: httpx.AsyncClient, owner: AsyncEngine) -> None:
    await add(owner, SERVICE, at=day(0))
    for status in ("queued", "processing", "needs_review", "failed"):
        await add(owner, COFFEE, at=day(0), status=status)
    answer = await get(boss, "summary")
    assert (answer["now"]["feedbacks"], answer["not_read"]) == (1, 4)
    assert (answer["now"]["with_complaint"], answer["complaints"]) == (0, [])


async def test_the_five_biggest_topics(boss: httpx.AsyncClient, owner: AsyncEngine) -> None:
    for number, dish in enumerate(["dal", "naan", "rice", "salad", "soup", "tea"]):
        for _ in range(1 + number // 2):  # 1, 1, 2, 2, 3, 3
            await add(owner, ("food_quality", dish, "negative", "Bad.", "थी"), at=day(0))
    await add(owner, ("food_quality", "pizza", "negative", "Bad.", "थी"), at=day(8))

    complaints = (await get(boss, "summary"))["complaints"]

    assert [(t["name"], t["now"]) for t in complaints] == [
        ("soup", 3),
        ("tea", 3),
        ("rice", 2),
        ("salad", 2),
        ("dal", 1),
    ]


async def test_the_trend_of_one_category(boss: httpx.AsyncClient, owner: AsyncEngine) -> None:
    await add(owner, COFFEE, SLOW, at=day(0))
    await add(owner, COFFEE, at=day(0))
    # All feedbacks stay in the picture. Else 1 of 2 would look like 1 of 1.
    today = (await get(boss, "trend", days=1, category="waiting_time"))["days"]
    assert (today[0]["feedbacks"], today[0]["with_complaint"]) == (2, 1)
    # Good service is not a complaint about the service.
    await add(owner, SERVICE, at=day(0))
    today = (await get(boss, "trend", days=1, category="service"))["days"]
    assert today[0]["with_complaint"] == 0


async def test_the_list_shows_who_is_behind_a_number(
    boss: httpx.AsyncClient, owner: AsyncEngine
) -> None:
    cold = await add(owner, COFFEE, at=day(0))
    pricey = await add(owner, COFFEE_PRICE, SERVICE, at=day(1))
    await add(owner, SERVICE, at=day(0))
    await add(owner, COFFEE, at=day(9))

    answer = await get(boss, "summary")
    [coffee] = answer["complaints"]
    period = {key: answer["now"][key] for key in ("from_day", "to_day")}
    found = await ids(boss, aspect=coffee["name"], sentiment="negative", status="done", **period)

    assert found == [cold, pricey]
    assert coffee["now"] == len(found)
    assert await ids(boss, aspect="coffee", sentiment="positive") == []


async def test_another_restaurant_is_not_counted(
    boss: httpx.AsyncClient, owner: AsyncEngine
) -> None:
    await add(owner, COFFEE, at=day(0))
    await log_in(boss, "Other Cafe", "other@example.com", "manager")
    answer = await get(boss, "summary")
    assert (answer["now"]["feedbacks"], answer["complaints"]) == (0, [])
    assert sum(d["feedbacks"] for d in (await get(boss, "trend"))["days"]) == 0


@pytest.mark.parametrize(
    "wrong", ["summary?days=0", "summary?days=91", "trend?days=x", "trend?category=weather"]
)
async def test_wrong_questions_are_refused(boss: httpx.AsyncClient, wrong: str) -> None:
    assert (await boss.get(f"/analytics/{wrong}")).status_code == 422
