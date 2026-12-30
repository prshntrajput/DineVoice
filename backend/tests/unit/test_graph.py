"""The way through the graph, with fake steps. No database and no AI."""

import pytest

from app.modules.extraction.schemas import FeedbackAnalysis
from app.modules.pipeline.graph import MAX_STEPS, build_graph
from app.modules.pipeline.state import PipelineState
from app.providers.interfaces import LlmAnswer

pytestmark = pytest.mark.anyio

ANSWER = LlmAnswer(FeedbackAnalysis(summary="", observations=[]), None, 0, 0)


class FakeNodes:
    """Writes down each step. The answer is good on try number `good_on_try`."""

    def __init__(
        self,
        good_on_try: int,
        transcript: str | None = None,
        has_observations: bool = False,
        llm_calls: int = 0,
    ) -> None:
        self.steps: list[str] = []
        self.seen_problems: list[list[str]] = []
        self._good_on_try = good_on_try
        self._saved: PipelineState = {
            "transcript": transcript,
            "has_observations": has_observations,
            "llm_calls": llm_calls,
            "problems": [],
            "tries": 0,
        }

    async def load(self, state: PipelineState) -> PipelineState:
        self.steps.append("load")
        return self._saved

    async def transcribe(self, state: PipelineState) -> PipelineState:
        self.steps.append("transcribe")
        return {"transcript": "words"}

    async def extract(self, state: PipelineState) -> PipelineState:
        self.steps.append("extract")
        self.seen_problems.append(state["problems"])
        return {
            "answer": ANSWER,
            "tries": state["tries"] + 1,
            "llm_calls": state["llm_calls"] + 1,
        }

    async def validate(self, state: PipelineState) -> PipelineState:
        self.steps.append("validate")
        good = state["tries"] == self._good_on_try
        return {"problems": [] if good else [f"problem {state['tries']}"]}

    async def save(self, state: PipelineState) -> PipelineState:
        self.steps.append("save")
        return {"outcome": "done"}

    async def flag(self, state: PipelineState) -> PipelineState:
        self.steps.append("flag")
        return {"outcome": "needs_review"}

    async def close(self, state: PipelineState) -> PipelineState:
        self.steps.append("close")
        return {"outcome": "done"}

    async def embed(self, state: PipelineState) -> PipelineState:
        self.steps.append("embed")
        return {"outcome": state["outcome"]}


async def walk(nodes: FakeNodes) -> tuple[list[str], str]:
    end = await build_graph(nodes).ainvoke({}, {"recursion_limit": MAX_STEPS})
    return nodes.steps, end["outcome"]


ONE_TRY = ["extract", "validate"]


async def test_good_the_first_time() -> None:
    steps = ["load", "transcribe", *ONE_TRY, "save", "embed"]
    assert await walk(FakeNodes(good_on_try=1)) == (steps, "done")


async def test_good_on_the_third_try() -> None:
    nodes = FakeNodes(good_on_try=3)

    steps = ["load", "transcribe", *ONE_TRY * 3, "save", "embed"]
    assert await walk(nodes) == (steps, "done")
    # Each new try sees what was wrong with the one before.
    assert nodes.seen_problems == [[], ["problem 1"], ["problem 2"]]


async def test_never_good_goes_to_a_person() -> None:
    steps = ["load", "transcribe", *ONE_TRY * 3, "flag"]
    assert await walk(FakeNodes(good_on_try=99)) == (steps, "needs_review")


async def test_a_saved_transcript_is_not_made_again() -> None:
    steps = ["load", *ONE_TRY, "save", "embed"]
    assert await walk(FakeNodes(good_on_try=1, transcript="words")) == (steps, "done")


async def test_points_from_a_manager_never_go_back_to_the_ai() -> None:
    nodes = FakeNodes(good_on_try=1, transcript="words", has_observations=True)
    assert await walk(nodes) == (["load", "close", "embed"], "done")


async def test_one_feedback_leaves_nothing_behind_for_the_next() -> None:
    """The worker builds the graph once and uses it for all jobs."""
    graph = build_graph(FakeNodes(good_on_try=3))
    first = await graph.ainvoke({}, {"recursion_limit": MAX_STEPS})
    second = await graph.ainvoke({}, {"recursion_limit": MAX_STEPS})
    assert (first["tries"], second["tries"]) == (3, 3)


@pytest.mark.parametrize(
    ("earlier_calls", "steps"),
    [
        (12, ["load", "flag"]),
        (11, ["load", "extract", "validate", "flag"]),
        (10, ["load", "extract", "validate", "extract", "validate", "flag"]),
    ],
)
async def test_one_feedback_never_costs_more_than_twelve_calls(
    earlier_calls: int, steps: list[str]
) -> None:
    nodes = FakeNodes(good_on_try=99, transcript="words", llm_calls=earlier_calls)
    assert await walk(nodes) == (steps, "needs_review")
