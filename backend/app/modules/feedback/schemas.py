"""What comes into the feedback API and what goes out."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.text import SafeText
from app.modules.extraction.schemas import Category, Sentiment
from app.modules.feedback.models import Source, Status


class UploadFields(BaseModel):
    """The form fields next to the audio."""

    # The tablet makes one ID for each recording and sends the same one when it tries again.
    client_submission_id: UUID
    # Which privacy notice the customer agreed to.
    consent_version: str = Field(pattern=r"^v\d{1,3}$")


ReviewStatus = Literal["queued", "done"]


class ReviewAnswer(BaseModel):
    feedback_id: UUID
    status: ReviewStatus


class UploadAnswer(BaseModel):
    feedback_id: UUID
    status: Literal["queued"] = "queued"


class FeedbackFilter(BaseModel):
    """What the owner chose above the list. Both days are included."""

    model_config = ConfigDict(extra="forbid")

    status: Status | None = None
    # One or more, like ?category=service&category=price. The point needs only one of them.
    category: list[Category] = Field(default=[], max_length=11)
    sentiment: Sentiment | None = None
    # Exact topics, like "coffee". The dashboard uses them to show who is behind a number.
    aspect: list[Annotated[SafeText, Field(max_length=60)]] = Field(default=[], max_length=30)
    from_day: date | None = None
    # Python can't count further than the year 9999.
    to_day: date | None = Field(default=None, lt=date(9999, 1, 1))
    cursor: str | None = Field(default=None, max_length=200)


class PointInList(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    category: Category
    aspect: str
    sentiment: Sentiment


class FeedbackInList(BaseModel):
    id: UUID
    created_at: datetime
    status: Status
    tablet: str
    summary: str | None
    points: list[PointInList]


class FeedbackPage(BaseModel):
    items: list[FeedbackInList]
    # Send it back to get the next page. None means that this was the last one.
    next_cursor: str | None


class PointInDetail(BaseModel):
    id: UUID
    category: Category
    aspect: str
    sentiment: Sentiment
    observation: str
    evidence: str
    source: Source
    # Start and end of the quote in the transcript, counted in characters (not in bytes).
    place: tuple[int, int] | None


class FeedbackDetail(BaseModel):
    id: UUID
    created_at: datetime
    status: Status
    tablet: str
    summary: str | None
    audio_seconds: float | None
    has_audio: bool
    transcript: str
    points: list[PointInDetail]


class AudioLink(BaseModel):
    url: str
