# Typhoon MUN Agent Hub (companion)

Companion **LangGraph** backend for [Typhoon Crisis MUN](https://typhoon-mun.onrender.com). It does **not** replace or overwrite the live Node site (`srv-dbbd6ljbc2fs73aot0tg`). Nothing in this folder has been deployed to Render.

This is a local scaffold (27 Nov 2026, Asia/Hong Kong). It is not yet in GitHub: the live repo `ching1314520/typhoon-mun` was not accessible from this environment, and this service should live in a **separate repo or a non-`main` branch** so Render auto-deploy on `main` cannot overwrite production.

## What the live site already does

The production app is a Node/Express single-page site (last live deploy 20 Oct 2026, 10:35 Asia/Hong Kong, commit `c13970f`, message "remove stray file", manual trigger). Students and teachers log in; data is saved on the **server** (`/api/state`, `/api/student/:name`, `/api/admin`). Model calls already go through **`POST /api/ai`** so the API key stays on the Node server.

Student flow already in production:

1. **T-1 Random Birth Simulator** — assign one of 10 countries, then open a 360° disaster scene (`pannellum`, images at `/panoramas/{country}.png`; all 10 files are live). Vocabulary brainstorm.
2. **T-2 Delegate Profile Card** — after a **T-9** Socratic reflection chat (default **10 turns**) and analysis, the system **auto-generates** a profile card (including diplomatic stance). This conflicts with the new brief: the Context Builder must not draft the student's stance.
3. **T-4 Typhoon Disaster Expert** — Socratic science chat (English only).
4. **T-6 MUN Training Coach** — preparation, speech drafting, debate, resolution. This is more "coach / polish" than the new "challenge only, never rewrite" Perspective Coordinator.
5. **Shared history already exists**, but as **client-side prompt stuffing** (`sharedHistory()` + Look-Back Rule). Each agent can see the student's other chats, profile card, T-9 analysis, and vocabulary (teacher can cap recent messages, default 16×600 characters, or send all).
6. **T-9 teacher analytics** — SOLO levels 1–4 across language, culture, thinking, learning (25% each). This is not the new 20% process-assessment report (no callback / role-exchange counts).
7. Homework boxes, transcript download, word bank, teacher-editable prompts, RAG knowledge base (`mun/`, `profile/`, `typhoon/`).

Teacher settings support Poe, OpenRouter, OpenAI, Claude, DeepSeek, Grok, or a custom OpenAI-compatible base URL.

### Gap versus the requirements document

| Requirement | Live site today | This hub |
|---|---|---|
| 1 hub + 4 agents, shared session context | Partial:  T-4/T-6/T-9 share history via prompt injection | First-class shared transcript in SQLite/Postgres; every agent receives the full log |
| Context Builder (facts only, no stance drafting) | T-1 + T-2 (T-2 *does* generate a stance card) | `context` agent, facts only |
| Knowledge Supplier, 10-turn cap, Socratic, no draft | T-4 is Socratic but has **no** turn cap (the cap is on T-9) | `knowledge` agent, hard cap, 409 when exceeded |
| Role-exchange + one-click callback | Not present as specified | `perspective` + `/callback` + `/callback/return` |
| Silent telemetry + 20% process report + speech export | T-9 SOLO report; no 20% rubric; chats can be downloaded | Provisional report (rubric **not** confirmed) + Markdown export |
| Multimodal / 360 | Already on the live T-1 panorama | Stubbed / left on the live site (lowest priority) |

## Recommended architecture

```
[Existing typhoon-mun Node app]          [NEW typhoon-mun-agents]
  auth, T-1 360, homework,                 FastAPI + LangGraph hub
  teacher settings, RAG KB,                4 agent nodes
  current T-2/T-4/T-6/T-9 UI               shared session DB
           |                                        |
           |  later: additive UI calls              |
           +---------> POST /v1/sessions... --------+
                       or Node proxies /api/hub/*
```

1. Keep `typhoon-mun` as the student/teacher shell. Do not auto-deploy unfinished work onto `main`.
2. Run this hub as a **second Free web service** in the same Render workspace, region **Singapore**.
3. Store shared context in **Postgres** (one Free DB is allowed per workspace, but it **expires after 30 days** and has no backups). For a real class, use paid Postgres at **$6/month** (`0.1c-256mb`) + **$0.30/GB** storage. Official pricing: https://render.com/pricing and https://render.com/docs/free
4. LangGraph state for each turn is loaded from that DB, so the Perspective Coordinator sees the Context Builder and Knowledge Supplier transcripts, including after a callback.
5. Wire the live UI only after the hub is stable: additive section or a Node proxy (`/api/hub/*`) so the browser does not need a second login. That change requires write access to `ching1314520/typhoon-mun` (or a fork) and must land on a branch that is **not** auto-deployed until reviewed.
6. Model key stays on the hub (or continues to live only on the Node `/api/ai` proxy). Do not put keys in the frontend. The existing teacher Settings key can later be reused server-side if Sam agrees.

`render.yaml` in this folder is a **draft**. Do not apply it until Sam accepts the Free-Postgres 30-day limit (or the $6 plan) and provides a model API key.

## Local run

```bash
cd /workspace/typhoon-mun-agents
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# no MODEL_API_KEY => stub mode (safe, offline)
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

- Health: `GET /health`
- Demo UI: `http://127.0.0.1:8000/`
- With a real key: set `MODEL_API_KEY`, `MODEL_BASE_URL`, `MODEL_NAME` (OpenAI-compatible, including Poe/OpenRouter/x.ai if the base URL matches).

## API (v1)

- `POST /v1/sessions` `{student_name, country}`
- `POST /v1/sessions/{id}/chat` `{agent: context|knowledge|perspective|metacog, message}`
- `POST /v1/sessions/{id}/drafts` `{text}` — stores the student's wording, switches to `perspective`
- `POST /v1/sessions/{id}/callback` — one-click return to Knowledge Supplier
- `POST /v1/sessions/{id}/callback/return` — back to the previous agent
- `GET /v1/sessions/{id}`
- `GET /v1/sessions/{id}/report` — provisional 20% process report
- `GET /v1/sessions/{id}/export.md` — offline MUN speech file

If `HUB_TOKEN` is set, send `X-Hub-Token`.

## Tests

```bash
pip install pytest httpx
pytest -q
```

## Demo workshop (GET `/`)

The home page is a guided four-agent walkthrough: create a session, chat with each agent, see the shared transcript, watch the knowledge turn cap, submit a student-written draft, run role-exchange and callback/return, generate a *provisional* process report, and export the speech as Markdown. It is not the live classroom UI.

## What was deliberately not done

- No Render service, database, or Blueprint was created.
- No push to `ching1314520/typhoon-mun` (no access; `main` auto-deploys).
- No production model key was invented or stored.
- Multimodal cards were not built (already covered by live T-1 360; lowest priority in the brief).
