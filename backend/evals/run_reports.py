"""Measures how good the texts of the weekly report are. It calls the real LLM.

uv run python -m evals.run_reports            each made-up week once
uv run python -m evals.run_reports --runs 3   the texts change, so this is a better measure

Code can check the numbers and some forbidden words. Whether a text reads well, only you can say.
So it prints all of them.
"""

import argparse
import asyncio
import re
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import BaseModel

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.tracing import create_tracer
from app.modules.analytics.schemas import Counts
from app.modules.reports.facts import Week
from app.modules.reports.schemas import ExampleInReport, TopicWithExamples, WeeklyWords
from app.modules.reports.writer import ReportWriter
from app.modules.usage.meter import UsageList, UsageMeter
from app.providers.llm import create_llm
from evals.run_extraction import Pace

WEEKS_FILE = Path(__file__).parent / "golden" / "weeks_v1.jsonl"
# Never in any report: a cause, advice, an amount that nobody counted, or words that are wrong
# when the owner opens an old report.
NEVER = [
    r"\bdue to\b",
    r"caused by",
    r"\bshould\b",
    r"recommend",
    r"most (customers|people|of them)",
    r"last week",
]


class MadeUpWeek(BaseModel):
    """Counts are [feedbacks, with a complaint, with praise]."""

    id: str
    now: tuple[int, int, int]
    before: tuple[int, int, int]
    complaints: list[tuple[str, int, int, list[str]]]  # name, now, before, what customers said
    praise: list[tuple[str, int, int, list[str]]]
    must_not_say: list[str]

    def to_week(self) -> Week:
        return Week(
            counts(self.now),
            counts(self.before),
            [topic(*one) for one in self.complaints],
            [topic(*one) for one in self.praise],
        )


def counts(numbers: tuple[int, int, int]) -> Counts:
    feedbacks, with_complaint, with_praise = numbers
    return Counts(
        from_day=date(2026, 12, 21),
        to_day=date(2026, 12, 27),
        feedbacks=feedbacks,
        with_complaint=with_complaint,
        with_praise=with_praise,
    )


def topic(name: str, now: int, before: int, said: list[str]) -> TopicWithExamples:
    when: dict[str, Any] = {"created_at": datetime.now(UTC), "evidence": ""}
    examples = [ExampleInReport(feedback_id=uuid4(), observation=text, **when) for text in said]
    return TopicWithExamples(name=name, now=now, before=before, examples=examples)


@dataclass(frozen=True)
class Result:
    week: MadeUpWeek
    words: WeeklyWords | None
    tries: int
    rupees: float

    @property
    def text(self) -> str:
        if self.words is None:
            return ""
        return "\n".join([self.words.overall, *self.words.complaints, *self.words.praise])

    @property
    def forbidden(self) -> list[str]:
        patterns = NEVER + self.week.must_not_say
        return [pattern for pattern in patterns if re.search(pattern, self.text, re.IGNORECASE)]


async def run(writer: ReportWriter, weeks: list[MadeUpWeek], pace: Pace) -> list[Result]:
    async def write(week: MadeUpWeek) -> Result:
        await pace.wait_for_turn()
        usage = UsageList()
        words = await writer.write(week.to_week(), UsageMeter(usage))
        return Result(week, words, len(usage.calls), float(usage.total_rupees()))

    return await asyncio.gather(*(write(week) for week in weeks))


def print_results(results: list[Result]) -> None:
    for result in sorted(results, key=lambda one: one.week.id):
        print(f"\n--- {result.week.id} ({result.tries} tries)")
        print(result.text or "NO TEXT: the numbers were wrong every time")
        if result.forbidden:
            print(f"FORBIDDEN: {', '.join(result.forbidden)}")

    def count(name: str, number: int) -> None:
        print(f"{name:<34}{number} of {len(results)}")

    print()
    count("right at the first try", sum(r.tries == 1 and r.words is not None for r in results))
    count("a text at the end", sum(r.words is not None for r in results))
    count("said something forbidden", sum(bool(r.forbidden) for r in results))
    print(f"{'rupees per report':<34}{sum(r.rupees for r in results) / len(results):.3f}")


def main() -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Try the weekly report on made-up weeks.")
    parser.add_argument("--prompt", default=settings.report_prompt)
    parser.add_argument("--runs", type=int, default=1)
    args = parser.parse_args()

    lines = WEEKS_FILE.read_text(encoding="utf-8").splitlines()
    weeks = [MadeUpWeek.model_validate_json(line) for line in lines] * args.runs
    llm = create_llm(settings, create_tracer(settings))
    print(f"{len(weeks)} weeks, prompt {args.prompt}, model {llm.model}", flush=True)
    try:
        pace = Pace(settings.llm_calls_per_minute)
        results = asyncio.run(run(ReportWriter(llm, args.prompt), weeks, pace))
    except AppError as error:
        print(f"stopped: {error.code}", file=sys.stderr)
        return 1
    print_results(results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
