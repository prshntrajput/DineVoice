"""A very busy evening: many tablets send at the same time, and then the worker crashes.

uv run python -m loadtest.run
uv run python -m loadtest.run --uploads 200 --seconds 60 --tablets 25 --jobs 20 --no-crash

Everything is real, except Sarvam and Google. It uses its own database, bucket and Redis number.
"""

import argparse
import asyncio
import os
import random
import signal
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.config import BACKEND_DIR, Settings
from app.core.cookies import DEVICE_COOKIE
from app.core.queue import RedisJobQueue, create_broker
from app.core.tokens import hash_token, new_token
from app.providers.s3_storage import create_s3_client

NAME = "dinevoice_load"
SERVER = "localhost:5432"
OWNER_URL = f"postgresql+asyncpg://dinevoice_owner:dev@{SERVER}"
API = "http://127.0.0.1:8010/api/v1"
RESTAURANTS = 5
SENT_TWICE = 0.1  # the tablet did not hear our answer, so it sends the same recording again
MAX_WAIT_SECONDS = 240

os.environ |= {
    "APP_ENV": "test",
    "DATABASE_URL": f"postgresql+asyncpg://app_user:dev@{SERVER}/{NAME}",
    "SWEEPER_DATABASE_URL": f"postgresql+asyncpg://app_sweeper:dev@{SERVER}/{NAME}",
    "MIGRATION_DATABASE_URL": f"{OWNER_URL}/{NAME}",
    "REDIS_URL": "redis://localhost:6379/1",
    "S3_URL": "http://localhost:8333",
    "S3_ACCESS_KEY": "dev-access-key",
    "S3_SECRET_KEY": "dev-secret-key",
    "S3_BUCKET": "dinevoice-load",
    # Never the real keys. A mistake in this test must not cost money.
    "SARVAM_API_KEY": "fake",
    "GEMINI_API_KEY": "fake",
    "LANGFUSE_PUBLIC_KEY": "",
    "LANGFUSE_SECRET_KEY": "",
}


@dataclass
class Sent:
    codes: Counter[int] = field(default_factory=Counter)
    seconds: list[float] = field(default_factory=list)
    ids: dict[UUID, set[str]] = field(default_factory=dict)


class Programs:
    """The API, the worker and the scheduler, each one as its own process."""

    def __init__(self, logs: Path, jobs_at_once: int) -> None:
        self._logs = logs
        self._jobs_at_once = jobs_at_once
        self._running: dict[str, subprocess.Popen[bytes]] = {}

    def start(self, name: str, *command: str) -> None:
        with (self._logs / f"{name}.log").open("ab") as log:
            self._running[name] = subprocess.Popen(  # noqa: S603
                [sys.executable, "-m", *command],
                cwd=BACKEND_DIR,
                stdout=log,
                stderr=log,
                start_new_session=True,
            )

    def start_worker(self) -> None:
        flags = ("--workers", "1", "--max-async-tasks", str(self._jobs_at_once))
        self.start(
            "worker", "taskiq", "worker", "loadtest.worker:broker", *flags, "--no-configure-logging"
        )

    def kill(self, name: str) -> None:
        """Like a power cut. The program can't say goodbye or finish anything."""
        os.killpg(self._running[name].pid, signal.SIGKILL)
        self._running.pop(name).wait()

    def memory_in_mb(self, name: str) -> int:
        """The most that it ever used, together with its child processes."""
        found = subprocess.run(  # noqa: S603
            ["ps", "-o", "pid=", "-g", str(self._running[name].pid)],  # noqa: S607
            capture_output=True,
            text=True,
            check=False,
        )
        most = 0
        for pid in found.stdout.split():
            for line in Path(f"/proc/{pid}/status").read_text().splitlines():
                if line.startswith("VmHWM"):
                    most += int(line.split()[1])
        return most // 1024

    def stop_all(self) -> None:
        for name in list(self._running):
            self.kill(name)


def make_tables() -> None:
    subprocess.run(  # noqa: S603
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        check=True,
        capture_output=True,
    )


