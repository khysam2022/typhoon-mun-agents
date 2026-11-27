from __future__ import annotations

from typing import Any

# The requirements document says the process report is 20% of the final grade,
# but it does not define weights, bands, or how "dialogue quality" and
# "logical gaps" are scored. This function is an explicit PROVISIONAL
# placeholder until Sam confirms a rubric.


def provisional_report(session: dict[str, Any], messages: list[dict[str, Any]]) -> dict[str, Any]:
    knowledge_used = int(session.get("knowledge_turns_used") or 0)
    knowledge_limit = int(session.get("knowledge_turn_limit") or 10)
    callbacks = int(session.get("callback_count") or 0)
    role_exchanges = int(session.get("role_exchange_count") or 0)
    revisions = list(session.get("draft_revisions") or [])
    user_msgs = [m for m in messages if m.get("role") == "user"]
    agents_used = sorted({m.get("agent") for m in messages if m.get("role") == "assistant"})

    # Lightweight process heuristics only — not a real grade.
    collaboration = 0
    notes = []
    if "context" in agents_used:
        collaboration += 15
    else:
        notes.append("No Context Builder dialogue yet.")
    if knowledge_used:
        collaboration += min(25, knowledge_used * 3)
    else:
        notes.append("No Knowledge Supplier turns yet.")
    if role_exchanges:
        collaboration += min(25, role_exchanges * 8)
    else:
        notes.append("No role-exchange rounds yet.")
    if revisions:
        collaboration += min(20, len(revisions) * 7)
    else:
        notes.append("No student draft revisions stored.")
    if callbacks:
        collaboration += min(15, callbacks * 5)
    collaboration = max(0, min(100, collaboration))

    events = list(session.get("events") or [])
    has_draft = bool((session.get("draft") or "").strip())

    # Named process dimensions from the requirements doc. These are qualitative
    # notes only — not a teacher-confirmed 20% grade.
    dialogue_quality = []
    if len(user_msgs) >= 4:
        dialogue_quality.append(f"Student completed {len(user_msgs)} dialogue turns across {len(agents_used) or 0} agent(s).")
    elif user_msgs:
        dialogue_quality.append("Dialogue has started but is still short; more turns would give a richer process record.")
    else:
        dialogue_quality.append("No student–agent dialogue recorded yet.")
    if "context" in agents_used and "knowledge" in agents_used:
        dialogue_quality.append("Knowledge work happened after context, so the shared transcript could be reused.")

    logic_gaps = []
    if has_draft and not knowledge_used:
        logic_gaps.append("A draft exists without recorded knowledge-gathering turns; evidence coverage may be thin.")
    if role_exchanges and not revisions:
        logic_gaps.append("Role-exchange happened, but no later draft revision was stored.")
    if has_draft and role_exchanges == 0:
        logic_gaps.append("A draft was submitted but has not yet been challenged in a role-exchange round.")
    if not logic_gaps:
        logic_gaps.append("No automatic logic-gap flag from telemetry alone; qualitative judgement waits on the confirmed rubric.")

    collaboration_notes = []
    if has_draft:
        collaboration_notes.append("Student submitted their own draft (agents are not allowed to ghostwrite it).")
    if role_exchanges:
        collaboration_notes.append(f"Used {role_exchanges} role-exchange critique round(s).")
    if callbacks:
        collaboration_notes.append(f"Used {callbacks} knowledge callback(s), then could return to perspective.")
    if not (has_draft or role_exchanges or callbacks):
        collaboration_notes.append("Human–AI collaboration metrics are still empty (no draft, role-exchange, or callback yet).")

    return {
        "status": "provisional",
        "weight_of_final_grade_percent": 20,
        "rubric_confirmed": False,
        "provisional_process_score_0_to_100": collaboration,
        "metrics": {
            "user_turns": len(user_msgs),
            "agents_used": agents_used,
            "knowledge_turns_used": knowledge_used,
            "knowledge_turn_limit": knowledge_limit,
            "callback_count": callbacks,
            "role_exchange_count": role_exchanges,
            "draft_revision_count": len(revisions),
            "has_final_draft": has_draft,
            "event_count": len(events),
        },
        "process_dimensions": {
            "dialogue_quality": dialogue_quality,
            "logical_gaps": logic_gaps,
            "human_ai_collaboration": collaboration_notes,
        },
        "observations": notes or ["Process telemetry captured; qualitative scoring waits on the confirmed rubric."],
        "disclaimer": (
            "This score is a placeholder based only on activity counts. "
            "It is not a valid 20% process grade until the teacher confirms the rubric "
            "(dialogue quality, logical gaps, human-AI collaboration indicators, and score bands)."
        ),
    }


def export_speech_markdown(session: dict[str, Any]) -> str:
    country = session.get("country") or "Unassigned delegation"
    student = session.get("student_name") or "Delegate"
    draft = (session.get("draft") or "").strip() or "_No final draft has been submitted yet._"
    revisions = list(session.get("draft_revisions") or [])
    return (
        f"# Model UN Speech — {country}\n\n"
        f"**Delegate:** {student}\n\n"
        f"**Exported for offline conference use**\n\n"
        f"---\n\n"
        f"{draft}\n\n"
        f"---\n\n"
        f"_Revision history: {len(revisions)} stored version(s). "
        f"This file contains only the student's own wording; agents are not allowed to ghostwrite it._\n"
    )
