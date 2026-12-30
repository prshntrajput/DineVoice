"""POST /feedback with the real app, a real Postgres and a real S3."""

import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import RedisDsn
from redis.asyncio import Redis
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import Settings, get_settings
from app.core.cookies import DEVICE_COOKIE
from app.core.queue import PROCESS_FEEDBACK, QUEUE_NAME, RedisJobQueue, create_broker
from app.core.rate_limit import RateLimiter
from app.main import app
from app.modules.devices.cli import add_tablet
from app.modules.feedback.service import FeedbackService
from app.providers.s3_storage import S3Storage, create_s3_client
from app.tables import Device, Feedback
from tests.conftest import Logs
from tests.integration.conftest import OWNER_URL

pytestmark = pytest.mark.anyio

WEBM = b"\x1a\x45\xdf\xa3" + b"sound" * 100
MB = 1024 * 1024


@pytest.fixture
async def tablet(api: httpx.AsyncClient) -> httpx.AsyncClient:
    """The API client, connected to a restaurant."""
    await connect(api, "Table 1")
    return api


async def connect(client: httpx.AsyncClient, name: str) -> None:
    token = await add_tablet(OWNER_URL, "Test Cafe", ["dal"], name)
    client.cookies.set(DEVICE_COOKIE, token)


async def send(
    client: httpx.AsyncClient, audio: bytes = WEBM, submission: UUID | None = None
) -> httpx.Response:
    return await client.post(
        "/feedback",
        data={"client_submission_id": str(submission or uuid4()), "consent_version": "v1"},
        files={"audio": ("clip.webm", audio, "audio/webm")},
    )


async def count_rows(owner: AsyncEngine) -> int:
    async with owner.connect() as connection:
        return await connection.scalar(select(func.count()).select_from(Feedback)) or 0


def error_code(response: httpx.Response) -> tuple[int, str]:
    error = response.json()["error"]
    assert error["request_id"], "every error needs a request_id"
    return response.status_code, error["code"]


async def test_a_recording_is_saved(
    tablet: httpx.AsyncClient, owner: AsyncEngine, bucket: Any
) -> None:
    submission = uuid4()

    response = await send(tablet, submission=submission)

    assert response.status_code == 202
    async with owner.connect() as connection:
        row = (await connection.execute(select(Feedback))).one()
        device = (await connection.execute(select(Device))).one()
    assert response.json() == {"feedback_id": str(row.id), "status": "queued"}
    assert (row.restaurant_id, row.device_id) == (device.restaurant_id, device.id)
    assert (row.status, row.attempts, row.consent_version) == ("queued", 0, "v1")
    assert row.audio_key == f"audio/{device.restaurant_id}/{submission}"
    saved = bucket.get_object(Bucket=get_settings().s3_bucket, Key=row.audio_key)
    assert saved["Body"].read() == WEBM


async def test_twenty_equal_uploads_at_once_make_one_row(
    tablet: httpx.AsyncClient, owner: AsyncEngine
) -> None:
    submission = uuid4()
    app.state.limiter = RateLimiter(RedisDsn("redis://localhost:1/0"))  # nobody counts

    answers = await asyncio.gather(*(send(tablet, submission=submission) for _ in range(20)))

    assert {answer.status_code for answer in answers} == {202}
    assert len({answer.json()["feedback_id"] for answer in answers}) == 1
    assert await count_rows(owner) == 1


async def test_two_recordings_make_two_rows(tablet: httpx.AsyncClient, owner: AsyncEngine) -> None:
    await send(tablet)
    await send(tablet)
    assert await count_rows(owner) == 2


async def test_the_same_id_in_two_restaurants_is_not_the_same_recording(
    tablet: httpx.AsyncClient, owner: AsyncEngine
) -> None:
    submission = uuid4()
    first = await send(tablet, submission=submission)
    tablet.cookies.set(DEVICE_COOKIE, await add_tablet(OWNER_URL, "Other Cafe", [], "Table 1"))

    second = await send(tablet, submission=submission)

    assert first.json()["feedback_id"] != second.json()["feedback_id"]
    assert await count_rows(owner) == 2


