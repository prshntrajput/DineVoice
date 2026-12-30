"""How much money the AI may cost in one day. A bug or an attack can't make a surprise bill."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.core.days import start_of
from app.core.db import Database
from app.core.errors import OwnLimitReached
from app.modules.restaurants.service import get_settings_of
from app.modules.usage.models import AiUsage

DAILY_LIMIT = "daily_limit"


class DailyBudget:
    """Ten jobs at the same moment can all still see money, so the limit can be passed by the
    price of ten feedbacks. That is about 4 rupees, and a lock for it would slow down everybody."""

    def __init__(self, database: Database, rupees_per_day: Decimal) -> None:
        self._database = database
        self.rupees_per_day = rupees_per_day

    async def check(self, restaurant_id: UUID, now: datetime | None = None) -> None:
        """Ask this before each job that costs money."""
        now = now or datetime.now(UTC)
        spent, tomorrow = await self._today(restaurant_id, now)
        if spent >= self.rupees_per_day:
            raise OwnLimitReached(DAILY_LIMIT, retry_after=(tomorrow - now).total_seconds())

    async def spent_today(self, restaurant_id: UUID, now: datetime | None = None) -> Decimal:
        spent, _ = await self._today(restaurant_id, now or datetime.now(UTC))
        return spent

    async def _today(self, restaurant_id: UUID, now: datetime) -> tuple[Decimal, datetime]:
        """What today has cost, and when tomorrow starts. The day is that of the restaurant."""
        zone = ZoneInfo((await get_settings_of(self._database, restaurant_id)).timezone)
        today = now.astimezone(zone).date()
        async with self._database.for_restaurant(restaurant_id) as session:
            spent = await session.scalar(
                select(func.coalesce(func.sum(AiUsage.cost_inr), 0)).where(
                    AiUsage.restaurant_id == restaurant_id,
                    AiUsage.created_at >= start_of(today, zone),
                )
            )
        return spent or Decimal(0), start_of(today, zone, days_later=1)
