from __future__ import annotations

import os
import tempfile
from pathlib import Path

# Use an isolated sqlite file before the app binds its engine.
os.environ.pop("MODEL_API_KEY", None)
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(tempfile.mkdtemp()) / "test.db")
os.environ["HUB_TOKEN"] = ""

from fastapi.testclient import TestClient

from app.db import init_db
from app.main import app


init_db()
client = TestClient(app)


def _session(country="Philippines", name="Ada"):
    r = client.post("/v1/sessions", json={"student_name": name, "country": country, "knowledge_turn_limit": 3})
    assert r.status_code == 200, r.text
    return r.json()


def test_health_and_stub_mode():
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["stub_mode"] is True
    assert body["agents"] == ["context", "knowledge", "perspective", "metacog"]


def test_shared_context_is_visible_across_agents():
    """Agent B must know what the student already told agent A."""
    s = _session()
    sid = s["id"]
    first = client.post(
        f"/v1/sessions/{sid}/chat",
        json={"agent": "context", "message": "My coastal barangay lost fishing boats in the last typhoon."},
    )
    assert first.status_code == 200, first.text
    assert first.json()["mode"] == "stub"

    second = client.post(
        f"/v1/sessions/{sid}/chat",
        json={"agent": "knowledge", "message": "I need evidence for a relief-fund proposal."},
    )
    assert second.status_code == 200, second.text
    reply = second.json()["reply"]
    assert "fishing boats" in reply
    assert "context" in reply
    assert "will not ask that again" in reply.lower() or "I already know" in reply


def test_knowledge_turn_limit_is_enforced():
    s = _session()
    sid = s["id"]
    for i in range(3):
        r = client.post(f"/v1/sessions/{sid}/chat", json={"agent": "knowledge", "message": f"Question {i+1}"})
        assert r.status_code == 200, r.text
        assert r.json()["knowledge_turns_used"] == i + 1
    last_ok = r.json()["reply"]
    assert "all 3 knowledge-gathering turns" in last_ok or "will not open a new line" in last_ok

    blocked = client.post(f"/v1/sessions/{sid}/chat", json={"agent": "knowledge", "message": "One more?"})
    assert blocked.status_code == 409


def test_perspective_does_not_rewrite_and_callback_roundtrip():
    s = _session()
    sid = s["id"]
    client.post(f"/v1/sessions/{sid}/chat", json={"agent": "context", "message": "We represent the Philippines."})
    drafted = client.post(
        f"/v1/sessions/{sid}/drafts",
        json={"text": "We demand a global loss-and-damage fund paid only by Annex I states."},
    )
    assert drafted.status_code == 200
    assert drafted.json()["active_agent"] == "perspective"
    assert "We demand a global loss-and-damage fund" in drafted.json()["draft"]

    challenged = client.post(
        f"/v1/sessions/{sid}/chat",
        json={"agent": "perspective", "message": "Here is my draft. Please review it."},
    )
    assert challenged.status_code == 200
    reply = challenged.json()["reply"]
    assert "will not edit" in reply.lower() or "will not write" in reply.lower()
    assert challenged.json()["role_exchange_count"] == 1

    cb = client.post(f"/v1/sessions/{sid}/callback")
    assert cb.status_code == 200
    assert cb.json()["active_agent"] == "knowledge"
    assert cb.json()["callback_count"] == 1
    assert cb.json()["pending_return_agent"] == "perspective"

    client.post(
        f"/v1/sessions/{sid}/chat",
        json={"agent": "knowledge", "message": "What evidence is missing for loss and damage?"},
    )
    back = client.post(f"/v1/sessions/{sid}/callback/return")
    assert back.status_code == 200
    assert back.json()["active_agent"] == "perspective"
    assert back.json()["pending_return_agent"] is None

    # Knowledge reply must still be in the shared log when we return.
    history = client.get(f"/v1/sessions/{sid}").json()["messages"]
    agents_in_log = {m["agent"] for m in history}
    assert {"context", "knowledge", "perspective"} <= agents_in_log


def test_provisional_report_and_export():
    s = _session(country="Japan")
    sid = s["id"]
    client.post(f"/v1/sessions/{sid}/drafts", json={"text": "Japan will share early-warning technology."})
    rep = client.get(f"/v1/sessions/{sid}/report").json()
    assert rep["status"] == "provisional"
    assert rep["weight_of_final_grade_percent"] == 20
    assert rep["rubric_confirmed"] is False
    assert "provisional_process_score_0_to_100" in rep

    md = client.get(f"/v1/sessions/{sid}/export.md")
    assert md.status_code == 200
    assert "Japan will share early-warning technology." in md.text
    assert "ghostwrite" in md.text.lower() or "student's own wording" in md.text.lower()


def test_demo_page_walks_through_four_agent_flow():
    r = client.get("/")
    assert r.status_code == 200
    html = r.text
    assert "four-agent workshop" in html.lower() or "Four-agent" in html or "four-agent" in html
    assert "Shared session transcript" in html
    assert "10-turn cap" in html or "Knowledge turns" in html
    assert "/v1/sessions/'+sid+'/callback" in html or "/callback" in html
    assert "Export speech" in html
    assert "/export.md" in html
    assert "process report" in html.lower()
    for label in ("情境建構", "知識供給", "視域協調", "元認知評價"):
        assert label in html


def test_telemetry_events_and_process_dimensions():
    s = _session()
    sid = s["id"]
    client.post(f"/v1/sessions/{sid}/chat", json={"agent": "context", "message": "What is our disaster exposure?"})
    client.post(f"/v1/sessions/{sid}/drafts", json={"text": "We propose a regional early-warning compact."})
    client.post(f"/v1/sessions/{sid}/chat", json={"agent": "perspective", "message": "Please challenge this draft."})
    client.post(
        f"/v1/sessions/{sid}/drafts",
        json={"text": "We propose a regional early-warning compact and a loss-and-damage window."},
    )

    sess = client.get(f"/v1/sessions/{sid}")
    assert sess.status_code == 200
    body = sess.json()
    kinds = {e["kind"] for e in body["events"]}
    assert "session_created" in kinds
    assert "draft_submitted" in kinds
    assert "role_exchange" in kinds
    assert body["role_exchange_count"] == 1
    assert len(body["draft_revisions"]) == 1

    rep = client.get(f"/v1/sessions/{sid}/report")
    assert rep.status_code == 200
    report = rep.json()
    assert report["status"] == "provisional"
    assert report["rubric_confirmed"] is False
    assert report["weight_of_final_grade_percent"] == 20
    dims = report["process_dimensions"]
    assert "dialogue_quality" in dims
    assert "logical_gaps" in dims
    assert "human_ai_collaboration" in dims
    assert report["metrics"]["draft_revision_count"] == 1
    assert report["metrics"]["role_exchange_count"] == 1
    assert "session_created" in {e["kind"] for e in report["events"]}
