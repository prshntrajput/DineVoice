"""Copies the whole database to the storage once a day, and gets a copy back.

uv run python -m app.backup make                  one copy, now
uv run python -m app.backup every-day             for production: one copy each day, forever
uv run python -m app.backup list
uv run python -m app.backup get NAME FILE         then: pg_restore --dbname=... FILE

The audio is not in it. It lives in the storage already, and is deleted after 30 days.
"""

import argparse
import asyncio
import logging
import os
import sys
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from boto3.exceptions import S3UploadFailedError  # type: ignore[import-untyped]
from botocore.exceptions import BotoCoreError, ClientError  # type: ignore[import-untyped]
from pydantic import PostgresDsn
from redis.exceptions import RedisError

from app.core.config import Settings, get_settings
from app.core.heartbeat import BACKUP, Heartbeat
from app.core.logs import set_up_logs
from app.providers.s3_storage import create_s3_client

ONE_DAY = timedelta(days=1)
KEEP = timedelta(days=14)
LOOK_AGAIN_SECONDS = 15 * 60
NAME = "dinevoice-%Y-%m-%dT%H-%M-%SZ.dump"

logger = logging.getLogger("app.backup")


class BackupFailed(Exception):
    pass


# None of them may stop the program, because tomorrow it could work again.
PROBLEMS = (BackupFailed, BotoCoreError, ClientError, S3UploadFailedError, RedisError, OSError)


class Backups:
    def __init__(
        self,
        client: Any,  # noqa: ANN401
        bucket: str,
        dump: Callable[[Path], Awaitable[None]],
    ) -> None:
        self._client = client
        self._bucket = bucket
        self._dump = dump

    def names(self) -> list[str]:
        """The oldest is first, because the time is in the name. Other files are not ours."""
        pages = self._client.get_paginator("list_objects_v2").paginate(Bucket=self._bucket)
        names = [entry["Key"] for page in pages for entry in page.get("Contents", [])]
        return sorted(name for name in names if time_of(name))

    async def make(self) -> str:
        name = datetime.now(UTC).strftime(NAME)
        with TemporaryDirectory() as folder:
            file = Path(folder) / name
            await self._dump(file)
            await asyncio.to_thread(self._client.upload_file, str(file), self._bucket, name)
            logger.info("backup_made", extra={"backup": name, "bytes": file.stat().st_size})
        return name

    async def make_if_old(self) -> None:
        names = await asyncio.to_thread(self.names)
        if not names or age(names[-1]) >= ONE_DAY:
            await self.make()

    async def delete_old(self) -> None:
        """The newest one stays, whatever its age. An old copy is better than none."""
        for name in (await asyncio.to_thread(self.names))[:-1]:
            if age(name) > KEEP:
                await asyncio.to_thread(self._client.delete_object, Bucket=self._bucket, Key=name)
                logger.info("backup_deleted", extra={"backup": name})

    def get(self, name: str, file: Path) -> None:
        self._client.download_file(self._bucket, name, str(file))


def time_of(name: str) -> datetime | None:
    try:
        return datetime.strptime(name, NAME).replace(tzinfo=UTC)
    except ValueError:
        return None


def age(name: str) -> timedelta:
    return datetime.now(UTC) - (time_of(name) or datetime.min.replace(tzinfo=UTC))


async def dump(database_url: PostgresDsn, file: Path) -> None:
    host = database_url.hosts()[0]
    program = await asyncio.create_subprocess_exec(
        "pg_dump",
        "--format=custom",
        f"--file={file}",
        env={
            "PATH": os.environ["PATH"],
            "PGHOST": host["host"] or "",
            "PGPORT": str(host["port"] or 5432),
            "PGUSER": host["username"] or "",
            # Not in the command itself, because everybody on the computer can see those.
            "PGPASSWORD": host["password"] or "",
            "PGDATABASE": (database_url.path or "").removeprefix("/"),
        },
        stderr=asyncio.subprocess.PIPE,
    )
    _, problem = await program.communicate()
    if program.returncode != 0:
        # pg_dump talks about tables and connections here, and never about what is in a row.
        raise BackupFailed(problem.decode(errors="replace").strip()[-500:])


async def look(backups: Backups, heartbeat: Heartbeat) -> None:
    """It asks the storage how old the newest copy is. So a restart makes no second one, and a
    day when this computer was off is made up for at once."""
    try:
        await backups.make_if_old()
        await backups.delete_old()
        await heartbeat.beat(BACKUP)  # the monitor misses it when no new copy comes
    except PROBLEMS as error:
        logger.error("backup_failed", extra={"reason": type(error).__name__})


def create_backups(settings: Settings) -> Backups:
    if settings.migration_database_url is None or not settings.s3_backup_bucket:
        raise SystemExit("Set MIGRATION_DATABASE_URL and S3_BACKUP_BUCKET. See .env.example")
    return Backups(
        create_s3_client(settings),
        settings.s3_backup_bucket,
        partial(dump, settings.migration_database_url),
    )


async def main() -> None:
    parser = argparse.ArgumentParser(description="Copies of the database.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("make")
    commands.add_parser("every-day")
    commands.add_parser("list")
    get = commands.add_parser("get")
    get.add_argument("name")
    get.add_argument("file", type=Path)
    args = parser.parse_args()

    settings = get_settings()
    backups = create_backups(settings)
    if args.command == "make":
        print(await backups.make())
    elif args.command == "every-day":
        heartbeat = Heartbeat(settings.redis_url)
        while True:
            await look(backups, heartbeat)
            await asyncio.sleep(LOOK_AGAIN_SECONDS)
    elif args.command == "list":
        print("\n".join(backups.names()) or "There are no copies yet.")
    else:
        backups.get(args.name, args.file)


if __name__ == "__main__":
    set_up_logs()
    try:
        asyncio.run(main())
    except BackupFailed as error:
        sys.exit(f"pg_dump failed: {error}")
