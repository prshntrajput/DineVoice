"""Makes the report of last week: first the facts from SQL, then the words from the AI.

The order matters. If the AI is down, the owner still has the numbers, and the words come later.
"""

import logging
from datetime import UTC, date, datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from app.core.db import Database
from app.core.errors import PermanentProviderError, TemporaryProviderError
from app.modules.reports import repository
from app.modules.reports.facts import count_week, last_week, look_up_examples
from app.modules.reports.models import Report
from app.modules.reports.schemas import Facts
from app.modules.reports.writer import MIN_FEEDBACKS, ReportWriter
from app.modules.restaurants.service import get_settings_of, list_restaurant_ids
from app.modules.usage.budget import DailyBudget
from app.modules.usage.meter import UsageMeter, UsageTable
from app.providers.interfaces import JobQueue

logger = logging.getLogger(__name__)


async def ask_for_reports(database: Database, jobs: JobQueue) -> None:
    """One job for each restaurant. So a problem in one of them can't stop the others."""
    for restaurant_id in await list_restaurant_ids(database):
        await jobs.add_report(restaurant_id)


class ReportMaker:
    def __init__(self, database: Database, writer: ReportWriter, budget: DailyBudget) -> None:
        self._database = database
        self._writer = writer
        self._budget = budget

    async def make(self, restaurant_id: UUID, now: datetime | None = None) -> None:
        """Safe to call every hour. If the report is finished, it only looks and does nothing."""
        zone = ZoneInfo((await get_settings_of(self._database, restaurant_id)).timezone)
        week = last_week((now or datetime.now(UTC)).astimezone(zone))
        if week is None:
            return
        async with self._database.for_restaurant(restaurant_id) as session:
            report = await repository.find_week(session, restaurant_id, *week)
        if report is None:
            report = await self._save_facts(restaurant_id, zone, *week)
        if report is None or report.words_status != "waiting":
            return
        try:
            await self._add_words(report)
        except (TemporaryProviderError, PermanentProviderError) as error:
            # It is still "waiting", so the next hour tries again.
            logger.warning(
                "report_has_no_words", extra={"report_id": report.id, "reason": error.code}
            )

    async def _save_facts(
        self, restaurant_id: UUID, zone: ZoneInfo, from_day: date, to_day: date
    ) -> Report | None:
        facts = await count_week(self._database, restaurant_id, zone, from_day, to_day)
        if facts.now.feedbacks == 0 and facts.not_read == 0:
            return None  # nobody spoke, so there is nothing to report
        enough = facts.now.feedbacks >= MIN_FEEDBACKS
        async with self._database.for_restaurant(restaurant_id) as session:
            await repository.save_facts(
                session, restaurant_id, facts, "waiting" if enough else "too_few"
            )
            return await repository.find_week(session, restaurant_id, from_day, to_day)

    async def _add_words(self, report: Report) -> None:
        await self._budget.check(report.restaurant_id)
        facts = Facts.model_validate(report.facts)
        async with self._database.for_restaurant(report.restaurant_id) as session:
            week = await look_up_examples(session, report.restaurant_id, facts)

        # No transaction is open here, because the AI can need many seconds.
        usage = UsageMeter(UsageTable(self._database, report.restaurant_id))
        words = await self._writer.write(week, usage)

        async with self._database.for_restaurant(report.restaurant_id) as session:
            await repository.save_words(
                session, report, words, self._writer.prompt_version, self._writer.model
            )
        logger.info("report_finished", extra={"report_id": report.id, "words": bool(words)})
