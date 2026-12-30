"""First AI step: understand the question."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from app.core.text import one_line, tagged, with_problems
from app.core.tracing import trace_labels
from app.modules.assistant.plan import QueryPlan
from app.modules.usage.meter import UsageMeter
from app.providers.interfaces import LlmAnswer, StructuredLlm

PROMPTS_DIR = Path(__file__).parent / "prompts"


@dataclass(frozen=True)
class EarlierQuestion:
    question: str
    plan: QueryPlan


class Planner:
    def __init__(self, llm: StructuredLlm, prompt_version: str) -> None:
        self._llm = llm
        self._prompt_version = prompt_version
        self._rules = (PROMPTS_DIR / f"{prompt_version}.md").read_text(encoding="utf-8")

    async def ask_once(self, message: str, usage: UsageMeter) -> LlmAnswer[QueryPlan]:
        async with usage.measure(
            "assistant_plan", self._llm.provider, self._llm.model, self._prompt_version
        ) as call:
            with trace_labels(self._prompt_version):
                answer = await self._llm.ask(self._rules, message, QueryPlan)
            call.input_tokens = answer.input_tokens
            call.output_tokens = answer.output_tokens
        return answer


def build_message(
    question: str,
    topics: list[str],
    earlier: list[EarlierQuestion],
    today: date,
    problems: list[str],
) -> str:
    parts = [
        tagged("today", [f"{today}, {today:%A}"]),
        tagged("topics", [one_line(topic) for topic in topics]),
    ]
    if earlier:
        lines = []
        for one in earlier:
            lines += [f"Question: {one_line(one.question)}", f"Form: {one.plan.model_dump_json()}"]
        parts.append(tagged("earlier", lines))
    parts.append(tagged("question", [one_line(question)]))
    return with_problems("\n".join(parts), problems)
