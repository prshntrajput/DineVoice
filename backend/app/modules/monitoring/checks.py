"""Looks at all restaurants together and says what is wrong. It never reads customers' words.

The database user of the sweeper is used here. Postgres shows it only times, states and costs.
"""

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncConnection

from app.modules.feedback.models import Feedback
from app.modules.restaurants.models import Restaurant
from app.modules.usage.models import AiUsage

HOUR = timedelta(hours=1)
DAY = timedelta(days=1)

LONGEST_WAIT = timedelta(minutes=10)
SLOWEST_SECONDS = 60
MAX_SHARE_FAILED = 0.05
MAX_SHARE_FOR_REVIEW = 0.15
MAX_SHARE_OF_BUDGET = Decimal("0.8")
AI_LOOK_BACK = timedelta(minutes=10)
MAX_SHARE_OF_FAILED_CALLS = 0.5

# One bad recording on a quiet morning is 100%, and no reason to wake somebody up.
ENOUGH_FAILED = 3
ENOUGH_FOR_REVIEW = 5
ENOUGH_FINISHED = 5
ENOUGH_CALLS = 5

# Trying again does not help here. Somebody has to log in at Sarvam or Google.
NEEDS_A_PERSON = {
    "stt_auth": "Sarvam refuses our key. Make a new one and put it into SARVAM_API_KEY.",
    "stt_no_credits": "The credits at Sarvam are used up. Buy new ones.",
    "llm_auth": "The LLM refuses our key. Make a new one and put it into GEMINI_API_KEY.",
}


@dataclass(frozen=True)
class Problem:
    name: str  # stays the same as long as it is the same problem
    text: str


async def look_at_feedback(connection: AsyncConnection) -> list[Problem]:
    now = func.now()
    waits_too_long = and_(Feedback.status == "queued", Feedback.ready_at < now - LONGEST_WAIT)
    in_last_hour = Feedback.finished_at > now - HOUR
    was_read = Feedback.status.in_(["done", "needs_review"])
    seconds = func.extract("epoch", Feedback.finished_at - Feedback.ready_at)
    row = (
        await connection.execute(
            select(
                func.count().filter(waits_too_long).label("waiting"),
                func.extract(
                    "epoch", now - func.min(Feedback.ready_at).filter(waits_too_long)
                ).label("longest_wait"),
                func.count().filter(in_last_hour).label("finished"),
                func.count().filter(in_last_hour, Feedback.status == "failed").label("failed"),
                func.count().filter(in_last_hour, was_read).label("read"),
                func.percentile_cont(0.95)
                .within_group(seconds)
                .filter(in_last_hour, was_read)
                .label("slow_seconds"),
                func.count().filter(Feedback.finished_at.is_not(None)).label("finished_in_a_day"),
                func.count().filter(Feedback.status == "needs_review").label("for_review"),
            ).where(or_(Feedback.finished_at > now - DAY, Feedback.status == "queued"))
        )
    ).one()

    problems = []
    if row.waiting:
        problems.append(
            Problem(
                "queue_too_long",
                f"{row.waiting} recordings wait too long, the first one for"
                f" {row.longest_wait // 60} minutes. Is the worker running?",
            )
        )
    if row.failed >= ENOUGH_FAILED and row.failed > MAX_SHARE_FAILED * row.finished:
        problems.append(
            Problem(
                "many_failed",
                f"{row.failed} of {row.finished} recordings failed in the last hour.",
            )
        )
    if row.for_review >= ENOUGH_FOR_REVIEW and (
        row.for_review > MAX_SHARE_FOR_REVIEW * row.finished_in_a_day
    ):
        problems.append(
            Problem(
                "many_need_review",
                f"The AI gave up on {row.for_review} of {row.finished_in_a_day} recordings in the"
                " last 24 hours. Did a prompt or a model change?",
            )
        )
    if row.read >= ENOUGH_FINISHED and row.slow_seconds > SLOWEST_SECONDS:
        problems.append(
            Problem(
                "slow",
                f"Reading a recording takes up to {round(row.slow_seconds)} seconds"
                " (95 of 100 are faster).",
            )
        )
    return problems


async def look_at_refusals(connection: AsyncConnection) -> list[Problem]:
    still_counts = or_(Feedback.status == "queued", Feedback.finished_at > func.now() - HOUR)
    codes = await connection.scalars(
        select(Feedback.error_code)
        .where(Feedback.error_code.in_(NEEDS_A_PERSON), still_counts)
        .distinct()
    )
    return [Problem(code, NEEDS_A_PERSON[code]) for code in sorted(filter(None, codes))]


async def look_at_ai_calls(connection: AsyncConnection) -> list[Problem]:
    """This one comes long before the first feedback fails, because those try again for hours."""
    failed = func.count().filter(~AiUsage.ok)
    rows = await connection.execute(
        select(AiUsage.provider, func.count().label("calls"), failed.label("failed"))
        .where(AiUsage.created_at > func.now() - AI_LOOK_BACK)
        .group_by(AiUsage.provider)
        .having(func.count() >= ENOUGH_CALLS)
        .order_by(AiUsage.provider)
    )
    return [
        Problem(
            f"ai_down:{row.provider}",
            f"{row.failed} of the last {row.calls} calls to {row.provider} failed."
            " New recordings are safe and are tried again by themselves.",
        )
        for row in rows
        if row.failed > MAX_SHARE_OF_FAILED_CALLS * row.calls
    ]


async def look_at_costs(connection: AsyncConnection, rupees_per_day: Decimal) -> list[Problem]:
    midnight = func.date_trunc("day", func.now(), Restaurant.timezone)
    spent = func.sum(AiUsage.cost_inr)
    rows = await connection.execute(
        select(AiUsage.restaurant_id, spent.label("rupees"))
        .join(Restaurant, Restaurant.id == AiUsage.restaurant_id)
        .where(AiUsage.created_at >= midnight)
        .group_by(AiUsage.restaurant_id)
        .having(spent > MAX_SHARE_OF_BUDGET * rupees_per_day)
        .order_by(AiUsage.restaurant_id)
    )
    return [
        Problem(
            f"cost:{row.restaurant_id}",
            f"Restaurant {row.restaurant_id} has used {round(row.rupees)} of"
            f" {round(rupees_per_day)} rupees today.",
        )
        for row in rows
    ]
