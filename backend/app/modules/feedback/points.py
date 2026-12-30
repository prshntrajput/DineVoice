"""Which points do you mean? The numbers, the list and the search all ask in the same way.

So "7 customers complained about coffee" and the list behind that number can never disagree.
"""

from dataclasses import dataclass

from sqlalchemy import ColumnElement, exists, true

from app.modules.extraction.schemas import Category, Sentiment
from app.modules.feedback.models import Feedback, ObservationRow


@dataclass(frozen=True)
class PointFilter:
    """An empty field means: all of them. Everything must be true for the same point, so "bad
    service" does not find a customer with good service and bad coffee."""

    sentiment: Sentiment | None = None
    categories: tuple[Category, ...] = ()
    topics: tuple[str, ...] = ()

    def conditions(self) -> list[ColumnElement[bool]]:
        fits: list[ColumnElement[bool]] = []
        if self.sentiment:
            fits.append(ObservationRow.sentiment == self.sentiment)
        if self.categories:
            fits.append(ObservationRow.category.in_(self.categories))
        if self.topics:
            fits.append(ObservationRow.aspect.in_(self.topics))
        return fits


def talks_about(wanted: PointFilter) -> ColumnElement[bool]:
    """True or false for each feedback. So a customer who says it three times counts once.

    Without any wish it is true for everybody, also for customers who said nothing useful."""
    if wanted == PointFilter():
        return true()
    return exists().where(ObservationRow.feedback_id == Feedback.id, *wanted.conditions())
