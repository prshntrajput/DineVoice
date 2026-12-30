from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assistant.models import AssistantLog
from app.modules.assistant.plan import QueryPlan
from app.modules.assistant.planner import EarlierQuestion
from app.modules.assistant.schemas import Outcome

REMEMBERED_QUESTIONS = 3
REMEMBERED_FOR = timedelta(hours=12)


async def last_questions(
    session: AsyncSession, restaurant_id: UUID, user_id: UUID, conversation_id: UUID
) -> list[EarlierQuestion]:
    """The oldest one first. Only those of this user, even if somebody guesses the ID."""
    rows = await session.execute(
        select(AssistantLog.question, AssistantLog.plan)
        .where(
            AssistantLog.restaurant_id == restaurant_id,
            AssistantLog.user_id == user_id,
            AssistantLog.conversation_id == conversation_id,
            AssistantLog.created_at > func.now() - REMEMBERED_FOR,
            AssistantLog.plan.is_not(None),
            AssistantLog.outcome != "not_about_feedback",
        )
        .order_by(AssistantLog.created_at.desc())
        .limit(REMEMBERED_QUESTIONS)
    )
    newest_first = [
        EarlierQuestion(question, QueryPlan.model_validate(plan)) for question, plan in rows
    ]
    return newest_first[::-1]


async def save_log(
    session: AsyncSession,
    *,
    restaurant_id: UUID,
    user_id: UUID,
    conversation_id: UUID,
    question: str,
    plan: QueryPlan | None,
    outcome: Outcome,
    feedback_ids: list[UUID],
    asked_at: datetime,
) -> None:
    await session.execute(
        insert(AssistantLog)
        .values(
            restaurant_id=restaurant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            question=question,
            plan=plan.model_dump(mode="json") if plan else None,
            outcome=outcome,
            feedback_ids=feedback_ids,
            created_at=asked_at,
        )
        .inline()
    )
