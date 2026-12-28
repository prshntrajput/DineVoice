"""What the owner sees: the list, one feedback, its audio and the settings. Everything is real."""

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import Settings
from tests.integration.conftest import error_code, from_ip, log_in

pytestmark = pytest.mark.anyio

NOON = datetime.fromisoformat("2026-12-20T12:00:00+05:30")
COFFEE = ("drink_quality", "coffee", "negative", "The coffee was cold.", "coffee ठंडी थी")
SERVICE = ("service", "service", "positive", "The service was good.", "service अच्छी थी")
WORDS = "😀 Service अच्छी थी, but Coffee ठंडी थी!"


@pytest.fixture
async def boss(api: httpx.AsyncClient) -> httpx.AsyncClient:
    await log_in(api, "My Cafe", "owner@example.com", "owner")
    return api


async def add(
    owner: AsyncEngine,
    *points: tuple[str, ...],
    at: datetime = NOON,
    status: str = "done",
    restaurant: str = "My Cafe",
    audio_key: str | None = None,
) -> str:
    """One feedback from "Table 1" of this restaurant, with its transcript and points."""
    ids = {"id": uuid4(), "device": uuid4(), "name": restaurant}
    row = ids | {"at": at, "status": status, "audio": audio_key, "words": WORDS}
    async with owner.begin() as connection:
        for statement in (
            "INSERT INTO devices (id, restaurant_id, name)"
            " SELECT :device, id, 'Table 1' FROM restaurants WHERE name = :name",
            "INSERT INTO feedback (id, restaurant_id, device_id, client_submission_id,"
            " consent_version, status, created_at, summary, audio_key, audio_seconds)"
            " SELECT :id, id, :device, gen_random_uuid(), 'v1', :status, :at, 'A summary',"
            " :audio, 12.5 FROM restaurants WHERE name = :name",
            "INSERT INTO transcripts (feedback_id, restaurant_id, text, provider, model)"
            " SELECT id, restaurant_id, :words, 'fake', 'fake' FROM feedback WHERE id = :id",
        ):
            used = {key: value for key, value in row.items() if f":{key}" in statement}
            await connection.execute(text(statement), used)
        for category, aspect, sentiment, observation, evidence in points:
            values = {"id": ids["id"], "c": category, "a": aspect, "s": sentiment}
            await connection.execute(
                text(
                    "INSERT INTO observations (feedback_id, restaurant_id, feedback_at, category,"
                    " aspect, sentiment, observation, evidence) SELECT id, restaurant_id,"
                    " created_at, :c, :a, :s, :o, :e FROM feedback WHERE id = :id"
                ),
                values | {"o": observation, "e": evidence},
            )
    return str(ids["id"])


async def ids(client: httpx.AsyncClient, **wanted: str) -> list[str]:
    answer = await client.get("/feedback", params=wanted)
    assert answer.status_code == 200, answer.text
    return [item["id"] for item in answer.json()["items"]]


async def test_the_list_shows_what_people_said(boss: httpx.AsyncClient, owner: AsyncEngine) -> None:
    first = await add(owner, SERVICE, COFFEE)
    waiting = await add(owner, at=NOON + timedelta(hours=1), status="queued")

    answer = await boss.get("/feedback")

    page: dict[str, Any] = answer.json()
    assert page["next_cursor"] is None
    assert [item["id"] for item in page["items"]] == [waiting, first]
    assert page["items"][0]["points"] == []
    shown = page["items"][1]
    assert (shown["tablet"], shown["status"], shown["summary"]) == ("Table 1", "done", "A summary")
    assert shown["points"] == [  # what went wrong comes first
        {"category": "drink_quality", "aspect": "coffee", "sentiment": "negative"},
        {"category": "service", "aspect": "service", "sentiment": "positive"},
    ]
    # A copy in the browser would still be there after the logout.
    assert answer.headers["cache-control"] == "no-store"


