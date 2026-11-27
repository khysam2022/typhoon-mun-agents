from __future__ import annotations

from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from .agents import AGENT_IDS, build_system_prompt
from .llm import generate


class HubState(TypedDict, total=False):
    session: dict[str, Any]
    messages: list[dict[str, Any]]
    agent: str
    user_text: str
    reply: str
    mode: str
    error: str


def _route(state: HubState) -> Literal["context", "knowledge", "perspective", "metacog", "blocked"]:
    if state.get("error"):
        return "blocked"
    agent = state.get("agent") or "context"
    if agent not in AGENT_IDS:
        return "blocked"
    return agent  # type: ignore[return-value]


def _guard(state: HubState) -> HubState:
    session = state["session"]
    agent = state["agent"]
    if agent == "knowledge":
        # The incoming student turn counts immediately.
        used = int(session.get("knowledge_turns_used") or 0)
        limit = int(session.get("knowledge_turn_limit") or 10)
        if used > limit:
            # used is incremented by the API before the graph runs, so used == limit is the last allowed turn.
            state["error"] = "Knowledge-turn limit already exceeded."
            return state
        session["knowledge_turns_remaining"] = max(0, limit - used)
    if agent == "perspective" and state.get("user_text"):
        # A challenge turn after a draft counts as a role-exchange.
        if (session.get("draft") or "").strip():
            session["role_exchange_count"] = int(session.get("role_exchange_count") or 0) + 1
    return state


def _run_agent(agent: str, state: HubState) -> HubState:
    if state.get("error"):
        return state
    session = state["session"]
    messages = state["messages"]
    prompt = build_system_prompt(agent, session, messages)
    out = generate(agent, prompt, state["user_text"], session, messages)
    state["reply"] = out["text"]
    state["mode"] = out["mode"]
    return state


def node_context(state: HubState) -> HubState:
    return _run_agent("context", state)


def node_knowledge(state: HubState) -> HubState:
    return _run_agent("knowledge", state)


def node_perspective(state: HubState) -> HubState:
    return _run_agent("perspective", state)


def node_metacog(state: HubState) -> HubState:
    return _run_agent("metacog", state)


def node_blocked(state: HubState) -> HubState:
    state["reply"] = state.get("error") or "This request cannot be handled."
    state["mode"] = "error"
    return state


def build_hub_graph():
    """Hub + 4 agent nodes. Shared context is the session transcript in HubState."""
    g = StateGraph(HubState)
    g.add_node("guard", _guard)
    g.add_node("context", node_context)
    g.add_node("knowledge", node_knowledge)
    g.add_node("perspective", node_perspective)
    g.add_node("metacog", node_metacog)
    g.add_node("blocked", node_blocked)
    g.add_edge(START, "guard")
    g.add_conditional_edges(
        "guard",
        _route,
        {
            "context": "context",
            "knowledge": "knowledge",
            "perspective": "perspective",
            "metacog": "metacog",
            "blocked": "blocked",
        },
    )
    for name in ("context", "knowledge", "perspective", "metacog", "blocked"):
        g.add_edge(name, END)
    return g.compile()


HUB = build_hub_graph()


def run_turn(session: dict[str, Any], messages: list[dict[str, Any]], agent: str, user_text: str) -> HubState:
    initial: HubState = {
        "session": session,
        "messages": messages,
        "agent": agent,
        "user_text": user_text,
        "reply": "",
        "mode": "",
        "error": "",
    }
    return HUB.invoke(initial)
