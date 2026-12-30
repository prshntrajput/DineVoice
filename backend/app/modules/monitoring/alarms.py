"""Decides when to send a message. Too many messages are as bad as none, nobody reads them."""

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.modules.monitoring.checks import Problem

REMIND_AFTER_SECONDS = 60 * 60
# A problem that comes and goes every minute must not send a message every minute.
SOLVED_AFTER_SECONDS = 5 * 60


@dataclass
class OpenAlarm:
    text: str
    told_at: float
    seen_at: float


class Alarms:
    def __init__(
        self,
        send: Callable[[str], Awaitable[bool]],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """If "send" says False, the message did not arrive, and the next look tries it again."""
        self._send = send
        self._clock = clock
        self._open: dict[str, OpenAlarm] = {}

    async def update(self, problems: list[Problem], saw_everything: bool = True) -> None:
        """Call it after each look. A new problem is told at once, an old one every hour."""
        now = self._clock()
        for problem in problems:
            alarm = self._open.get(problem.name)
            if alarm:
                alarm.text, alarm.seen_at = problem.text, now
            if alarm is None or now - alarm.told_at >= REMIND_AFTER_SECONDS:
                if await self._send(f"Problem: {problem.text}"):
                    self._open[problem.name] = OpenAlarm(problem.text, told_at=now, seen_at=now)

        if not saw_everything:
            return  # without the database we don't know if the other problems are solved
        for name, alarm in list(self._open.items()):
            if now - alarm.seen_at >= SOLVED_AFTER_SECONDS and await self._send(
                f"Solved. It was: {alarm.text}"
            ):
                del self._open[name]
