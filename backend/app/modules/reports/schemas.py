"""The parts of a weekly report: what SQL counted, what the AI wrote, and what the page shows."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.core.text import SafeText
from app.modules.analytics.schemas import Counts, Topic
from app.modules.reports.models import WordsStatus

TOP_TOPICS = 3


class TopicFacts(Topic):
    """Saved with the newest examples. Only their IDs, not what the customers said."""

    feedback_ids: list[UUID]


class Facts(BaseModel):
    now: Counts
    before: Counts
    not_read: int
    complaints: list[TopicFacts]
    praise: list[TopicFacts]


class WeeklyWords(BaseModel):
    """The fixed shape of the AI's answer. One sentence belongs to exactly one topic."""

    overall: SafeText = Field(min_length=1, max_length=500)
    complaints: list[SafeText] = Field(max_length=TOP_TOPICS)
    praise: list[SafeText] = Field(max_length=TOP_TOPICS)


class ExampleInReport(BaseModel):
    feedback_id: UUID
    created_at: datetime
    observation: str
    evidence: str


class TopicWithExamples(Topic):
    examples: list[ExampleInReport]


class TopicInReport(TopicWithExamples):
    sentence: str | None  # from the AI


class ReportInList(BaseModel):
    id: UUID
    from_day: date
    to_day: date
    feedbacks: int
    with_complaint: int


class WeeklyReport(BaseModel):
    id: UUID
    created_at: datetime
    now: Counts
    before: Counts
    not_read: int
    words_status: WordsStatus
    overall: str | None  # from the AI
    complaints: list[TopicInReport]
    praise: list[TopicInReport]
