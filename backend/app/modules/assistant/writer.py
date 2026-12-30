"""Second AI step: put what customers said into a few sentences, each with its sources."""

from pathlib import Path

from pydantic import BaseModel, Field

from app.core.numbers import numbers_in
from app.core.text import SafeText, has_only_latin_letters, one_line, tagged, with_problems
from app.core.tracing import trace_labels
from app.modules.assistant.schemas import Source
from app.modules.usage.meter import UsageMeter
from app.providers.interfaces import LlmAnswer, StructuredLlm

PROMPTS_DIR = Path(__file__).parent / "prompts"


class SourcedPoint(BaseModel):
    text: SafeText = Field(min_length=1, max_length=300)
    sources: list[int] = Field(min_length=1, max_length=8)  # a point without a source is refused


class WrittenAnswer(BaseModel):
    answers_question: bool
    points: list[SourcedPoint] = Field(max_length=5)


class AnswerWriter:
    def __init__(self, llm: StructuredLlm, prompt_version: str) -> None:
        self._llm = llm
        self._prompt_version = prompt_version
        self._rules = (PROMPTS_DIR / f"{prompt_version}.md").read_text(encoding="utf-8")

    async def ask_once(self, message: str, usage: UsageMeter) -> LlmAnswer[WrittenAnswer]:
        async with usage.measure(
            "assistant_answer", self._llm.provider, self._llm.model, self._prompt_version
        ) as call:
            with trace_labels(self._prompt_version):
                answer = await self._llm.ask(self._rules, message, WrittenAnswer)
            call.input_tokens = answer.input_tokens
            call.output_tokens = answer.output_tokens
        return answer


def build_message(question: str, sources: list[Source], problems: list[str]) -> str:
    notes = [
        f"{source.number}. {source.feedback_at:%-d %B}, {source.sentiment},"
        f" {one_line(source.aspect)}: {one_line(source.observation)}"
        for source in sources
    ]
    message = "\n".join([tagged("question", [one_line(question)]), tagged("feedback", notes)])
    return with_problems(message, problems)


def find_answer_problems(answer: LlmAnswer[WrittenAnswer], sources: list[Source]) -> list[str]:
    """Is every source real, and is every number from the sources of its own sentence?"""
    written = answer.value
    if written is None:
        return [answer.problem or "The answer was empty."]
    if not written.answers_question:
        return []
    if not written.points:
        return ["answers_question is true, but there are no points."]

    by_number = {source.number: source for source in sources}
    problems = []
    for place, point in enumerate(written.points, start=1):
        invented = [number for number in point.sources if number not in by_number]
        if invented:
            problems.append(f"Point {place}: there is no note {invented[0]} in <feedback>.")
            continue
        said = " ".join(
            f"{by_number[number].aspect} {by_number[number].observation}"
            for number in point.sources
        )
        problems += [
            f'Point {place}: the number "{number}" is not in its notes. Never count customers.'
            for number in sorted(numbers_in(point.text) - numbers_in(said))
        ]
        if not has_only_latin_letters(point.text):
            problems.append(f"Point {place}: write it in English.")
    return problems
