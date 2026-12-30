"""Watches everything and tells us when something is wrong.

uv run python -m app.monitor

It is a program of its own. Inside of the worker, it would stop together with the worker, and
nobody would hear about it.
"""

import asyncio
import logging

import httpx

import app.tables  # noqa: F401 - SQLAlchemy must know all tables before the first query
from app.core.config import get_settings
from app.core.db import create_engine
from app.core.heartbeat import Heartbeat
from app.core.logs import set_up_logs
from app.modules.monitoring.alarms import Alarms
from app.modules.monitoring.service import Monitor
from app.providers.webhook import Webhook

SECONDS_BETWEEN = 60

logger = logging.getLogger("app.monitor")


async def main() -> None:
    settings = get_settings()
    if settings.sweeper_database_url is None:
        raise RuntimeError("Set SWEEPER_DATABASE_URL first. See .env.example")
    async with httpx.AsyncClient() as client:
        webhook = Webhook(settings.alert_webhook_url, client)
        monitor = Monitor(
            create_engine(settings.sweeper_database_url, pool_size=1),
            Heartbeat(settings.redis_url),
            Alarms(webhook.send),
            settings.max_rupees_per_day,
            expects_backups=bool(settings.s3_backup_bucket),
        )
        logger.info("monitor_started", extra={"has_webhook": webhook.has_address})
        while True:
            await monitor.look()
            await asyncio.sleep(SECONDS_BETWEEN)


if __name__ == "__main__":
    set_up_logs()
    asyncio.run(main())
