"""The box of data that goes through the graph. Each step reads it and adds its part."""

from typing import TypedDict

from app.modules.extraction.schemas import FeedbackAnalysis
from app.modules.pipeline.claims import Claim
from app.providers.interfaces import LlmAnswer


class PipelineState(TypedDict, total=False):
    """total=False: a key can be missing, because the step that fills it did not run yet."""

    job: Claim
    transcript: str | None
    has_observations: bool
    answer: LlmAnswer[FeedbackAnalysis]
    # What was wrong with the last answer. Empty = the answer is good.
    problems: list[str]
    tries: int
    # All LLM calls for this feedback, also those of earlier attempts. Each one costs money.
    llm_calls: int
    # How it ended: "done" or "needs_review".
    outcome: str
