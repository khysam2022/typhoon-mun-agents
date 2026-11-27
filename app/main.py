from __future__ import annotations

import json
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field

from . import db
from .agents import AGENT_IDS, AGENTS
from .graph import run_turn
from .scoring import export_speech_markdown, provisional_report
from .settings import CORS_ORIGINS, HUB_TOKEN, KNOWLEDGE_TURN_LIMIT, stub_mode

app = FastAPI(
    title="Typhoon MUN Agent Hub",
    version="0.1.0",
    description="Companion LangGraph backend for Typhoon Crisis MUN. Does not replace the live Node site.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS or ["https://typhoon-mun.onrender.com"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup() -> None:
    db.init_db()


def _check_token(x_hub_token: str | None) -> None:
    if not HUB_TOKEN:
        return
    if not x_hub_token or not secrets.compare_digest(x_hub_token, HUB_TOKEN):
        raise HTTPException(status_code=401, detail="Invalid or missing X-Hub-Token")


def _load(session_id: str) -> tuple[db.SessionRow, list[db.MessageRow], dict[str, Any], list[dict[str, Any]]]:
    with db.session_scope() as s:
        row = db.get_session(s, session_id)
        if not row:
            raise HTTPException(status_code=404, detail="Session not found")
        messages = db.list_messages(s, session_id)
        payload = db.session_to_dict(row, messages)
        # Detach simple dicts before the session closes.
        msg_dicts = list(payload["messages"])
        sess = {k: v for k, v in payload.items() if k != "messages"}
        return row, messages, sess, msg_dicts


class CreateSessionIn(BaseModel):
    student_name: str = Field(..., min_length=1, max_length=200)
    country: str = Field(..., min_length=1, max_length=120)
    knowledge_turn_limit: int | None = Field(default=None, ge=1, le=50)


class ChatIn(BaseModel):
    agent: str
    message: str = Field(..., min_length=1)


class DraftIn(BaseModel):
    text: str = Field(..., min_length=1)


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "service": "typhoon-mun-agents",
        "stub_mode": stub_mode(),
        "agents": list(AGENT_IDS),
    }


@app.get("/v1/agents")
def list_agents(x_hub_token: str | None = Header(default=None)) -> dict[str, Any]:
    _check_token(x_hub_token)
    return {"agents": AGENTS}


@app.post("/v1/sessions")
def create_session(body: CreateSessionIn, x_hub_token: str | None = Header(default=None)) -> dict[str, Any]:
    _check_token(x_hub_token)
    sid = uuid.uuid4().hex
    limit = body.knowledge_turn_limit or KNOWLEDGE_TURN_LIMIT
    with db.session_scope() as s:
        row = db.SessionRow(
            id=sid,
            student_name=body.student_name.strip(),
            country=body.country.strip(),
            active_agent="context",
            knowledge_turn_limit=limit,
        )
        s.add(row)
        db.add_event(s, sid, "session_created", body.country.strip())
        s.commit()
        s.refresh(row)
        return db.session_to_dict(row, [])


@app.get("/v1/sessions/{session_id}")
def get_session(session_id: str, x_hub_token: str | None = Header(default=None)) -> dict[str, Any]:
    _check_token(x_hub_token)
    _, _, sess, msgs = _load(session_id)
    sess["messages"] = msgs
    return sess


@app.post("/v1/sessions/{session_id}/chat")
def chat(session_id: str, body: ChatIn, x_hub_token: str | None = Header(default=None)) -> dict[str, Any]:
    _check_token(x_hub_token)
    agent = body.agent.strip()
    if agent not in AGENT_IDS:
        raise HTTPException(status_code=400, detail=f"Unknown agent. Use one of: {', '.join(AGENT_IDS)}")

    with db.session_scope() as s:
        row = db.get_session(s, session_id)
        if not row:
            raise HTTPException(status_code=404, detail="Session not found")

        if agent == "knowledge":
            if row.knowledge_turns_used >= row.knowledge_turn_limit:
                raise HTTPException(
                    status_code=409,
                    detail=f"Knowledge-turn limit reached ({row.knowledge_turn_limit}). Submit a draft or return to the Perspective Coordinator.",
                )
            row.knowledge_turns_used += 1

        db.add_message(s, session_id, agent, "user", body.message)
        row.active_agent = agent
        row.updated_at = datetime.now(timezone.utc)
        s.commit()

        messages = db.list_messages(s, session_id)
        sess = db.session_to_dict(row)
        msg_dicts = [
            {"agent": m.agent, "role": m.role, "content": m.content}
            for m in messages
        ]
        result = run_turn(sess, msg_dicts, agent, body.message)

        # Persist any counters the graph updated (role-exchange).
        row.role_exchange_count = int(sess.get("role_exchange_count") or row.role_exchange_count)
        reply = result.get("reply") or ""
        db.add_message(s, session_id, agent, "assistant", reply)
        s.commit()
        messages = db.list_messages(s, session_id)
        out = db.session_to_dict(row, messages)
        out["reply"] = reply
        out["mode"] = result.get("mode")
        return out


