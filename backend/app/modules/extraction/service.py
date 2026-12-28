"""Text goes in, checked observations come out."""

import unicodedata
from dataclasses import dataclass
from pathlib import Path

from app.core.tracing import trace_labels
from app.modules.extraction.evidence import missing_evidence
from app.modules.extraction.schemas import FeedbackAnalysis
from app.modules.usage.meter import UsageMeter
from app.providers.interfaces import LlmAnswer, StructuredLlm

PROMPTS_DIR = Path(__file__).parent / "prompts"
MAX_TRIES = 3


@dataclass(frozen=True)
class ExtractionResult:
    analysis: FeedbackAnalysis | None  # None = the AI failed every time, a person must look
    problems: list[str]
    tries: int
    input_tokens: int
    output_tokens: int


class ExtractionService:
    def __init__(self, llm: StructuredLlm, prompt_version: str, usage: UsageMeter) -> None:
        self._llm = llm
        self._usage = usage
        self._prompt_version = prompt_version
        self._rules = (PROMPTS_DIR / f"{prompt_version}.md").read_text(encoding="utf-8")

    async def extract(self, transcript: str) -> ExtractionResult:
        """Ask the LLM, check the answer, and ask again with the exact problem if it is wrong.

        For the evals and the command line. The worker does the same steps in its graph.
        """
        problems: list[str] = []
        input_tokens = 0
        output_tokens = 0

        for tries in range(1, MAX_TRIES + 1):
            answer = await self.ask_once(transcript, problems)
            input_tokens += answer.input_tokens
            output_tokens += answer.output_tokens

            problems = find_problems(answer, transcript)
            if not problems:
                return ExtractionResult(answer.value, [], tries, input_tokens, output_tokens)

        return ExtractionResult(None, problems, MAX_TRIES, input_tokens, output_tokens)

    async def ask_once(self, transcript: str, problems: list[str]) -> LlmAnswer[FeedbackAnalysis]:
        """One question to the LLM. `problems` says what was wrong with its last answer."""
        message = build_message(transcript, problems)
        async with self._usage.measure(
            "extraction", self._llm.provider, self._llm.model, self._prompt_version
        ) as call:
            with trace_labels(self._prompt_version):
                answer = await self._llm.ask(self._rules, message, FeedbackAnalysis)
            call.input_tokens = answer.input_tokens
            call.output_tokens = answer.output_tokens
        return answer


def find_problems(answer: LlmAnswer[FeedbackAnalysis], transcript: str) -> list[str]:
    if answer.value is None:
        return [answer.problem or "The answer was empty."]

    invented = [
        f'This evidence is not in the transcript: "{quote}". Copy the exact words.'
        for quote in missing_evidence(answer.value, transcript)
    ]
    # If one answer says "milk" and the next one "दूध", the dashboard counts two different things.
    not_english = [
        f'This {field} is not in English letters: "{text}". Write it in English.'
        for point in answer.value.observations
        for field, text in (("aspect", point.aspect), ("observation", point.observation))
        if not has_only_latin_letters(text)
    ]
    return invented + not_english


def has_only_latin_letters(text: str) -> bool:
    """English and names like "crème brûlée" are fine. Hindi letters are not."""
    return all(unicodedata.name(char, "").startswith("LATIN") for char in text if char.isalpha())


def build_message(transcript: str, problems: list[str]) -> str:
    message = f"<transcript>{without_tags(transcript)}</transcript>"
    if problems:
        lines = "\n".join(f"- {without_tags(problem)}" for problem in problems)
        message += (
            "\n\nYour last answer for this transcript had these problems. "
            f"Answer again and fix them.\n<problems>\n{lines}\n</problems>"
        )
    return message


def without_tags(text: str) -> str:
    """Nobody can close our <transcript> tag early and write text outside of it."""
    return text.replace("<", " ").replace(">", " ")
