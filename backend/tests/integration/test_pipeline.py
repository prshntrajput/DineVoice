"""The work of the worker, with a real Postgres, S3 and FFmpeg. Only the AI is fake."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import Settings
from app.core.db import Database
from app.core.errors import PermanentProviderError, TemporaryProviderError
from app.modules.extraction.schemas import FeedbackAnalysis, Observation
from app.modules.extraction.service import ExtractionService
from app.modules.pipeline.service import FeedbackPipeline
from app.modules.search.index import SearchIndex
from app.modules.usage.budget import DailyBudget
from app.modules.usage.meter import UsageList, UsageMeter
from app.providers.interfaces import LlmAnswer, Transcript
from app.providers.s3_storage import S3Storage
from app.tables import AiUsage, Embedding, Feedback, ObservationRow, TranscriptRow
from tests.conftest import Logs
from tests.fake_embedder import FakeEmbedder
from tests.integration.conftest import OWNER_URL
from tests.sounds import make_clip

pytestmark = pytest.mark.anyio

WORDS = "Service अच्छी थी but coffee ठंडी थी"

Step = Callable[[], Awaitable[None]]


def analysis(*points: tuple[str, str]) -> FeedbackAnalysis:
    return FeedbackAnalysis(
        summary="A short summary",
        observations=[
            Observation(
                category="other",
                aspect=aspect,
                sentiment="neutral",
                observation="A point",
                evidence=evidence,
            )
            for aspect, evidence in points
        ],
    )


GOOD = analysis(("service", "Service अच्छी थी"), ("coffee", "coffee ठंडी थी"))
INVENTED = analysis(("milk", "the milk was spoiled"))


@dataclass
class FakeStt:
    provider = "sarvam"
    model = "saaras:v4"
    words: str = WORDS
    error: Exception | None = None
    during: Step | None = None
    menus: list[list[str]] = field(default_factory=list)

    async def transcribe(self, parts: list[Path], keyterms: list[str]) -> Transcript:
        self.menus.append(keyterms)
        if self.during:
            await self.during()
        if self.error:
            raise self.error
        return Transcript(text=self.words, language_code="hi-IN", language_probability=0.9)


@dataclass
class FakeLlm:
    provider = "gemini"
    model = "gemini-3.5-flash-lite"
    answer: FeedbackAnalysis = field(default_factory=lambda: GOOD)
    error: BaseException | None = None
    during: Step | None = None
    calls: int = 0
    questions: list[tuple[str, str]] = field(default_factory=list)

    async def ask[Shape: BaseModel](
        self, rules: str, data: str, shape: type[Shape]
    ) -> LlmAnswer[Shape]:
        self.calls += 1
        self.questions.append((rules, data))
        if self.during:
            await self.during()
        if self.error:
            raise self.error
        return LlmAnswer(cast(Shape, self.answer), None, input_tokens=1000, output_tokens=100)


@dataclass
class Kitchen:
    """Everything a test needs: one saved recording, fake AI, and a look at the truth."""

    pipeline: FeedbackPipeline
    stt: FakeStt
    llm: FakeLlm
    embedder: FakeEmbedder
    owner: AsyncEngine
    restaurant_id: UUID
    feedback_id: UUID

    async def process(self) -> None:
        await self.pipeline.process(self.restaurant_id, self.feedback_id)

    async def feedback(self) -> Any:
        async with self.owner.connect() as connection:
            return (await connection.execute(select(Feedback))).one()

    async def points(self) -> list[str]:
        async with self.owner.connect() as connection:
            rows = await connection.scalars(
                select(ObservationRow.aspect).order_by(ObservationRow.aspect)
            )
            return list(rows)

    async def vectors(self) -> int:
        async with self.owner.connect() as connection:
            return await connection.scalar(select(func.count()).select_from(Embedding)) or 0

    async def change(self, **values: str) -> None:
        """Change the row from outside, for example to let time pass."""
        changes = ", ".join(f"{column} = {value}" for column, value in values.items())
        async with self.owner.begin() as connection:
            await connection.execute(text(f"UPDATE feedback SET {changes}"))  # noqa: S608


@pytest.fixture(scope="session")
def clip(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    path = tmp_path_factory.mktemp("clips") / "clip.webm"
    return make_clip(path, "1", 3, "-c:a", "libopus").read_bytes()


@pytest.fixture(scope="session")
def silent_clip(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    path = tmp_path_factory.mktemp("clips") / "silent.webm"
    return make_clip(path, "0", 3, "-c:a", "libopus").read_bytes()


@pytest.fixture
async def kitchen(database: Database, owner: AsyncEngine, bucket: Any, clip: bytes) -> Kitchen:
    settings = Settings()
    storage = S3Storage(bucket, settings.s3_bucket)
    await storage.save("audio/test", clip, "audio/webm")
    restaurant_id, feedback_id = uuid4(), uuid4()
    async with owner.begin() as connection:
        values = {"r": restaurant_id, "f": feedback_id, "d": uuid4(), "s": uuid4()}
        for statement in (
            "INSERT INTO restaurants (id, name, stt_keyterms)"
            " VALUES (:r, 'Test', '{paneer tikka}')",
            "INSERT INTO devices (id, restaurant_id, name) VALUES (:d, :r, 'T1')",
            "INSERT INTO feedback (id, restaurant_id, device_id, client_submission_id,"
            " audio_key, consent_version) VALUES (:f, :r, :d, :s, 'audio/test', 'v1')",
        ):
            await connection.execute(text(statement), values)
    stt, llm, embedder = FakeStt(), FakeLlm(), FakeEmbedder()
    search_index = SearchIndex(database, embedder)
    budget = DailyBudget(database, Decimal(200))
    pipeline = FeedbackPipeline(database, storage, stt, llm, search_index, budget, settings)
    return Kitchen(pipeline, stt, llm, embedder, owner, restaurant_id, feedback_id)


async def test_a_recording_becomes_observations(kitchen: Kitchen) -> None:
    await kitchen.process()

    feedback = await kitchen.feedback()
    assert (feedback.status, feedback.attempts, feedback.error_code) == ("done", 1, None)
    assert (feedback.lock_token, feedback.locked_until) == (None, None)
    assert feedback.summary == "A short summary"
    assert 2.9 < feedback.audio_seconds < 3.1
    assert kitchen.stt.menus == [["paneer tikka"]]
    async with kitchen.owner.connect() as connection:
        transcript = (await connection.execute(select(TranscriptRow))).one()
        points = (await connection.execute(select(ObservationRow))).all()
    assert (transcript.text, transcript.language_code) == (WORDS, "hi-IN")
    assert {(p.aspect, p.evidence, p.source, p.prompt_version) for p in points} == {
        ("service", "Service अच्छी थी", "ai", Settings().extraction_prompt),
        ("coffee", "coffee ठंडी थी", "ai", Settings().extraction_prompt),
    }
    assert {p.feedback_at for p in points} == {feedback.created_at}


async def test_every_ai_call_is_paid_by_the_right_restaurant(kitchen: Kitchen) -> None:
    await kitchen.process()

    async with kitchen.owner.connect() as connection:
        calls = (await connection.execute(select(AiUsage).order_by(AiUsage.id))).all()
    assert [call.step for call in calls] == ["transcription", "extraction", "embedding"]
    assert {call.restaurant_id for call in calls} == {kitchen.restaurant_id}
    assert {call.feedback_id for call in calls[:2]} == {kitchen.feedback_id}
    assert all(call.ok and call.cost_inr > 0 for call in calls)


async def test_twenty_workers_on_one_job_do_it_once(kitchen: Kitchen) -> None:
    await asyncio.gather(*(kitchen.process() for _ in range(20)))

    assert (len(kitchen.stt.menus), kitchen.llm.calls) == (1, 1)
    assert await kitchen.points() == ["coffee", "service"]
    assert (await kitchen.feedback()).attempts == 1


async def test_a_finished_job_is_not_done_again(kitchen: Kitchen) -> None:
    await kitchen.process()
    await kitchen.process()
    assert (len(kitchen.stt.menus), kitchen.llm.calls) == (1, 1)


async def test_a_job_with_the_wrong_restaurant_does_nothing(kitchen: Kitchen) -> None:
    await kitchen.pipeline.process(uuid4(), kitchen.feedback_id)
    assert (await kitchen.feedback()).status == "queued"
    assert kitchen.stt.menus == []


async def test_a_worker_dies_after_the_transcript(kitchen: Kitchen) -> None:
    llm_was_asked = asyncio.Event()

    async def hang() -> None:
        llm_was_asked.set()
        await asyncio.sleep(60)

    kitchen.llm.during = hang
    worker = asyncio.create_task(kitchen.process())
    await llm_was_asked.wait()
    worker.cancel()  # the worker stops here, and no code of ours cleans up
    with pytest.raises(asyncio.CancelledError):
        await worker

    kitchen.llm.during = None
    await kitchen.process()
    assert (await kitchen.feedback()).status == "processing"  # the lock still holds

    await kitchen.change(locked_until="now() - interval '1 second'")
    await kitchen.process()

    assert (await kitchen.feedback()).status == "done"
    assert await kitchen.points() == ["coffee", "service"]
    assert len(kitchen.stt.menus) == 1  # Sarvam was paid once


async def test_a_slow_old_worker_can_not_save_over_the_new_one(kitchen: Kitchen) -> None:
    async def another_worker_takes_over() -> None:
        kitchen.llm.during = None
        await kitchen.change(locked_until="now() - interval '1 second'")
        await kitchen.process()
        kitchen.llm.answer = analysis(("old", "Service अच्छी थी"))

    kitchen.llm.during = another_worker_takes_over
    await kitchen.process()

    assert kitchen.llm.calls == 2
    assert await kitchen.points() == ["coffee", "service"]
    assert (await kitchen.feedback()).attempts == 2


@pytest.mark.parametrize(
    ("attempts_before", "asked_wait", "status", "minutes"),
    [
        (0, None, "queued", 1),
        (1, None, "queued", 5),
        (2, None, "queued", 15),
        (3, None, "queued", 60),
        (4, None, "queued", 120),
        (5, None, "queued", 240),
        (6, None, "queued", 480),
        (7, None, "failed", None),
        (0, 10, "queued", 1),  # our own wait is longer, so it wins
        (0, 36_000, "queued", 600),  # a daily limit: come back when it opens
    ],
)
async def test_a_service_is_down_so_try_later(
    kitchen: Kitchen,
    attempts_before: int,
    asked_wait: float | None,
    status: str,
    minutes: int | None,
) -> None:
    await kitchen.change(attempts=str(attempts_before))
    kitchen.stt.error = TemporaryProviderError("stt_unavailable", asked_wait)

    await kitchen.process()

    feedback = await kitchen.feedback()
    assert (feedback.status, feedback.error_code) == (status, "stt_unavailable")
    assert feedback.lock_token is None
    if minutes:
        async with kitchen.owner.connect() as connection:
            now = await connection.scalar(select(func.now()))
        assert now is not None
        wait = feedback.next_attempt_at - now
        # Not exact, because the clock of a computer is sometimes corrected by a second or two.
        assert abs(wait - timedelta(minutes=minutes)) < timedelta(seconds=12)
        # The monitor must not blame us for this time.
        assert feedback.ready_at == feedback.next_attempt_at
        assert feedback.finished_at is None
    else:
        assert feedback.finished_at is not None


async def test_copies_of_a_job_do_not_use_up_the_attempts(kitchen: Kitchen) -> None:
    """With a long queue, one feedback can be in Redis many times."""
    kitchen.stt.error = TemporaryProviderError("stt_unavailable")

    for _ in range(5):
        await kitchen.process()

    feedback = await kitchen.feedback()
    assert (feedback.status, feedback.attempts) == ("queued", 1)


async def test_a_later_try_clears_the_old_error(kitchen: Kitchen) -> None:
    kitchen.llm.error = TemporaryProviderError("llm_unavailable")
    await kitchen.process()
    kitchen.llm.error = None
    await kitchen.change(next_attempt_at="now()")
    await kitchen.process()

    feedback = await kitchen.feedback()
    assert (feedback.status, feedback.error_code, feedback.attempts) == ("done", None, 2)
    assert len(kitchen.stt.menus) == 1


async def test_a_refused_request_is_not_tried_again(kitchen: Kitchen) -> None:
    kitchen.llm.error = PermanentProviderError("llm_bad_request")
    await kitchen.process()
    feedback = await kitchen.feedback()
    assert (feedback.status, feedback.error_code) == ("failed", "llm_bad_request")


async def test_the_monitor_can_see_how_long_it_took(kitchen: Kitchen) -> None:
    await kitchen.change(ready_at="now() - interval '30 seconds'")
    await kitchen.process()
    feedback = await kitchen.feedback()
    assert feedback.finished_at is not None
    seconds = (feedback.finished_at - feedback.ready_at).total_seconds()
    assert 28 < seconds < 45


async def test_silence_costs_nothing(kitchen: Kitchen, bucket: Any, silent_clip: bytes) -> None:
    await S3Storage(bucket, Settings().s3_bucket).save("audio/test", silent_clip, "audio/webm")

    await kitchen.process()

    feedback = await kitchen.feedback()
    assert (feedback.status, feedback.error_code) == ("failed", "no_speech")
    async with kitchen.owner.connect() as connection:
        assert await connection.scalar(select(func.count()).select_from(AiUsage)) == 0


async def test_missing_audio_has_a_clear_error(kitchen: Kitchen) -> None:
    await kitchen.change(audio_key="'audio/nothing-here'")
    await kitchen.process()
    feedback = await kitchen.feedback()
    assert (feedback.status, feedback.error_code) == ("failed", "audio_missing")


async def test_three_bad_answers_go_to_a_person(kitchen: Kitchen) -> None:
    kitchen.llm.answer = INVENTED

    await kitchen.process()

    feedback = await kitchen.feedback()
    assert (feedback.status, feedback.error_code) == ("needs_review", "bad_ai_answer")
    assert kitchen.llm.calls == 3
    assert await kitchen.points() == []
    async with kitchen.owner.connect() as connection:
        assert await connection.scalar(select(TranscriptRow.text)) == WORDS


async def test_the_worker_asks_the_ai_the_same_as_the_evals(kitchen: Kitchen) -> None:
    """If not, our scores would measure something that no customer ever gets."""
    kitchen.llm.answer = INVENTED
    await kitchen.process()

    llm_in_evals = FakeLlm(answer=INVENTED)
    service = ExtractionService(llm_in_evals, Settings().extraction_prompt, UsageMeter(UsageList()))
    result = await service.extract(WORDS)

    assert kitchen.llm.questions == llm_in_evals.questions
    assert len(kitchen.llm.questions) == result.tries == 3


async def test_feedback_without_any_point_is_done(kitchen: Kitchen) -> None:
    kitchen.llm.answer = analysis()
    await kitchen.process()
    assert (await kitchen.feedback()).status == "done"
    assert await kitchen.points() == []


async def test_new_points_can_be_found_by_meaning_right_away(kitchen: Kitchen) -> None:
    await kitchen.process()
    assert await kitchen.vectors() == 2


@pytest.mark.parametrize(
    "error", [TemporaryProviderError("embedder_unavailable"), PermanentProviderError("bad_vectors")]
)
async def test_missing_vectors_never_undo_a_finished_feedback(
    kitchen: Kitchen, error: Exception
) -> None:
    kitchen.embedder.error = error
    await kitchen.process()

    feedback = await kitchen.feedback()
    assert (feedback.status, feedback.error_code, feedback.lock_token) == ("done", None, None)
    assert await kitchen.points() == ["coffee", "service"]
    assert await kitchen.vectors() == 0


async def test_slow_vectors_never_undo_a_finished_feedback(kitchen: Kitchen) -> None:
    async def hang() -> None:
        await asyncio.sleep(60)

    kitchen.embedder.during = hang
    kitchen.pipeline._job_seconds = 1.5
    await kitchen.process()

    feedback = await kitchen.feedback()
    assert (feedback.status, feedback.error_code) == ("done", None)


async def test_a_job_that_takes_too_long_is_stopped(kitchen: Kitchen) -> None:
    async def hang() -> None:
        await asyncio.sleep(60)

    kitchen.llm.during = hang
    kitchen.pipeline._job_seconds = 1.5
    await kitchen.process()
    feedback = await kitchen.feedback()
    assert (feedback.status, feedback.error_code) == ("queued", "job_too_slow")


async def test_no_database_connection_is_held_while_the_ai_works(
    kitchen: Kitchen, app_engine: AsyncEngine
) -> None:
    held: list[int] = []

    async def look() -> None:
        held.append(cast(Any, app_engine.pool).checkedout())

    kitchen.stt.during = kitchen.llm.during = kitchen.embedder.during = look
    await kitchen.process()

    assert held == [0, 0, 0]


async def test_the_log_has_no_customer_words(kitchen: Kitchen, logs: Logs) -> None:
    await kitchen.process()

    (line,) = logs.of("feedback_read")
    assert (line["attempt"], line["status"]) == (1, "done")
    assert "coffee" not in logs.text
    assert "अच्छी" not in logs.text


def test_the_worker_knows_the_job_that_the_api_sends(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", OWNER_URL)
    from app.core.queue import PROCESS_FEEDBACK
    from app.worker import broker

    assert broker.find_task(PROCESS_FEEDBACK) is not None
