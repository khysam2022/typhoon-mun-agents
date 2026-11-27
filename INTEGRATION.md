# Wiring the live typhoon-mun UI later

Do this only after GitHub access to `ching1314520/typhoon-mun` (or a fork) is available, and only on a branch that will not auto-deploy to production until reviewed.

Suggested additive change (do not rewrite the current T-1–T-9 flow on day one):

1. Keep T-1 (country + 360 + vocab) exactly as it is.
2. Add a "Four-agent workshop" block on the Student page, or a feature flag in Settings.
3. Preferred path: the existing Node `server.js` proxies to this hub (`/api/hub/*`) using `HUB_URL` + `HUB_TOKEN` env vars on the Node service. The browser keeps using the existing login cookie/token. Do not copy the model API key into the browser; the live app already proxies AI via `/api/ai`.
4. Map:
   - After T-1 country assignment, `POST /v1/sessions` with the student name and country.
   - Context Builder chat → `agent=context`
   - Knowledge Supplier chat → `agent=knowledge` (show `knowledge_turns_used / limit`)
   - Student types their own draft (do not call T-2 auto-generate for this path) → `POST /drafts`
   - Perspective chat → `agent=perspective`
   - A single "Ask the Knowledge agent" button → `POST /callback`, then `/callback/return`
   - Teacher "process report" → `GET /report`; "Download speech" → `GET /export.md`
5. Leave current T-2/T-4/T-6/T-9 available in parallel until the new path is accepted, so the live class is not broken.

CORS is already set for `https://typhoon-mun.onrender.com` if a later iteration calls the hub from the browser. A Node proxy is still the better default.
