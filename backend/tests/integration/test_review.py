"""A manager corrects what the AI could not read. Real app, Postgres and Redis."""

import asyncio
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from redis.asyncio import Redis
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import Settings
from app.core.cookies import DEVICE_COOKIE, SESSION_COOKIE
from app.core.db import Database
from app.core.queue import QUEUE_NAME
from app.modules.devices.cli import add_tablet
from app.modules.pipeline.service import FeedbackPipeline
from app.modules.search.index import SearchIndex
from app.modules.usage.budget import DailyBudget
from app.providers.s3_storage import S3Storage
from app.tables import Feedback, ObservationRow
from tests.fake_embedder import FakeEmbedder
from tests.integration.conftest import OWNER_URL, error_code, log_in
from tests.integration.test_pipeline import WORDS, FakeLlm, FakeStt

pytestmark = pytest.mark.anyio

COFFEE = {
    "category": "drink_quality",
    "aspect": "coffee",
    "sentiment": "negative",
    "observation": "The coffee was cold.",
    "evidence": "coffee ठंडी थी",
}
SERVICE = COFFEE | {
    "category": "service",
    "aspect": "service",
    "sentiment": "positive",
    "observation": "The service was good.",
    "evidence": "Service अच्छी थी",
}


def body(*points: dict[str, str]) -> dict[str, Any]:
    return {"summary": "Cold coffee", "observations": list(points)}


@pytest.fixture
async def manager(api: httpx.AsyncClient) -> httpx.AsyncClient:
    """The API client, logged in as a manager of "My Cafe"."""
    await log_in(api, "My Cafe", "me@example.com", "manager")
    return api


async def add_feedback(owner: AsyncEngine, restaurant: str, status: str = "needs_review") -> UUID:
    """A feedback that the AI failed on, with its transcript."""
    await add_tablet(OWNER_URL, restaurant, [], "Table 1")
    feedback_id = uuid4()
    async with owner.begin() as connection:
        for statement in (
            "INSERT INTO feedback (id, restaurant_id, device_id, client_submission_id,"
            " consent_version, status, attempts, error_code) SELECT :id, r.id, d.id,"
            " gen_random_uuid(), 'v1', :status, 3, 'bad_ai_answer' FROM restaurants r"
            " JOIN devices d ON d.restaurant_id = r.id WHERE r.name = :name LIMIT 1",
            "INSERT INTO transcripts (feedback_id, restaurant_id, text, provider, model)"
            " SELECT id, restaurant_id, :words, 'fake', 'fake' FROM feedback WHERE id = :id",
        ):
            values = {"id": feedback_id, "name": restaurant, "status": status, "words": WORDS}
            await connection.execute(text(statement), values)
    return feedback_id


async def review(
    client: httpx.AsyncClient, feedback_id: object, *points: dict[str, str]
) -> httpx.Response:
    return await client.put(f"/feedback/{feedback_id}/review", json=body(*points))


async def read(owner: AsyncEngine) -> tuple[Any, list[Any]]:
    async with owner.connect() as connection:
        feedback = (await connection.execute(select(Feedback))).one()
        points = (await connection.execute(select(ObservationRow))).all()
    return feedback, list(points)


async def test_a_manager_corrects_and_the_job_finishes_without_the_ai(
    manager: httpx.AsyncClient, owner: AsyncEngine, redis: Redis, database: Database, bucket: Any
) -> None:
    feedback_id = await add_feedback(owner, "My Cafe")

    response = await review(manager, feedback_id, COFFEE, SERVICE)

    assert response.json() == {"feedback_id": str(feedback_id), "status": "queued"}
    feedback, points = await read(owner)
    assert (feedback.status, feedback.attempts, feedback.error_code) == ("queued", 0, None)
    assert {(p.aspect, p.source, p.prompt_version) for p in points} == {
        ("coffee", "human", None),
        ("service", "human", None),
    }
    assert {p.feedback_at for p in points} == {feedback.created_at}
    assert await redis.llen(QUEUE_NAME) == 1

    stt, llm = FakeStt(), FakeLlm()
    storage = S3Storage(bucket, "unused")
    pipeline = FeedbackPipeline(
        database,
        storage,
        stt,
        llm,
        SearchIndex(database, FakeEmbedder()),
        DailyBudget(database, Decimal(200)),
        Settings(),
    )
    await pipeline.process(feedback.restaurant_id, feedback_id)

    after, points_after = await read(owner)
    assert (after.status, after.summary) == ("done", "Cold coffee")
    assert points_after == points
    assert (stt.menus, llm.calls) == ([], 0)


