"""Facts go in, a checked text comes out. The AI only finds the words."""

from pathlib import Path

from app.core.text import without_tags
from app.core.tracing import trace_labels
from app.modules.analytics.schemas import Counts
from app.modules.reports.check import find_problems
from app.modules.reports.facts import Week
from app.modules.reports.schemas import TopicWithExamples, WeeklyWords
from app.modules.usage.meter import UsageMeter
from app.providers.interfaces import LlmAnswer, StructuredLlm

PROMPTS_DIR = Path(__file__).parent / "prompts"
MAX_TRIES = 3
# With fewer people, one of them changes everything. Then there is no text and no comparison.
MIN_FEEDBACKS = 5
# A smaller difference can be chance: 0.1 is 10 of 100 customers.
REAL_CHANGE = 0.1


class ReportWriter:
    def __init__(self, llm: StructuredLlm, prompt_version: str) -> None:
        self._llm = llm
        self.model = llm.model
        self.prompt_version = prompt_version
        self._rules = (PROMPTS_DIR / f"{prompt_version}.md").read_text(encoding="utf-8")

    async def write(self, week: Week, usage: UsageMeter) -> WeeklyWords | None:
        """None = the text was wrong 3 times. Then the owner gets only the numbers."""
        problems: list[str] = []
        for _ in range(MAX_TRIES):
            answer = await self._ask(build_message(week, problems), usage)
            problems = find_problems(answer, week)
            if not problems:
                return answer.value
        return None

    async def _ask(self, message: str, usage: UsageMeter) -> LlmAnswer[WeeklyWords]:
        async with usage.measure(
            "weekly_report", self._llm.provider, self.model, self.prompt_version
        ) as call:
            with trace_labels(self.prompt_version):
                answer = await self._llm.ask(self._rules, message, WeeklyWords)
            call.input_tokens = answer.input_tokens
            call.output_tokens = answer.output_tokens
        return answer


def build_message(week: Week, problems: list[str]) -> str:
    now, before = week.now, week.before
    can_compare = before.feedbacks >= MIN_FEEDBACKS
    lines = [
        f"{now.feedbacks} customers gave feedback.",
        f"{now.with_complaint} of them had a complaint.",
        f"{now.with_praise} of them said something good.",
    ]
    if can_compare:
        lines += [
            f"The week before: {before.feedbacks} customers, {before.with_complaint} with a"
            f" complaint, {before.with_praise} said something good.",
            f"Complaints: {compare(now, before, now.with_complaint, before.with_complaint)}.",
            f"Praise: {compare(now, before, now.with_praise, before.with_praise)}.",
        ]
    else:
        lines.append("There is nothing to compare with, so write nothing about the week before.")

    message = "\n".join(
        [
            tagged("week", lines),
            tagged("complaints", describe(week.complaints)),
            tagged("praise", describe(week.praise)),
        ]
    )
    if problems:
        message += (
            "\n\nYour last answer for this week had these problems. Answer again and fix them.\n"
            + tagged("problems", [f"- {one_line(problem)}" for problem in problems])
        )
    return message


def compare(now: Counts, before: Counts, part_now: int, part_before: int) -> str:
    """Shares, not counts: 20 complaints from 200 customers are better than 10 from 20."""
    change = part_now / now.feedbacks - part_before / before.feedbacks
    if abs(change) < REAL_CHANGE:
        return "about the same share of customers as the week before"
    return f"a {'bigger' if change > 0 else 'smaller'} share of customers than the week before"


def describe(topics: list[TopicWithExamples]) -> list[str]:
    lines = []
    for number, topic in enumerate(topics, start=1):
        lines.append(f"Topic {number}: {one_line(topic.name)} ({topic.now} customers)")
        lines += [f"- {one_line(example.observation)}" for example in topic.examples]
    return lines or ["No topics."]


def tagged(name: str, lines: list[str]) -> str:
    return "\n".join([f"<{name}>", *lines, f"</{name}>"])


def one_line(text: str) -> str:
    """What came from a customer can't look like a new topic, or close our tags."""
    return " ".join(without_tags(text).split())