async def test_pages_have_no_gaps_and_no_repeats(
    boss: httpx.AsyncClient, owner: AsyncEngine
) -> None:
    # Many at the same moment, because that is where a cursor with only the time goes wrong.
    all_ids = {await add(owner, at=NOON - timedelta(minutes=n // 15)) for n in range(45)}
    seen: list[str] = []
    cursor: dict[str, str] = {}
    for size in (20, 20, 5):
        page = (await boss.get("/feedback", params=cursor)).json()
        assert len(page["items"]) == size
        seen += [item["id"] for item in page["items"]]
        await add(owner, at=NOON + timedelta(hours=1))  # a new one must not move the pages
        cursor = {"cursor": page["next_cursor"]} if page["next_cursor"] else {}
    assert not cursor
    assert len(seen) == 45 and set(seen) == all_ids


async def test_filters(boss: httpx.AsyncClient, owner: AsyncEngine) -> None:
    both = await add(owner, SERVICE, COFFEE)
    review = await add(owner, status="needs_review", at=NOON - timedelta(hours=1))

    assert await ids(boss, status="needs_review") == [review]
    assert await ids(boss, category="service") == [both]
    assert await ids(boss, sentiment="negative") == [both]
    assert await ids(boss, category="service", sentiment="positive") == [both]
    # Good service and bad coffee. Nobody complained about the service.
    assert await ids(boss, category="service", sentiment="negative") == []


async def test_a_day_is_a_day_in_the_restaurant(
    boss: httpx.AsyncClient, owner: AsyncEngine
) -> None:
    late = await add(owner, at=datetime.fromisoformat("2026-12-20T23:59:59+05:30"))
    early = await add(owner, at=datetime.fromisoformat("2026-12-20T00:00:00+05:30"))
    next_day = await add(owner, at=datetime.fromisoformat("2026-12-21T00:00:00+05:30"))

    assert await ids(boss, from_day="2026-12-20", to_day="2026-12-20") == [late, early]
    assert await ids(boss, from_day="2026-12-21") == [next_day]
    assert await ids(boss, to_day="2026-12-19") == []


@pytest.mark.parametrize(
    "wanted",
    [
        {"status": "lost"},
        {"category": "food'; DROP TABLE feedback"},
        {"from_day": "yesterday"},
        {"to_day": "9999-12-31"},
        {"cursor": "abc"},
        {"cursor": "\u0967"},
        {"cursor": "MjAyNi0xMi0yMHxub3QtYW4taWQ="},
        {"restaurant_id": str(uuid4())},
    ],
)
async def test_wrong_filters_are_refused(boss: httpx.AsyncClient, wanted: dict[str, str]) -> None:
    assert (await boss.get("/feedback", params=wanted)).status_code == 422


async def test_one_feedback_with_its_proof(boss: httpx.AsyncClient, owner: AsyncEngine) -> None:
    invented = ("price", "price", "negative", "Too expensive.", "never said")
    feedback_id = await add(owner, COFFEE, SERVICE, invented)

    detail: dict[str, Any] = (await boss.get(f"/feedback/{feedback_id}")).json()

    assert (detail["transcript"], detail["audio_seconds"]) == (WORDS, 12.5)
    assert detail["has_audio"] is False
    points = {point["aspect"]: point for point in detail["points"]}
    assert points["coffee"]["source"] == "ai"
    assert WORDS[slice(*points["coffee"]["place"])] == "Coffee ठंडी थी"
    assert WORDS[slice(*points["service"]["place"])] == "Service अच्छी थी"
    assert points["price"]["place"] is None


async def test_the_owner_can_listen(
    boss: httpx.AsyncClient, owner: AsyncEngine, bucket: Any
) -> None:
    storage = Settings().s3_bucket
    bucket.put_object(Bucket=storage, Key="audio/x", Body=b"sound", ContentType="audio/webm")
    feedback_id = await add(owner, audio_key="audio/x")

    link = (await boss.get(f"/feedback/{feedback_id}/audio")).json()["url"]

    async with httpx.AsyncClient() as browser:  # without any cookie
        heard = await browser.get(link)
        assert (heard.content, heard.headers["content-type"]) == (b"sound", "audio/webm")
        assert "X-Amz-Expires=300" in link
        assert (await browser.get(link.replace("audio/x", "audio/y"))).status_code == 403
        assert (await browser.get(link.split("?")[0])).status_code == 403

    without = await add(owner)
    assert error_code(await boss.get(f"/feedback/{without}/audio")) == (404, "audio_deleted")


async def test_another_restaurant_sees_nothing(boss: httpx.AsyncClient, owner: AsyncEngine) -> None:
    mine = await add(owner, COFFEE, audio_key="audio/x")
    async with from_ip("10.0.0.2") as other:
        await log_in(other, "Other Cafe", "other@example.com", "owner")
        assert await ids(other) == []
        for path in (f"/feedback/{mine}", f"/feedback/{mine}/audio", f"/feedback/{uuid4()}"):
            assert error_code(await other.get(path)) == (404, "feedback_not_found")

        words = {"words": ["ghee"]}
        assert (await other.put("/restaurant/menu-words", json=words)).status_code == 204
    assert (await boss.get("/restaurant")).json()["menu_words"] == []


async def test_menu_words(boss: httpx.AsyncClient) -> None:
    async def save(words: list[str]) -> httpx.Response:
        return await boss.put("/restaurant/menu-words", json={"words": words})

    assert (await save([" ghee ", "कढ़ी", "Ghee", "dal"])).status_code == 204
    assert (await boss.get("/restaurant")).json() == {
        "name": "My Cafe",
        "timezone": "Asia/Kolkata",
        "menu_words": ["ghee", "कढ़ी", "dal"],
    }
    for wrong in ([""], ["x" * 51], ["a\x00"], [f"dish {n}" for n in range(51)]):
        assert error_code(await save(wrong)) == (422, "bad_input")
    assert (await save([])).status_code == 204
    assert (await boss.get("/restaurant")).json()["menu_words"] == []


async def test_a_manager_sees_it_too(api: httpx.AsyncClient, owner: AsyncEngine) -> None:
    await log_in(api, "My Cafe", "manager@example.com", "manager")
    feedback_id = await add(owner, COFFEE)
    assert await ids(api) == [feedback_id]
    assert UUID((await api.get(f"/feedback/{feedback_id}")).json()["id"])
