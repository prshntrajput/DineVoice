"""Deleting for real: the voice, the text, the points and their vectors."""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from redis.asyncio import Redis
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import get_settings
from app.core.db import Database
from app.core.errors import TemporaryProviderError
from app.core.queue import QUEUE_NAME
from app.main import app
from app.modules.feedback import removal, repository
from app.modules.feedback.removal import FeedbackRemover, delete_old_audio_everywhere
from app.modules.pipeline.claims import MAX_ATTEMPTS
from app.modules.search.index import SearchIndex
from app.providers.s3_storage import S3Storage
from app.tables import AiUsage, Embedding, Feedback, ObservationRow, TranscriptRow
from tests.fake_embedder import FakeEmbedder
from tests.integration.conftest import error_code, from_ip, log_in
from tests.integration.test_dashboard import COFFEE, SERVICE, add
from tests.integration.test_money import restaurant_of, spend
from tests.integration.test_pipeline import Kitchen, clip, kitchen

__all__ = ["clip", "kitchen"]  # fixtures of the other file

pytestmark = pytest.mark.anyio


def put(bucket: Any, *keys: str) -> None:
    for key in keys:
        bucket.put_object(Bucket=get_settings().s3_bucket, Key=key, Body=b"voice")


def files(bucket: Any) -> set[str]:
    found = bucket.list_objects_v2(Bucket=get_settings().s3_bucket).get("Contents", [])
    return {file["Key"] for file in found}


async def left(owner: AsyncEngine, table: Any) -> set[UUID]:
    column = table.id if table is Feedback else table.feedback_id
    async with owner.connect() as connection:
        return set(await connection.scalars(select(column)))


@pytest.fixture
def storage(bucket: Any) -> S3Storage:
    return S3Storage(bucket, get_settings().s3_bucket)


async def test_a_deleted_feedback_is_really_gone(
    boss: httpx.AsyncClient, owner: AsyncEngine, bucket: Any, database: Database
) -> None:
    put(bucket, "audio/a", "audio/b")
    gone = await add(owner, COFFEE, SERVICE, audio_key="audio/a")
    stays = await add(owner, COFFEE, audio_key="audio/b")
    mine = await restaurant_of(owner, "My Cafe")
    await SearchIndex(database, FakeEmbedder()).fill(mine)
    await spend(database, mine, "0.4")

    assert (await boss.delete(f"/feedback/{gone}")).status_code == 204

    assert files(bucket) == {"audio/b"}
    for table in (Feedback, TranscriptRow, ObservationRow):
        assert await left(owner, table) == {UUID(stays)}
    async with owner.connect() as connection:
        assert len((await connection.execute(select(Embedding))).all()) == 1
        assert len((await connection.execute(select(AiUsage))).all()) == 2  # we still paid
    assert error_code(await boss.get(f"/feedback/{gone}")) == (404, "feedback_not_found")
    assert error_code(await boss.delete(f"/feedback/{gone}")) == (404, "feedback_not_found")


async def test_who_may_delete(boss: httpx.AsyncClient, owner: AsyncEngine, bucket: Any) -> None:
    put(bucket, "audio/a")
    feedback_id = await add(owner, COFFEE, audio_key="audio/a")
    async with from_ip("10.0.0.2") as manager, from_ip("10.0.0.3") as stranger:
        await log_in(manager, "My Cafe", "manager@example.com", "manager")
        await log_in(stranger, "Other Cafe", "other@example.com", "owner")
        for person, answer in (
            (manager, (403, "only_owner")),
            (stranger, (404, "feedback_not_found")),
        ):
            assert error_code(await person.delete(f"/feedback/{feedback_id}")) == answer
    assert await left(owner, Feedback) == {UUID(feedback_id)}
    assert files(bucket) == {"audio/a"}


class BrokenStorage(S3Storage):
    async def delete(self, key: str) -> None:
        raise TemporaryProviderError("storage_unavailable")


async def test_the_storage_is_down_so_nothing_is_half_deleted(
    boss: httpx.AsyncClient, owner: AsyncEngine, bucket: Any, database: Database
) -> None:
    put(bucket, "audio/a")
    feedback_id = await add(owner, COFFEE, audio_key="audio/a")
    app.state.remover = FeedbackRemover(database, BrokenStorage(bucket, "x"))
    answer = await boss.delete(f"/feedback/{feedback_id}")
    assert error_code(answer) == (503, "storage_unavailable")
    assert (await boss.get(f"/feedback/{feedback_id}")).json()["has_audio"] is True


async def test_deleted_while_a_worker_reads_it(
    kitchen: Kitchen, database: Database, storage: S3Storage, owner: AsyncEngine
) -> None:
    remover = FeedbackRemover(database, storage)

    async def delete() -> None:
        await remover.delete(kitchen.restaurant_id, kitchen.feedback_id)

    kitchen.llm.during = delete
    await kitchen.process()
    for table in (Feedback, TranscriptRow, ObservationRow):
        assert await left(owner, table) == set()


