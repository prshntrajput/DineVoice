from datetime import date
from typing import TypedDict
from uuid import UUID
from zoneinfo import ZoneInfo

from app.modules.assistant.plan import QueryPlan
from app.modules.assistant.planner import EarlierQuestion
from app.modules.assistant.schemas import AnswerPoint, Numbers, Outcome, Source
from app.modules.assistant.writer import WrittenAnswer
from app.providers.interfaces import LlmAnswer


class AssistantState(TypedDict, total=False):
    """What the steps know about one question. "total=False" means a key can be missing."""

    # From the login and from our own tables. The AI can't change them.
    restaurant_id: UUID
    zone: ZoneInfo
    today: date
    question: str
    earlier: list[EarlierQuestion]
    topics: list[str]

    plan_answer: LlmAnswer[QueryPlan]
    plan: QueryPlan
    from_day: date | None
    to_day: date
    numbers: Numbers
    sources: list[Source]
    text_answer: LlmAnswer[WrittenAnswer]
    points: list[AnswerPoint]

    problems: list[str]
    tries: int  # of the AI step that runs now
    outcome: Outcome
