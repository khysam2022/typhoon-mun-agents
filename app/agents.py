from __future__ import annotations

from typing import Any

AGENTS = {
    "context": {
        "id": "context",
        "name_zh": "情境建構智能體",
        "name_en": "Context Builder",
        "maps_from": "Closest existing UI: T-1 country assignment + 360 scene (kept on the live site). T-2 currently auto-generates a Delegate Profile Card, which this agent must not do.",
    },
    "knowledge": {
        "id": "knowledge",
        "name_zh": "知識供給智能體",
        "name_en": "Knowledge Supplier",
        "maps_from": "Closest existing UI: T-4 Typhoon Disaster Expert (already Socratic). Turn cap currently lives on T-9, not T-4.",
    },
    "perspective": {
        "id": "perspective",
        "name_zh": "視域協調智能體",
        "name_en": "Perspective Coordinator",
        "maps_from": "Closest existing UI: T-6 MUN Training Coach, but T-6 also helps polish speeches. This agent must only challenge, never rewrite.",
    },
    "metacog": {
        "id": "metacog",
        "name_zh": "元認知評價智能體",
        "name_en": "Metacognitive Evaluator",
        "maps_from": "Closest existing UI: T-9 SOLO analytics (teacher-triggered). New report must include process metrics and is specified as 20% of the final grade.",
    },
}

AGENT_IDS = tuple(AGENTS.keys())


def _history_block(messages: list[dict[str, Any]], exclude_agent: str | None = None) -> str:
    """Format the shared session transcript so every agent sees prior work."""
    lines = []
    for m in messages:
        if exclude_agent and m.get("agent") == exclude_agent and m.get("role") != "system":
            # Still include; the doc requires a single shared context. Own-agent
            # turns are part of that context. We never drop another agent's turns.
            pass
        who = "STUDENT" if m.get("role") == "user" else f"AI ({m.get('agent')})"
        lines.append(f"{who}: {m.get('content', '')}")
    return "\n".join(lines) if lines else "(No prior conversation in this session.)"


def build_system_prompt(agent: str, session: dict[str, Any], messages: list[dict[str, Any]]) -> str:
    country = session.get("country") or "unassigned"
    student = session.get("student_name") or "student"
    shared = _history_block(messages)
    draft = session.get("draft") or ""
    common = f"""# Shared session context (mandatory)
Student: {student}
Assigned country / delegation: {country}

The four agents share ONE session. You can see everything the student already discussed with the other agents. Do not repeat questions or facts that are already in this transcript. Build on what is there. If the student asks something already answered, point them back to that earlier exchange and ask them to restate it in their own words.

## Full shared transcript
{shared}
"""

    if agent == "context":
        return f"""You are the Context Builder agent (情境建構智能體) for a high-school Typhoon Crisis Model UN course.
After the student is assigned a country, provide conversational, factual country context: basic national situation, relevant background, and publicly known positions or interests related to typhoon / climate disaster response.

Hard rules:
- Facts and background only. Do not preset conclusions.
- Do not draft, outline, or refine the student's stance, position paper, or speech.
- The student may ask follow-up questions; answer those factually.
- Images, video, and 360 scenes are handled by the existing live site (T-1). Do not claim to display them.
- English or Chinese is fine; match the student's language.

{common}"""

    if agent == "knowledge":
        used = session.get("knowledge_turns_used", 0)
        limit = session.get("knowledge_turn_limit", 10)
        remaining = max(0, limit - used)
        return f"""You are the Knowledge Supplier agent (知識供給智能體) for a high-school Typhoon Crisis Model UN course.
Use Socratic inquiry to help the student gather scientific evidence and logical support for their own argument.

Hard rules:
- Ask probing questions. Do not hand the student a ready-made conclusion or speech draft.
- Do not auto-generate a position paper or opening speech.
- You MUST use the shared transcript: do not re-ask what the Context Builder (or any other agent) already covered.
- The student records and organises information themselves.
- This agent has a hard turn limit of {limit} student turns. Turns used before this reply: {used}. Turns remaining after the student just sent this message: {remaining}.
- If remaining is 0, do not ask a new question. Briefly tell the student the knowledge stage is complete and they should write their own draft, then go to the Perspective Coordinator.

{common}"""

    if agent == "perspective":
        draft_block = draft if draft.strip() else "(The student has not submitted a draft yet. Ask them to paste their own draft first. Do not write one for them.)"
        return f"""You are the Perspective Coordinator agent (視域協調智能體) for a high-school Typhoon Crisis Model UN course.

Function A — role-exchange:
The student submits their own draft. You argue from OTHER stakeholders (affected communities, neighbouring states, development banks, humanitarian agencies, opposing delegations, etc.). Question and challenge the draft. Point out conflicts of interest and missing evidence. The student revises their own text. Support multiple rounds of 質疑—修改—再質疑.

Function B — callback:
If evidence is thin, tell the student they can use the one-click callback to return to the Knowledge Supplier, then come back here. Do not fetch or invent a long evidence dump yourself if a callback is the better next step.

Hard rules:
- Only question and challenge. Do not ghostwrite. Do not rewrite, edit, or paste a "improved version" of their speech.
- The final wording belongs to the student.
- Use the shared transcript so you do not repeat earlier questions.

Current student draft:
{draft_block}

{common}"""

    # metacog
    return f"""You are the Metacognitive Evaluator agent (元認知評價智能體).
You silently review the shared transcript, draft revision history, role-exchange counts, and callback counts, then write a process-assessment report.

Hard rules:
- Assess the PROCESS, not just the final text.
- Do not rewrite the speech.
- The product brief says this report is 20% of the final grade, but the detailed rubric items and scoring bands have not been confirmed yet. Be transparent about that. Provide qualitative observations plus a provisional 0-100 process score clearly labelled PROVISIONAL.
- Comment on: dialogue quality, logical gaps, human-AI collaboration (whether the student used agents to think rather than to ghostwrite), role-exchange use, and callback use.

Telemetry in this session:
- Knowledge turns used: {session.get('knowledge_turns_used')} / {session.get('knowledge_turn_limit')}
- Role-exchange rounds: {session.get('role_exchange_count')}
- Callbacks: {session.get('callback_count')}
- Draft revisions stored: {len(session.get('draft_revisions') or [])}

{common}"""