async def big_form(megabytes: int, sent: list[int]) -> AsyncIterator[bytes]:
    """A huge upload in small pieces. `sent` shows how much the server really took."""
    yield (
        b'--x\r\nContent-Disposition: form-data; name="audio"; filename="a.webm"\r\n\r\n'
        b"\x1a\x45\xdf\xa3"
    )
    for _ in range(megabytes * 16):
        sent.append(MB // 16)
        yield b"0" * (MB // 16)


BIG_FORM_HEADERS = {
    "Content-Type": "multipart/form-data; boundary=x",
    "Content-Length": "100",  # a lie, on purpose
}


async def test_a_huge_upload_is_stopped_early(
    tablet: httpx.AsyncClient, owner: AsyncEngine
) -> None:
    sent: list[int] = []

    response = await tablet.post("/feedback", content=big_form(50, sent), headers=BIG_FORM_HEADERS)

    assert error_code(response) == (413, "file_too_big")
    assert sum(sent) < 6 * MB
    assert await count_rows(owner) == 0


async def test_a_stranger_can_not_make_us_read_anything(api: httpx.AsyncClient) -> None:
    sent: list[int] = []

    response = await api.post("/feedback", content=big_form(50, sent), headers=BIG_FORM_HEADERS)

    assert error_code(response) == (401, "not_paired")
    assert sent == []


@pytest.mark.parametrize(("extra_bytes", "status"), [(0, 202), (1, 413)])
async def test_the_limit_is_exactly_five_megabytes(
    tablet: httpx.AsyncClient, extra_bytes: int, status: int
) -> None:
    audio = WEBM + b"0" * (5 * MB - len(WEBM) + extra_bytes)
    assert (await send(tablet, audio)).status_code == status


async def test_a_wrong_token_is_refused(api: httpx.AsyncClient) -> None:
    api.cookies.set(DEVICE_COOKIE, "guessed")
    assert error_code(await send(api)) == (401, "not_paired")


async def test_a_removed_tablet_is_refused(tablet: httpx.AsyncClient, owner: AsyncEngine) -> None:
    assert (await send(tablet)).status_code == 202
    async with owner.begin() as connection:
        await connection.execute(text("UPDATE devices SET is_active = false"))
    assert error_code(await send(tablet)) == (401, "not_paired")


async def test_the_database_never_holds_the_token(
    tablet: httpx.AsyncClient, owner: AsyncEngine
) -> None:
    async with owner.connect() as connection:
        saved = await connection.scalar(select(Device.token_hash))
    assert saved and tablet.cookies[DEVICE_COOKIE].encode() not in saved


async def test_a_program_with_an_audio_name_is_refused(
    tablet: httpx.AsyncClient, owner: AsyncEngine, bucket: Any
) -> None:
    response = await send(tablet, b"MZ\x90\x00 I am not a song")

    assert error_code(response) == (415, "not_audio")
    assert await count_rows(owner) == 0
    assert "Contents" not in bucket.list_objects_v2(Bucket=get_settings().s3_bucket)


GOOD_FIELDS = {"client_submission_id": str(uuid4()), "consent_version": "v1"}
AUDIO = {"audio": ("clip.webm", WEBM)}


@pytest.mark.parametrize(
    ("request_parts", "code"),
    [
        ({"data": {"consent_version": "v1"}, "files": AUDIO}, "bad_input"),
        ({"data": GOOD_FIELDS | {"client_submission_id": "../x"}, "files": AUDIO}, "bad_input"),
        ({"data": GOOD_FIELDS | {"consent_version": "yes"}, "files": AUDIO}, "bad_input"),
        # Nobody can choose the restaurant from outside.
        ({"data": GOOD_FIELDS | {"restaurant_id": str(uuid4())}, "files": AUDIO}, "bad_input"),
        ({"data": GOOD_FIELDS, "files": {"other": ("clip.webm", WEBM)}}, "audio_missing"),
        ({"data": GOOD_FIELDS}, "audio_missing"),
        ({"json": GOOD_FIELDS}, "bad_input"),
        ({}, "bad_input"),
    ],
)
async def test_a_wrong_form_is_refused(
    tablet: httpx.AsyncClient, owner: AsyncEngine, request_parts: dict[str, Any], code: str
) -> None:
    response = await tablet.post("/feedback", **request_parts)

    assert error_code(response) == (422, code)
    assert await count_rows(owner) == 0


async def test_storage_down_then_the_tablet_tries_again(
    tablet: httpx.AsyncClient, owner: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    submission = uuid4()
    working: FeedbackService = app.state.feedback
    monkeypatch.setenv("S3_URL", "http://localhost:1")
    broken_storage = S3Storage(create_s3_client(Settings()), "any")
    app.state.feedback = FeedbackService(working._database, broken_storage, working._jobs)

    answer = await send(tablet, submission=submission)
    assert error_code(answer) == (503, "storage_unavailable")
    assert await count_rows(owner) == 0  # a row without its audio would be a lost feedback

    app.state.feedback = working
    assert (await send(tablet, submission=submission)).status_code == 202


async def test_a_new_recording_adds_exactly_one_job(
    tablet: httpx.AsyncClient, redis: Redis
) -> None:
    submission = uuid4()
    feedback_id = (await send(tablet, submission=submission)).json()["feedback_id"]
    await send(tablet, submission=submission)  # the repeat needs no second job

    jobs = [json.loads(job) for job in await redis.lrange(QUEUE_NAME, 0, -1)]
    assert [(job["task_name"], job["args"][1]) for job in jobs] == [(PROCESS_FEEDBACK, feedback_id)]


async def test_redis_down_does_not_stop_the_customer(
    tablet: httpx.AsyncClient,
    owner: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
    logs: Logs,
) -> None:
    monkeypatch.setenv("REDIS_URL", "redis://localhost:1/0")
    working: FeedbackService = app.state.feedback
    broken_queue = RedisJobQueue(create_broker(Settings()))
    app.state.feedback = FeedbackService(working._database, working._storage, broken_queue)

    started = time.perf_counter()
    response = await send(tablet)

    assert response.status_code == 202
    assert time.perf_counter() - started < 3
    assert await count_rows(owner) == 1
    (line,) = logs.of("job_not_added")
    assert line["reason"] == "queue_unavailable"


async def test_an_unknown_error_shows_no_details(
    tablet: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch, logs: Logs
) -> None:
    async def break_down(*_: object) -> UUID:
        raise RuntimeError("private words")

    monkeypatch.setattr(FeedbackService, "save_recording", break_down)
    response = await send(tablet)

    assert error_code(response) == (500, "server_error")
    assert "private words" not in response.text + logs.text
    (line,) = logs.of("unknown_error")
    assert line["request_id"] == response.json()["error"]["request_id"]
    assert line["error"] == "RuntimeError"
    assert line["places"][-1].endswith("break_down")  # the way to the mistake, without its text
    assert logs.of("request")[-1]["status"] == 500


async def test_one_line_for_each_request(tablet: httpx.AsyncClient, logs: Logs) -> None:
    sent = await send(tablet)
    assert (await tablet.get("/analytics/summary?days=7&secret=words")).status_code == 401
    assert (await tablet.get("/no/such/page")).status_code == 404
    assert (await tablet.get("/health/live")).status_code == 200

    upload, refused, unknown = logs.of("request")  # and nothing about the good health check
    assert upload["feedback_id"] == sent.json()["feedback_id"]
    assert upload["restaurant_id"] and upload["device_id"]
    assert (upload["method"], upload["path"], upload["status"]) == ("POST", "/feedback", 202)
    assert upload["request_id"] == sent.headers["X-Request-ID"] != refused["request_id"]
    assert (refused["path"], refused["code"]) == ("/analytics/summary", "not_logged_in")
    assert "feedback_id" not in refused and "secret" not in logs.text
    assert (unknown["path"], unknown["status"]) == ("unknown", 404)


async def test_an_unknown_url_has_the_same_error_shape(api: httpx.AsyncClient) -> None:
    assert error_code(await api.get("/nothing")) == (404, "not_found")


async def test_the_api_docs_show_the_form(api: httpx.AsyncClient) -> None:
    schema = (await api.get("http://test/openapi.json")).json()
    route = schema["paths"]["/api/v1/feedback"]["post"]
    form = route["requestBody"]["content"]["multipart/form-data"]["schema"]
    assert set(form["required"]) == {"audio", "client_submission_id", "consent_version"}
