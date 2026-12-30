"""The way of one feedback through our steps.

    load -> transcribe -> extract -> validate -> save -> embed
                             ^           |
                             +-- again --+-----> flag (after 3 bad answers)

This is a workflow and not an agent: our code decides the next step, never the LLM.
"""

from typing import Any, Protocol

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.modules.extraction.service import MAX_TRIES
from app.modules.pipeline.state import PipelineState

# The longest way has 10 steps. A bug that makes a loop endless stops here and not at our bill.
MAX_STEPS = 12
# For one feedback in its whole life. A feedback that always fails can't cost more than this.
MAX_LLM_CALLS = 12


class Nodes(Protocol):
    """Each step takes the state and gives back only the keys that it changed."""

    async def load(self, state: PipelineState) -> PipelineState: ...
    async def transcribe(self, state: PipelineState) -> PipelineState: ...
    async def extract(self, state: PipelineState) -> PipelineState: ...
    async def validate(self, state: PipelineState) -> PipelineState: ...
    async def save(self, state: PipelineState) -> PipelineState: ...
    async def flag(self, state: PipelineState) -> PipelineState: ...
    async def close(self, state: PipelineState) -> PipelineState: ...
    async def embed(self, state: PipelineState) -> PipelineState: ...


Graph = CompiledStateGraph[PipelineState, Any, PipelineState, PipelineState]


def after_load(state: PipelineState) -> str:
    """Start where the last attempt stopped."""
    if state["has_observations"]:
        return "close"
    if state["transcript"] is None:
        return "transcribe"
    return "extract" if state["llm_calls"] < MAX_LLM_CALLS else "flag"


def after_validate(state: PipelineState) -> str:
    if not state["problems"]:
        return "save"
    may_ask_again = state["tries"] < MAX_TRIES and state["llm_calls"] < MAX_LLM_CALLS
    return "extract" if may_ask_again else "flag"


def build_graph(nodes: Nodes) -> Graph:
    graph = StateGraph(PipelineState)
    graph.add_node("load", nodes.load)
    graph.add_node("transcribe", nodes.transcribe)
    graph.add_node("extract", nodes.extract)
    graph.add_node("validate", nodes.validate)
    graph.add_node("save", nodes.save)
    graph.add_node("flag", nodes.flag)
    graph.add_node("close", nodes.close)
    graph.add_node("embed", nodes.embed)

    graph.add_edge(START, "load")
    graph.add_conditional_edges("load", after_load, ["transcribe", "extract", "close", "flag"])
    graph.add_edge("transcribe", "extract")
    graph.add_edge("extract", "validate")
    graph.add_conditional_edges("validate", after_validate, ["save", "extract", "flag"])
    graph.add_edge("save", "embed")
    graph.add_edge("close", "embed")
    graph.add_edge("embed", END)
    graph.add_edge("flag", END)
    return graph.compile()
