"""The daily copy, with a real storage and a made-up copy.

pg_dump itself is not tested here, because it must fit the version of Postgres. infra/smoke.sh
makes a real copy and restores it.
"""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import PostgresDsn
from redis.asyncio import Redis

from app.backup import NAME, BackupFailed, Backups, dump, look
from app.core.config import Settings
from app.core.heartbeat import BACKUP, Heartbeat
from tests.conftest import Logs

pytestmark = pytest.mark.anyio


class Storage:
    """The bucket, and a copy machine that we can break."""

    def __init__(self, client: Any) -> None:  # noqa: ANN401
        self.client = client
        self.name = Settings().s3_bucket
        self.works = True
        self.backups = Backups(client, self.name, self.copy)

    async def copy(self, file: Path) -> None:
        if not self.works:
            raise BackupFailed("no connection")
        await asyncio.to_thread(file.write_bytes, b"all tables")

    def add(self, *days_old: float) -> list[str]:
        names = [(datetime.now(UTC) - timedelta(days=days)).strftime(NAME) for days in days_old]
        for name in names:
            self.put(name)
        return names

    def put(self, name: str) -> None:
        self.client.put_object(Bucket=self.name, Key=name, Body=b"old")


@pytest.fixture
def storage(bucket: Any) -> Storage:  # noqa: ANN401
    return Storage(bucket)


@pytest.fixture
async def heartbeat(redis: Redis) -> AsyncIterator[Heartbeat]:
    heartbeat = Heartbeat(Settings().redis_url)
    yield heartbeat
    await heartbeat.close()


async def test_a_copy_can_be_fetched_again(storage: Storage, tmp_path: Path) -> None:
    name = await storage.backups.make()
    assert storage.backups.names() == [name]
    storage.backups.get(name, tmp_path / "copy")
    assert (tmp_path / "copy").read_bytes() == b"all tables"


async def test_one_copy_each_day(storage: Storage, heartbeat: Heartbeat) -> None:
    await look(storage.backups, heartbeat)
    await look(storage.backups, heartbeat)  # like after a restart
    assert len(storage.backups.names()) == 1
    assert await heartbeat.is_there(BACKUP)


async def test_the_next_day_makes_a_new_one(storage: Storage, heartbeat: Heartbeat) -> None:
    (yesterday,) = storage.add(1.001)
    await look(storage.backups, heartbeat)
    names = storage.backups.names()
    assert len(names) == 2 and names[0] == yesterday


async def test_old_copies_go_away(storage: Storage, heartbeat: Heartbeat) -> None:
    _, _, thirteen, today = storage.add(40, 14.1, 13.9, 0.5)
    storage.put("something-else.txt")
    await look(storage.backups, heartbeat)
    assert storage.backups.names() == [thirteen, today]
    found = storage.client.list_objects_v2(Bucket=storage.name)["Contents"]
    assert "something-else.txt" in [file["Key"] for file in found]


async def test_a_failed_copy_deletes_nothing(
    storage: Storage, heartbeat: Heartbeat, logs: Logs
) -> None:
    old = storage.add(40, 30)
    storage.works = False
    await look(storage.backups, heartbeat)
    assert storage.backups.names() == old
    assert not await heartbeat.is_there(BACKUP)  # so the monitor will tell us
    assert [line["reason"] for line in logs.of("backup_failed")] == ["BackupFailed"]


async def test_the_newest_copy_stays_even_if_it_is_old(storage: Storage) -> None:
    *_, newest = storage.add(40, 30)
    await storage.backups.delete_old()
    assert storage.backups.names() == [newest]


async def test_the_storage_is_down(heartbeat: Heartbeat, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.providers.s3_storage import create_s3_client

    monkeypatch.setenv("S3_URL", "http://localhost:1")
    await look(Storage(create_s3_client(Settings())).backups, heartbeat)
    assert not await heartbeat.is_there(BACKUP)


async def test_pg_dump_says_why_it_failed(tmp_path: Path) -> None:
    url = PostgresDsn("postgresql+asyncpg://somebody:secret-pw@localhost:1/nothing")
    with pytest.raises(BackupFailed, match="port 1 failed") as error:
        await dump(url, tmp_path / "copy")
    assert "secret-pw" not in str(error.value)