async def test_the_same_topic_always_gets_the_same_name(
    manager: httpx.AsyncClient, owner: AsyncEngine
) -> None:
    feedback_id = await add_feedback(owner, "My Cafe")
    await review(manager, feedback_id, COFFEE | {"aspect": "  Cold  COFFEE "})
    _, points = await read(owner)
    assert [point.aspect for point in points] == ["cold coffee"]


async def test_no_real_feedback_in_it_is_done_at_once(
    manager: httpx.AsyncClient, owner: AsyncEngine, redis: Redis
) -> None:
    feedback_id = await add_feedback(owner, "My Cafe")

    response = await review(manager, feedback_id)

    assert response.json()["status"] == "done"
    assert (await read(owner))[0].status == "done"
    assert await redis.llen(QUEUE_NAME) == 0  # a job would ask the AI again, without end


async def test_two_managers_at_once_and_only_one_wins(
    manager: httpx.AsyncClient, owner: AsyncEngine
) -> None:
    feedback_id = await add_feedback(owner, "My Cafe")

    answers = await asyncio.gather(
        *(review(manager, feedback_id, point) for point in [COFFEE, SERVICE] * 5)
    )

    assert sorted(answer.status_code for answer in answers) == [200] + [409] * 9
    winner = next(i for i, answer in enumerate(answers) if answer.status_code == 200)
    _, points = await read(owner)
    assert [p.aspect for p in points] == [["coffee", "service"][winner % 2]]


@pytest.mark.parametrize("status", ["queued", "processing", "done", "failed"])
async def test_only_a_feedback_in_review_can_be_approved(
    manager: httpx.AsyncClient, owner: AsyncEngine, status: str
) -> None:
    feedback_id = await add_feedback(owner, "My Cafe", status)
    assert error_code(await review(manager, feedback_id, COFFEE)) == (409, "already_reviewed")
    feedback, points = await read(owner)
    assert (feedback.status, points) == (status, [])


async def test_another_restaurant_looks_like_nothing(
    manager: httpx.AsyncClient, owner: AsyncEngine
) -> None:
    others = await add_feedback(owner, "Other Cafe")

    answer = await review(manager, others, COFFEE)
    nothing = await review(manager, uuid4(), COFFEE)

    assert error_code(answer) == error_code(nothing) == (404, "feedback_not_found")
    feedback, points = await read(owner)
    assert (feedback.status, points) == ("needs_review", [])


@pytest.mark.parametrize(
    ("point", "code"),
    [
        (COFFEE | {"evidence": "the milk was spoiled"}, "evidence_not_in_transcript"),
        (COFFEE | {"evidence": ""}, "evidence_not_in_transcript"),
        (COFFEE | {"aspect": "कॉफ़ी"}, "not_in_english"),
        (COFFEE | {"observation": " "}, "empty_text"),
        (COFFEE | {"category": "secretword"}, "bad_input"),
        (COFFEE | {"observation": "cold\x00"}, "bad_input"),
    ],
)
async def test_people_follow_the_same_rules_as_the_ai(
    manager: httpx.AsyncClient, owner: AsyncEngine, point: dict[str, str], code: str
) -> None:
    feedback_id = await add_feedback(owner, "My Cafe")

    # One good point next to it: all or nothing.
    response = await review(manager, feedback_id, SERVICE, point)

    assert error_code(response) == (422, code)
    assert "secretword" not in response.text
    feedback, points = await read(owner)
    assert (feedback.status, points) == ("needs_review", [])


async def test_only_logged_in_people_can_review(api: httpx.AsyncClient, owner: AsyncEngine) -> None:
    feedback_id = await add_feedback(owner, "My Cafe")
    refused = (401, "not_logged_in")

    assert error_code(await review(api, feedback_id, COFFEE)) == refused

    tablet = await add_tablet(OWNER_URL, "My Cafe", [], "Table 2")
    api.cookies.set(DEVICE_COOKIE, tablet)
    assert error_code(await review(api, feedback_id, COFFEE)) == refused
    api.cookies.set(SESSION_COOKIE, tablet)
    assert error_code(await review(api, feedback_id, COFFEE)) == refused


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE sessions SET expires_at = now()",
        "UPDATE users SET is_active = false",
        "DELETE FROM sessions",
    ],
)
async def test_a_login_can_end_at_any_moment(
    manager: httpx.AsyncClient, owner: AsyncEngine, change: str
) -> None:
    feedback_id = await add_feedback(owner, "My Cafe")
    async with owner.begin() as connection:
        await connection.execute(text(change))
    assert error_code(await review(manager, feedback_id, COFFEE)) == (401, "not_logged_in")