async def make_empty_world() -> AsyncEngine:
    server = create_async_engine(f"{OWNER_URL}/postgres", isolation_level="AUTOCOMMIT")
    async with server.connect() as connection:
        await connection.execute(text(f"DROP DATABASE IF EXISTS {NAME} WITH (FORCE)"))
        await connection.execute(text(f"CREATE DATABASE {NAME}"))
    await server.dispose()
    make_tables()
    settings = Settings()
    s3 = create_s3_client(settings)
    if settings.s3_bucket not in [found["Name"] for found in s3.list_buckets()["Buckets"]]:
        s3.create_bucket(Bucket=settings.s3_bucket)
    redis = Redis.from_url(str(settings.redis_url))
    await redis.flushdb()
    await redis.aclose()
    return create_async_engine(f"{OWNER_URL}/{NAME}")


async def make_tablets(owner: AsyncEngine, count: int) -> list[str]:
    tokens = [new_token() for _ in range(count)]
    async with owner.begin() as connection:
        cafes = [
            await connection.scalar(
                text("INSERT INTO restaurants (name) VALUES (:name) RETURNING id"),
                {"name": f"Cafe {n}"},
            )
            for n in range(RESTAURANTS)
        ]
        for n, token in enumerate(tokens):
            await connection.execute(
                text("INSERT INTO devices (restaurant_id, name, token_hash) VALUES (:r, :n, :t)"),
                {"r": cafes[n % RESTAURANTS], "n": f"Table {n}", "t": hash_token(token)},
            )
    return tokens


def make_recording(folder: Path) -> bytes:
    """15 seconds, in the same format as Chrome on an Android tablet."""
    path = folder / "clip.webm"
    sound = "aevalsrc='0.3*sin(880*PI*t)*(0.6+0.4*sin(7*t))':d=15:s=48000"
    subprocess.run(  # noqa: S603
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", sound, "-c:a", "libopus", str(path)],  # noqa: S607
        check=True,
    )
    return path.read_bytes()


async def wait_for_api() -> None:
    async with httpx.AsyncClient() as client:
        for _ in range(100):
            try:
                if (await client.get(f"{API}/health/ready")).is_success:
                    return
            except httpx.TransportError:
                await asyncio.sleep(0.2)
    raise RuntimeError("The API did not start")


async def send_all(tokens: list[str], audio: bytes, uploads: int, seconds: float) -> Sent:
    """Each recording at a random moment, as real customers do it."""
    sent = Sent()

    async def send(client: httpx.AsyncClient, number: int) -> None:
        await asyncio.sleep(random.uniform(0, seconds))  # noqa: S311
        submission = uuid4()
        times_left = 2 if random.random() < SENT_TWICE else 1  # noqa: S311
        while times_left:
            started = time.perf_counter()
            answer = await client.post(
                f"{API}/feedback",
                cookies={DEVICE_COOKIE: tokens[number % len(tokens)]},
                data={"client_submission_id": str(submission), "consent_version": "v1"},
                files={"audio": ("clip.webm", audio, "audio/webm")},
            )
            sent.seconds.append(time.perf_counter() - started)
            sent.codes[answer.status_code] += 1
            if answer.status_code == 429:  # the tablet waits and sends it again
                await asyncio.sleep(int(answer.headers["Retry-After"]))
                continue
            times_left -= 1
            if answer.is_success:
                sent.ids.setdefault(submission, set()).add(answer.json()["feedback_id"])

    limits = httpx.Limits(max_connections=100)
    async with httpx.AsyncClient(timeout=60, limits=limits) as client:
        await asyncio.gather(*(send(client, number) for number in range(uploads)))
    return sent


NOT_READ = "SELECT count(*) FROM feedback WHERE status IN ('queued', 'processing')"
WITHOUT_VECTOR = (
    "SELECT count(*) FROM observations o LEFT JOIN embeddings e ON e.observation_id = o.id"
    " WHERE e.observation_id IS NULL"
)


async def wait_until_none(owner: AsyncEngine, what: str, max_seconds: float) -> int:
    """How many are left at the end. It should be 0."""
    give_up_at = time.perf_counter() + max_seconds
    while True:
        async with owner.connect() as connection:
            left = await connection.scalar(text(what)) or 0
        if not left or time.perf_counter() > give_up_at:
            return left
        await asyncio.sleep(0.5)


async def repair_vectors(owner: AsyncEngine) -> None:
    """The feedback is saved before its vector is made. After a crash in between, a timed job
    makes the missing ones. It comes every 10 minutes, and here we don't wait for it."""
    missing = await wait_until_none(owner, WITHOUT_VECTOR, 5)
    print(f"vectors missing           {missing}")
    if missing:
        broker = create_broker(Settings())
        async with owner.connect() as connection:
            for cafe in await connection.scalars(text("SELECT id FROM restaurants")):
                await RedisJobQueue(broker).add_missing_vectors(cafe)
        await broker.shutdown()
        print(f"after the repair          {await wait_until_none(owner, WITHOUT_VECTOR, 20)}")


