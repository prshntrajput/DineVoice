"""What comes into the assistant and what goes out."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from app.core.text import SafeText
from app.modules.analytics.schemas import Topic
from app.modules.assistant.plan import Show
from app.modules.extraction.schemas import Category, Sentiment


class Question(BaseModel):
    # The spaces go away first. So a question of only spaces is empty, and we refuse it.
    question: Annotated[
        SafeText,
        StringConstraints(strip_whitespace=True),
        Field(min_length=1, max_length=500),
    ]
    # The page makes one ID for each conversation. So "and last month?" knows what came before.
    conversation_id: UUID


class PartOfAll(BaseModel):
    """For example 7 of 52 customers."""

    from_day: date
    to_day: date
    matching: int
    feedbacks: int


class CategoryCount(BaseModel):
    name: Category
    now: int


class DayCount(BaseModel):
    day: date
    feedbacks: int
    matching: int


class Numbers(BaseModel):
    """Counted by Postgres. The AI never sees them, so it can't change them."""

    show: Show
    # What was counted. The owner can see here if we understood the question wrong.
    sentiment: Sentiment | None
    categories: list[Category]
    topics: list[str]
    now: PartOfAll
    # The same number of days, right before. None for "all time".
    before: PartOfAll | None
    not_read: int
    # Only the one that "show" asks for is filled.
    top_topics: list[Topic] = []
    by_category: list[CategoryCount] = []
    by_day: list[DayCount] = []


class Source(BaseModel):
    """What one customer said. The number is the one behind each point of the answer."""

    number: int
    feedback_id: UUID
    feedback_at: datetime
    sentiment: Sentiment
    aspect: str
    observation: str
    evidence: str


class AnswerPoint(BaseModel):
    text: str
    sources: list[int]


Outcome = Literal[
    "answered",
    "only_sources",  # the AI's text was wrong every time, so only what customers said is shown
    "no_feedback",  # nobody talked about this in these days
    "not_about_feedback",
    "not_understood",
]


class Answer(BaseModel):
    outcome: Outcome
    from_day: date | None = None
    to_day: date | None = None
    numbers: Numbers | None = None
    # True when the owner asked "how many", but we have no such topic to count.
    could_not_count: bool = False
    # True when the owner asked "why", but nobody said something that answers it.
    no_reasons: bool = False
    points: list[AnswerPoint] = []
    sources: list[Source] = []
