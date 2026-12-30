"""The way of one question through our steps.

    understand -> check_plan -> count -> search -> write -> check_text
        ^             |                              ^          |
        +--- again ---+                              +-- again -+

"count" and "search" are skipped when the plan does not need them. This is a workflow and not an
agent: the AI fills a form, and our code decides the next step.
"""

from typing import Any, Protocol

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.modules.assistant.state import AssistantState

MAX_TRIES = 3
# The longest way has 14 steps. A bug that makes a loop endless stops here and not at our bill.
MAX_STEPS = 16


class Nodes(Protocol):
    """Each step takes the state and gives back only the keys that it changed."""

    async def understand(self, state: AssistantState) -> AssistantState: ...
    async def check_plan(self, state: AssistantState) -> AssistantState: ...
    async def count(self, state: AssistantState) -> AssistantState: ...
    async def search(self, state: AssistantState) -> AssistantState: ...
    async def write(self, state: AssistantState) -> AssistantState: ...
    async def check_text(self, state: AssistantState) -> AssistantState: ...


Graph = CompiledStateGraph[AssistantState, Any, AssistantState, AssistantState]


def after_check_plan(state: AssistantState) -> str:
    if state["problems"]:
        return "understand" if state["tries"] < MAX_TRIES else END
    plan = state["plan"]
    if plan.route == "not_about_feedback":
        return END
    return "count" if plan.needs_numbers else "search"


def after_count(state: AssistantState) -> str:
    return "search" if state["plan"].needs_search else END


def after_search(state: AssistantState) -> str:
    """Nothing found means nothing to write about, so we don't even ask the AI."""
    return "write" if state["sources"] else END


def after_check_text(state: AssistantState) -> str:
    return "write" if state["problems"] and state["tries"] < MAX_TRIES else END


def build_graph(nodes: Nodes) -> Graph:
    graph = StateGraph(AssistantState)
    graph.add_node("understand", nodes.understand)
    graph.add_node("check_plan", nodes.check_plan)
    graph.add_node("count", nodes.count)
    graph.add_node("search", nodes.search)
    graph.add_node("write", nodes.write)
    graph.add_node("check_text", nodes.check_text)

    graph.add_edge(START, "understand")
    graph.add_edge("understand", "check_plan")
    graph.add_conditional_edges(
        "check_plan", after_check_plan, ["understand", "count", "search", END]
    )
    graph.add_conditional_edges("count", after_count, ["search", END])
    graph.add_conditional_edges("search", after_search, ["write", END])
    graph.add_edge("write", "check_text")
    graph.add_conditional_edges("check_text", after_check_text, ["write", END])
    return graph.compile()