@app.post("/v1/sessions/{session_id}/drafts")
def submit_draft(session_id: str, body: DraftIn, x_hub_token: str | None = Header(default=None)) -> dict[str, Any]:
    _check_token(x_hub_token)
    with db.session_scope() as s:
        row = db.get_session(s, session_id)
        if not row:
            raise HTTPException(status_code=404, detail="Session not found")
        revisions = json.loads(row.draft_revisions_json or "[]")
        if row.draft:
            revisions.append({"text": row.draft, "replaced_at": datetime.now(timezone.utc).isoformat()})
        row.draft = body.text
        row.draft_revisions_json = json.dumps(revisions, ensure_ascii=False)
        row.active_agent = "perspective"
        row.pending_return_agent = None
        db.add_event(s, session_id, "draft_submitted", f"revision_count={len(revisions)+1}")
        s.commit()
        messages = db.list_messages(s, session_id)
        out = db.session_to_dict(row, messages)
        out["notice"] = "Draft stored as the student's own wording. Next: chat with agent=perspective. The agent will not edit this text."
        return out


@app.post("/v1/sessions/{session_id}/callback")
def callback_to_knowledge(session_id: str, x_hub_token: str | None = Header(default=None)) -> dict[str, Any]:
    _check_token(x_hub_token)
    with db.session_scope() as s:
        row = db.get_session(s, session_id)
        if not row:
            raise HTTPException(status_code=404, detail="Session not found")
        if row.knowledge_turns_used >= row.knowledge_turn_limit:
            raise HTTPException(status_code=409, detail="No knowledge turns remain, so callback is unavailable.")
        row.pending_return_agent = row.active_agent if row.active_agent != "knowledge" else (row.pending_return_agent or "perspective")
        row.active_agent = "knowledge"
        row.callback_count += 1
        db.add_event(s, session_id, "callback", f"return_to={row.pending_return_agent}")
        s.commit()
        messages = db.list_messages(s, session_id)
        out = db.session_to_dict(row, messages)
        out["notice"] = "Returned to the Knowledge Supplier. Chat there, then POST /callback/return."
        return out


@app.post("/v1/sessions/{session_id}/callback/return")
def callback_return(session_id: str, x_hub_token: str | None = Header(default=None)) -> dict[str, Any]:
    _check_token(x_hub_token)
    with db.session_scope() as s:
        row = db.get_session(s, session_id)
        if not row:
            raise HTTPException(status_code=404, detail="Session not found")
        target = row.pending_return_agent or "perspective"
        row.active_agent = target
        row.pending_return_agent = None
        db.add_event(s, session_id, "callback_return", f"back_to={target}")
        s.commit()
        messages = db.list_messages(s, session_id)
        out = db.session_to_dict(row, messages)
        out["notice"] = f"Returned to the {target} agent with the full shared transcript still in place."
        return out


@app.get("/v1/sessions/{session_id}/report")
def report(session_id: str, x_hub_token: str | None = Header(default=None)) -> dict[str, Any]:
    _check_token(x_hub_token)
    with db.session_scope() as s:
        row = db.get_session(s, session_id)
        if not row:
            raise HTTPException(status_code=404, detail="Session not found")
        messages = db.list_messages(s, session_id)
        sess = db.session_to_dict(row, messages)
        generated = provisional_report(sess, sess["messages"])
        row.report_json = json.dumps(generated, ensure_ascii=False)
        s.commit()
        return generated


