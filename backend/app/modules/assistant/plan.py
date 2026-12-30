"""A question becomes a form. The AI fills it, and our code decides what happens with it.

The form has no restaurant and no SQL. So even a tricked AI can only choose between things that
the owner may see anyway.
"""

from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from app.core.text import SafeText, has_only_latin_letters
from app.modules.extraction.schemas import Category, Sentiment
from app.modules.feedback.points import PointFilter
from app.providers.interfaces import LlmAnswer

Route = Literal["numbers", "reasons", "both", "not_about_feedback"]
Period = Literal[
    "today",
    "yesterday",
    "this_week",
    "last_week",
    "this_month",
    "last_month",
    "last_7_days",
    "last_30_days",
    "all_time",
    "exact_days",
]
Show = Literal["count", "top_topics", "by_category", "by_day"]


class QueryPlan(BaseModel):
    # The question in English, so that it can be understood alone. "Why?" becomes "Why do
    # customers complain about the coffee?". The second AI step sees only this one.
    full_question: SafeText = Field(max_length=300)
    route: Route
    # What the question is about, in clear English. Empty when it is about everything.
    search_text: SafeText = Field(max_length=200)
    sentiment: Sentiment | None
    categories: list[Category] = Field(max_length=11)
    topics: list[SafeText] = Field(max_length=30)
    period: Period
    from_day: date | None  # only for "exact_days"
    to_day: date | None
    show: Show

    @property
    def points_to_count(self) -> PointFilter:
        return PointFilter(self.sentiment, tuple(self.categories), tuple(self.topics))

    @property
    def points_to_search(self) -> PointFilter:
        """Without topics and areas, because the search finds those by their meaning. "The tea was
        late" is about waiting, whatever its topic is."""
        return PointFilter(self.sentiment, () if self.search_text else tuple(self.categories))

    @property
    def needs_numbers(self) -> bool:
        return self.route in ("numbers", "both") and self.can_count

    @property
    def needs_search(self) -> bool:
        return self.route in ("reasons", "both") or not self.can_count

    @property
    def can_count(self) -> bool:
        """ "How many talked about parking?", but no topic fits. Without this check, we would count
        all customers and call them parking."""
        return not self.search_text or bool(self.topics or self.categories)


def find_plan_problems(
    answer: LlmAnswer[QueryPlan], known_topics: list[str], today: date
) -> list[str]:
    plan = answer.value
    if plan is None:
        return [answer.problem or "The answer was empty."]
    if plan.route == "not_about_feedback":
        return []

    problems = [
        f'"{topic}" is not in <topics>. Copy a topic exactly, or leave it out.'
        for topic in plan.topics
        if topic not in known_topics
    ]
    if not has_only_latin_letters(plan.full_question + plan.search_text):
        problems.append("Write full_question and search_text in English.")
    if not plan.full_question.strip():
        problems.append("full_question is empty.")
    if plan.period == "exact_days":
        if plan.from_day is None or plan.to_day is None:
            problems.append("exact_days needs from_day and to_day.")
        elif plan.from_day > plan.to_day:
            problems.append("from_day is after to_day.")
        elif plan.from_day > today:
            problems.append(f"from_day is in the future. Today is {today}.")
    return problems


def days_of(plan: QueryPlan, today: date) -> tuple[date | None, date]:
    """The first and the last day, both included. None = since the beginning."""
    monday = today - timedelta(days=today.weekday())
    first_of_month = today.replace(day=1)
    match plan.period:
        case "today":
            return today, today
        case "yesterday":
            yesterday = today - timedelta(days=1)
            return yesterday, yesterday
        case "this_week":
            return monday, today
        case "last_week":
            return monday - timedelta(days=7), monday - timedelta(days=1)
        case "this_month":
            return first_of_month, today
        case "last_month":
            last_day = first_of_month - timedelta(days=1)
            return last_day.replace(day=1), last_day
        case "last_7_days":
            return today - timedelta(days=6), today
        case "last_30_days":
            return today - timedelta(days=29), today
        case "exact_days":
            assert plan.from_day and plan.to_day  # noqa: S101 (find_plan_problems has checked it)
            return plan.from_day, min(plan.to_day, today)
        case "all_time":
            return None, today