def middle_and_slow(seconds: list[float]) -> str:
    cuts = statistics.quantiles(seconds, n=20)
    return f"half in {cuts[9]:.2f} s, 95% in {cuts[18]:.2f} s, slowest {max(seconds):.2f} s"


async def report(owner: AsyncEngine, sent: Sent) -> bool:
    async with owner.connect() as connection:
        rows = (
            await connection.execute(
                text(
                    "SELECT f.id::text, f.client_submission_id, f.status, f.attempts,"
                    " (SELECT count(*) FROM observations o WHERE o.feedback_id = f.id) AS points,"
                    " (SELECT count(*) FROM embeddings e WHERE e.restaurant_id = f.restaurant_id"
                    "  AND e.observation_id IN (SELECT id FROM observations"
                    "  WHERE feedback_id = f.id)) AS vectors,"
                    " extract(epoch FROM finished_at - ready_at)::float AS seconds"
                    " FROM feedback f"
                )
            )
        ).all()
        paid_twice = await connection.scalar(
            text(
                "SELECT count(*) FROM (SELECT 1 FROM ai_usage WHERE step = 'extraction'"
                " GROUP BY feedback_id HAVING count(*) > 1) AS again"
            )
        )
    good = [r for r in rows if (r.status, r.points, r.vectors) == ("done", 1, 1)]
    saved = {row.client_submission_id: {row.id} for row in rows}
    lost = [submission for submission in sent.ids if submission not in saved]

    print(f"answers of the API        {dict(sent.codes)}")
    print(f"time of one upload        {middle_and_slow(sent.seconds)}")
    print(f"recordings sent           {len(sent.ids)} ({len(sent.seconds)} uploads)")
    print(f"recordings saved          {len(rows)}")
    print(f"read, with its point      {len(good)}, states: {dict(Counter(r.status for r in rows))}")
    print(f"lost                      {len(lost)}")
    print(f"needed a second attempt   {sum(row.attempts > 1 for row in rows)}")
    print(f"paid twice for the LLM    {paid_twice}")
    print(f"from upload to finished   {middle_and_slow([r.seconds for r in good])}")
    return not lost and sent.ids == saved and len(good) == len(rows)


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--uploads", type=int, default=200)
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--tablets", type=int, default=25)
    parser.add_argument("--jobs", type=int, default=20, help="jobs that the worker does at once")
    parser.add_argument("--no-crash", action="store_true")
    options = parser.parse_args()

    with tempfile.TemporaryDirectory() as folder:
        owner = await make_empty_world()
        tokens = await make_tablets(owner, options.tablets)
        audio = make_recording(Path(folder))
        logs = BACKEND_DIR / "loadtest" / "logs"
        logs.mkdir(exist_ok=True)
        programs = Programs(logs, options.jobs)
        try:
            programs.start("api", "uvicorn", "app.main:app", "--port", "8010")
            programs.start_worker()
            programs.start(
                "scheduler", "taskiq", "scheduler", "loadtest.worker:scheduler",
                "--no-configure-logging",
            )  # fmt: skip
            await wait_for_api()

            async def crash() -> None:
                await asyncio.sleep(options.seconds / 2)
                programs.kill("worker")
                print("the worker crashed, and a new one starts")
                programs.start_worker()

            sending = send_all(tokens, audio, options.uploads, options.seconds)
            if options.no_crash:
                sent = await sending
            else:
                sent, _ = await asyncio.gather(sending, crash())
            last_upload = time.perf_counter()
            await wait_until_none(owner, NOT_READ, MAX_WAIT_SECONDS)
            seconds = time.perf_counter() - last_upload
            print(f"all read                  {seconds:.0f} s after the last upload")
            await repair_vectors(owner)
            print(
                f"most memory               API {programs.memory_in_mb('api')} MB,"
                f" worker {programs.memory_in_mb('worker')} MB"
            )
            everything_is_fine = await report(owner, sent)
        finally:
            programs.stop_all()
            await owner.dispose()
    print("Nothing was lost." if everything_is_fine else "SOMETHING IS WRONG, see above.")
    return 0 if everything_is_fine else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