@app.get("/v1/sessions/{session_id}/export.md")
def export_md(session_id: str, x_hub_token: str | None = Header(default=None)) -> PlainTextResponse:
    _check_token(x_hub_token)
    _, _, sess, _ = _load(session_id)
    body = export_speech_markdown(sess)
    filename = f"mun-speech-{sess['country'].replace(' ', '-').lower()}.md"
    return PlainTextResponse(
        body,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/", response_class=HTMLResponse)
def demo() -> str:
    """Tiny standalone demo. Not wired into the live typhoon-mun UI yet."""
    return """<!doctype html>
<meta charset="utf-8">
<title>Typhoon MUN Agent Hub (companion, not production UI)</title>
<style>
 body{font-family:system-ui,sans-serif;max-width:860px;margin:24px auto;padding:0 16px;background:#0f172a;color:#e2e8f0}
 h1{font-size:1.15rem} .hint{color:#94a3b8;font-size:.9rem}
 input,textarea,select,button{font:inherit;padding:8px;border-radius:8px;border:1px solid #334155;background:#1e293b;color:#e2e8f0}
 button{background:#38bdf8;color:#082f49;font-weight:700;border:0;cursor:pointer}
 pre{background:#1e293b;padding:12px;border-radius:8px;overflow:auto;white-space:pre-wrap}
 .row{display:flex;gap:8px;flex-wrap:wrap;margin:8px 0}
</style>
<h1>Typhoon MUN Agent Hub — local / companion demo</h1>
<p class="hint">This is not the live student site. The production UI remains at typhoon-mun.onrender.com. This page only exercises the new LangGraph hub.</p>
<div class="row">
  <input id="name" placeholder="Student name" value="Demo Student">
  <input id="country" placeholder="Country" value="Philippines">
  <button onclick="createS()">Create session</button>
</div>
<div class="row">
  <select id="agent">
    <option value="context">情境建構 / context</option>
    <option value="knowledge">知識供給 / knowledge</option>
    <option value="perspective">視域協調 / perspective</option>
    <option value="metacog">元認知評價 / metacog</option>
  </select>
  <textarea id="msg" rows="3" style="flex:1" placeholder="Message"></textarea>
  <button onclick="send()">Send</button>
</div>
<div class="row">
  <textarea id="draft" rows="4" style="flex:1" placeholder="Student's own draft (not written by an agent)"></textarea>
  <button onclick="saveDraft()">Submit draft</button>
  <button onclick="cb()">Callback to knowledge</button>
  <button onclick="back()">Return from callback</button>
  <button onclick="rep()">Process report</button>
</div>
<pre id="out">No session yet.</pre>
<script>
let sid=null;
const out=document.getElementById('out');
async function api(path, opt){
  const r=await fetch(path, Object.assign({headers:{'Content-Type':'application/json'}}, opt||{}));
  const t=await r.text();
  let j; try{j=JSON.parse(t)}catch(e){j={raw:t,status:r.status}}
  if(!r.ok) throw new Error((j.detail||t||r.status));
  return j;
}
async function createS(){
  const j=await api('/v1/sessions',{method:'POST',body:JSON.stringify({student_name:name.value,country:country.value})});
  sid=j.id; out.textContent=JSON.stringify(j,null,2);
}
async function send(){
  if(!sid) return alert('Create a session first');
  const j=await api('/v1/sessions/'+sid+'/chat',{method:'POST',body:JSON.stringify({agent:agent.value,message:msg.value})});
  msg.value=''; out.textContent=JSON.stringify({reply:j.reply,mode:j.mode,active_agent:j.active_agent,knowledge_turns_used:j.knowledge_turns_used,role_exchange_count:j.role_exchange_count,messages:j.messages},null,2);
}
async function saveDraft(){
  const j=await api('/v1/sessions/'+sid+'/drafts',{method:'POST',body:JSON.stringify({text:draft.value})});
  out.textContent=JSON.stringify(j,null,2);
}
async function cb(){ out.textContent=JSON.stringify(await api('/v1/sessions/'+sid+'/callback',{method:'POST'}),null,2); }
async function back(){ out.textContent=JSON.stringify(await api('/v1/sessions/'+sid+'/callback/return',{method:'POST'}),null,2); }
async function rep(){ out.textContent=JSON.stringify(await api('/v1/sessions/'+sid+'/report'),null,2); }
</script>
"""
