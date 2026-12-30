"""One look at everything, every minute."""

import logging
import time
from collections.abc import Callable
from decimal import Decimal

from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.heartbeat import BACKUP, SWEEP, Heartbeat
from app.modules.monitoring import checks
from app.modules.monitoring.alarms import Alarms
from app.modules.monitoring.checks import Problem

logger = logging.getLogger(__name__)

WHAT_IT_MEANS = {
    SWEEP: Problem(
        "worker_stopped",
        "The worker or the scheduler stands still. New recordings are saved, but nobody"
        " reads them.",
    ),
    BACKUP: Problem(
        "no_backup", "There is no new copy of the database. Look into the logs of the backup."
    ),
}


class Monitor:
    def __init__(
        self,
        engine: AsyncEngine,
        heartbeat: Heartbeat,
        alarms: Alarms,
        rupees_per_day: Decimal,
        expects_backups: bool = False,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._engine = engine
        self._heartbeat = heartbeat
        self._alarms = alarms
        self._rupees_per_day = rupees_per_day
        self._signs = [SWEEP, BACKUP] if expects_backups else [SWEEP]
        self._clock = clock
        self._started_at = clock()

    async def look(self) -> None:
        """It never raises an error. A monitor that stops when something breaks is useless."""
        problems = await self._look_for_signs_of_life()
        in_database = await self._look_into_the_database()
        if in_database is None:
            problems.append(Problem("database_down", "Postgres does not answer."))
        await self._alarms.update(
            problems + (in_database or []), saw_everything=in_database is not None
        )

    async def _look_for_signs_of_life(self) -> list[Problem]:
        # When all programs start together, the first signs need a moment.
        running_for = self._clock() - self._started_at
        try:
            return [
                WHAT_IT_MEANS[sign]
                for sign in self._signs
                if not await self._heartbeat.is_there(sign) and running_for >= sign.lasts_seconds
            ]
        except (RedisError, OSError):
            return [Problem("redis_down", "Redis does not answer. New recordings are still saved.")]

    async def _look_into_the_database(self) -> list[Problem] | None:
        try:
            async with self._engine.connect() as connection:
                return [
                    *await checks.look_at_feedback(connection),
                    *await checks.look_at_refusals(connection),
                    *await checks.look_at_ai_calls(connection),
                    *await checks.look_at_costs(connection, self._rupees_per_day),
                ]
        except (SQLAlchemyError, OSError, TimeoutError) as error:
            logger.warning("monitor_sees_no_database", extra={"reason": type(error).__name__})
            return None
