from __future__ import annotations

from typing import Any

from .agents import stub_reply
from .settings import MODEL_API_KEY, MODEL_BASE_URL, MODEL_NAME, stub_mode


def generate(agent: str, system_prompt: str, user_text: str, session: dict[str, Any], messages: list[dict[str, Any]]) -> dict[str, Any]:
    """Return {text, mode}. mode is 'stub' or 'model'."""
    if stub_mode():
        return {"text": stub_reply(agent, user_text, session, messages), "mode": "stub"}

    from langchain_openai import ChatOpenAI
    from langchain_core.messages import HumanMessage, SystemMessage

    llm = ChatOpenAI(
        model=MODEL_NAME,
        api_key=MODEL_API_KEY,
        base_url=MODEL_BASE_URL,
        temperature=0.4,
    )
    result = llm.invoke([
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_text),
    ])
    text = result.content if isinstance(result.content, str) else str(result.content)
    return {"text": text, "mode": "model"}