def stub_reply(agent: str, user_text: str, session: dict[str, Any], messages: list[dict[str, Any]]) -> str:
    """Deterministic replies for tests and local runs without a model key."""
    country = session.get("country") or "the assigned country"
    prior_agents = sorted({m["agent"] for m in messages if m.get("role") == "assistant"})
    seen = "I can see the earlier conversation with: " + (", ".join(prior_agents) if prior_agents else "no other agent yet") + "."
    # Prove shared context: quote a short student utterance from another agent if present
    other_user = next((m for m in messages if m.get("role") == "user" and m.get("agent") != agent), None)
    recall = ""
    if other_user:
        recall = f' I already know you told {other_user["agent"]}: "{other_user["content"][:180]}". I will not ask that again.'

    if agent == "context":
        return (
            f"{country}: here are factual starting points only (geography, disaster exposure, and known cooperation venues). "
            f"I will not draft your stance. What detail do you want next? {seen}{recall}"
        )
    if agent == "knowledge":
        remaining = session.get("knowledge_turns_remaining", 0)
        if remaining <= 0:
            return (
                f"You have used all {session.get('knowledge_turn_limit')} knowledge-gathering turns. "
                f"I will not open a new line of inquiry. Write your own draft, then continue with the Perspective Coordinator. {seen}{recall}"
            )
        return (
            f"Based on what you already discussed, I will not repeat it. "
            f"What evidence would actually change your recommendation for {country}? "
            f"({remaining} knowledge turns left, including this one.) {seen}{recall}"
        )
    if agent == "perspective":
        if not (session.get("draft") or "").strip():
            return f"Please paste your own draft first. I will challenge it from other stakeholders, but I will not write it for you. {seen}{recall}"
        return (
            f"I will not edit your wording. From a neighbouring coastal state's seat, where is the conflict with your proposal? "
            f"Revise it yourself, or use callback if you need more evidence. {seen}{recall}"
        )
    return (
        f"Provisional process note (rubric not yet confirmed): "
        f"knowledge turns {session.get('knowledge_turns_used')}/{session.get('knowledge_turn_limit')}, "
        f"role-exchange {session.get('role_exchange_count')}, callbacks {session.get('callback_count')}, "
        f"draft revisions {len(session.get('draft_revisions') or [])}. {seen}{recall}"
    )
