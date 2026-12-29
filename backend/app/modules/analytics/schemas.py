"""The numbers on the owner's home page. All of them are counted by Postgres, never by the AI."""

from datetime import date

from pydantic import BaseModel, Field

from app.modules.extraction.schemas import Category


class Counts(BaseModel):
    """Each number counts feedbacks. Someone who complains about two things is one customer."""

    from_day: date
    to_day: date
    feedbacks: int
    with_complaint: int
    with_praise: int


class Topic(BaseModel):
    """How many customers said it, for example 3 about cold coffee."""

    name: str
    now: int
    before: int


class Summary(BaseModel):
    now: Counts
    # The same number of days, right before. So "more complaints" has something to compare with.
    before: Counts
    # Still waiting, or nobody could read them. They are not in the numbers above.
    not_read: int
    complaints: list[Topic]
    praise: list[Topic]


class TrendFilter(BaseModel):
    days: int = Field(default=30, ge=1, le=90)
    category: Category | None = None


class TrendDay(BaseModel):
    day: date
    feedbacks: int
    with_complaint: int


class Trend(BaseModel):
    days: list[TrendDay]
