from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.core.days import start_of
from app.core.db import Database
from app.modules.feedback.models import Feedback
from app.modules.restaurants.service import get_settings_of
from app.modules.usage.budget import DAILY_LIMIT, DailyBudget
from app.modules.usage.models import AiUsage
from app.modules.usage.schemas import AiCost, AiToday, StepCost


async def ai_today(
    database: Database, budget: DailyBudget, restaurant_id: UUID, now: datetime | None = None
) -> AiToday:
    spent = await budget.spent_today(restaurant_id, now)
    async with database.for_restaurant(restaurant_id) as session:
        waiting = await session.scalar(
            select(func.count()).where(
                Feedback.restaurant_id == restaurant_id,
                Feedback.status == "queued",
                Feedback.error_code == DAILY_LIMIT,
            )
        )
    return AiToday(limit_reached=spent >= budget.rupees_per_day, waiting=waiting or 0)


async def ai_cost(
    database: Database, budget: DailyBudget, restaurant_id: UUID, now: datetime | None = None
) -> AiCost:
    now = now or datetime.now(UTC)
    zone = ZoneInfo((await get_settings_of(database, restaurant_id)).timezone)
    today = now.astimezone(zone).date()
    first_day = today.replace(day=1)
    spent_today = await budget.spent_today(restaurant_id, now)
    async with database.for_restaurant(restaurant_id) as session:
        cost = func.sum(AiUsage.cost_inr)
        rows = await session.execute(
            select(
                AiUsage.step,
                func.count().label("calls"),
                func.count().filter(~AiUsage.ok).label("failed"),
                cost.label("rupees"),
            )
            .where(
                AiUsage.restaurant_id == restaurant_id,
                AiUsage.created_at >= start_of(first_day, zone),
            )
            .group_by(AiUsage.step)
            .order_by(cost.desc(), AiUsage.step)
        )
        steps = rows.all()
        feedbacks = await session.scalar(
            select(func.count()).where(
                Feedback.restaurant_id == restaurant_id,
                Feedback.created_at >= start_of(first_day, zone),
            )
        )
    return AiCost(
        rupees_today=in_rupees(spent_today),
        rupees_per_day=in_rupees(budget.rupees_per_day),
        from_day=first_day,
        to_day=today,
        rupees=in_rupees(sum((row.rupees for row in steps), Decimal(0))),
        feedbacks=feedbacks or 0,
        steps=[
            StepCost(
                step=row.step, calls=row.calls, failed=row.failed, rupees=in_rupees(row.rupees)
            )
            for row in steps
        ],
    )


def in_rupees(amount: Decimal) -> float:
    return float(round(amount, 2))
