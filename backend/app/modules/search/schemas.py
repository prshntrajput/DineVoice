from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.extraction.schemas import Category, Sentiment
from app.modules.feedback.points import PointFilter


class SearchFilter(BaseModel):
    """Days are counted in the restaurant's timezone, and both ends are included."""

    from_day: date | None = None
    to_day: date | None = None
    points: PointFilter = PointFilter()


class FoundPoint(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    feedback_id: UUID
    feedback_at: datetime
    category: Category
    aspect: str
    sentiment: Sentiment
    observation: str
    evidence: str