async def test_recordings_are_deleted_after_30_days(
    boss: httpx.AsyncClient,
    owner: AsyncEngine,
    bucket: Any,
    database: Database,
    storage: S3Storage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(removal, "FILES_AT_ONCE", 2)  # so it needs more than one round
    async with from_ip("10.0.0.3") as stranger:
        await log_in(stranger, "Other Cafe", "other@example.com", "owner")
    now = datetime.now(UTC)
    old = [
        await add(owner, COFFEE, at=now - timedelta(days=30, minutes=n), audio_key=f"audio/{n}")
        for n in range(1, 6)
    ]
    waiting = await add(owner, at=now - timedelta(days=31), audio_key="audio/w", status="queued")
    young = await add(owner, at=now - timedelta(days=29, hours=23), audio_key="audio/y")
    other = await add(
        owner, at=now - timedelta(days=40), audio_key="audio/o", restaurant="Other Cafe"
    )
    put(bucket, *(f"audio/{n}" for n in range(1, 6)), "audio/w", "audio/y", "audio/o")

    remover = FeedbackRemover(database, storage)
    await delete_old_audio_everywhere(database, remover)
    await delete_old_audio_everywhere(database, remover)  # twice is fine

    assert files(bucket) == {"audio/y"}
    async with owner.connect() as connection:
        with_audio = await connection.scalars(
            select(Feedback.id).where(Feedback.audio_key.is_not(None))
        )
        assert set(with_audio) == {UUID(young)}
    assert await left(owner, ObservationRow) == {UUID(one) for one in old}  # the points stay
    assert await left(owner, Feedback) >= {UUID(waiting), UUID(other)}
    detail = (await boss.get(f"/feedback/{old[0]}")).json()
    assert (detail["has_audio"], len(detail["points"])) == (False, 1)
    assert error_code(await boss.get(f"/feedback/{old[0]}/audio")) == (404, "audio_deleted")


async def test_the_storage_is_down_so_the_next_hour_deletes(
    owner: AsyncEngine, bucket: Any, database: Database, storage: S3Storage, boss: Any
) -> None:
    put(bucket, "audio/a")
    await add(owner, at=datetime.now(UTC) - timedelta(days=31), audio_key="audio/a")
    broken = FeedbackRemover(database, BrokenStorage(bucket, "x"))
    await delete_old_audio_everywhere(database, broken)
    assert files(bucket) == {"audio/a"}
    await delete_old_audio_everywhere(database, FeedbackRemover(database, storage))
    assert files(bucket) == set()


# ---------- try again ----------


async def test_a_failed_feedback_is_tried_again(kitchen: Kitchen, database: Database) -> None:
    """Sarvam was down for so long that all attempts are used up."""
    kitchen.stt.error = TemporaryProviderError("stt_unavailable")
    await kitchen.change(attempts=str(MAX_ATTEMPTS - 1), ready_at="now() - interval '1 day'")
    await kitchen.process()
    assert (await kitchen.feedback()).status == "failed"
    kitchen.stt.error = None
    async with database.for_restaurant(kitchen.restaurant_id) as session:
        assert await repository.try_again(session, kitchen.restaurant_id, kitchen.feedback_id)
    await kitchen.process()
    done = await kitchen.feedback()
    assert (done.status, done.attempts, done.error_code) == ("done", 1, None)
    # The clock starts again, or the monitor would think that we needed a day.
    assert done.finished_at is not None
    assert done.finished_at - done.ready_at < timedelta(minutes=1)


async def test_try_again(boss: httpx.AsyncClient, owner: AsyncEngine, redis: Redis) -> None:
    failed = await add(owner, status="failed", audio_key="audio/a")
    async with owner.begin() as connection:
        await connection.execute(
            text("UPDATE feedback SET attempts = 5, error_code = 'stt_unavailable'")
        )

    answers = await asyncio.gather(*(boss.post(f"/feedback/{failed}/retry") for _ in range(5)))

    # Five people tap at once, and it starts one time.
    assert sorted(answer.status_code for answer in answers) == [200, 409, 409, 409, 409]
    async with owner.connect() as connection:
        row = (await connection.execute(select(Feedback))).one()
    assert (row.status, row.attempts, row.error_code) == ("queued", 0, None)
    assert await redis.llen(QUEUE_NAME) == 1


async def test_what_can_not_be_tried_again(boss: httpx.AsyncClient, owner: AsyncEngine) -> None:
    done = await add(owner, COFFEE, audio_key="audio/a")
    assert error_code(await boss.post(f"/feedback/{done}/retry")) == (409, "not_failed")
    assert error_code(await boss.post(f"/feedback/{uuid4()}/retry")) == (404, "feedback_not_found")

    without_audio = await add(owner, status="failed")  # but its text is saved
    assert (await boss.post(f"/feedback/{without_audio}/retry")).status_code == 200
    nothing_left = await add(owner, status="failed")
    async with owner.begin() as connection:
        await connection.execute(
            text("DELETE FROM transcripts WHERE feedback_id = :id"), {"id": nothing_left}
        )
    answer = await boss.post(f"/feedback/{nothing_left}/retry")
    assert error_code(answer) == (409, "audio_deleted")

    async with from_ip("10.0.0.3") as stranger:
        await log_in(stranger, "Other Cafe", "other@example.com", "owner")
        answer = await stranger.post(f"/feedback/{nothing_left}/retry")
        assert error_code(answer) == (404, "feedback_not_found")
