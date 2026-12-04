---
name: screen
description: The team's pattern for building or changing a hero-flow screen in frontend/ (typed API client from generated types, mock fallback, loading/empty/error states, shadcn/ui, trace panel, browser check). Use for any task that adds or changes a page or component in the Next.js app.
---

# Building a screen (our pattern)

Stay inside `frontend/`. Read `docs/DEMO_SCRIPT.md` to know which hero-flow step this screen serves and what a judge must see on it.

## 1. Types and data
- Types come from `frontend/lib/api-types.ts` (generated from the backend; never edit it, never hand-write a duplicate type). Regenerate with `node scripts/gen-types.mjs` after a backend schema change.
- Call the backend through one typed client in `frontend/lib/api.ts` built on `openapi-fetch` (`createClient<paths>({ baseUrl: "" })`). Requests go to `/api/...` on the same origin; `next.config.ts` rewrites them to the backend. If a streamed (SSE) response arrives buffered through the rewrite, call that one endpoint on `http://127.0.0.1:8000` directly and note it in `DECISION_LOG.md`.
- Call the real backend from the start: in Block 0 the backend serves every contract endpoint as a stub that returns `shared/mock/<endpoint>.json` (walking skeleton), and later swaps in the real logic without changing the shape.
- If the backend is not up yet, copy the mock into `frontend/mocks/` and import it inside `api.ts` only (Next.js does not import files outside `frontend/` without extra config). Switching to the real API is then a one-line change in `api.ts`, never a change in the screen.

## 2. States first
Every hero-flow screen has four designed states before any polish:
- **loading**: skeleton or progress text that says what is happening ("Reading 12 reports…"); stream AI output when possible;
- **empty**: a short sentence and the next action;
- **error**: plain message, a retry button, and nothing technical on screen (details go to the console);
- **success**: the real content.

## 3. Components and look
- shadcn/ui components (`npx shadcn@4.23.0 add <name>`), lucide icons, the design tokens chosen in Block 0 (CSS variables). No new colour values in components.
- Realistic Bangladesh content in mocks and seed (place names, BDT, Bangla where the product uses Bangla). No lorem ipsum.
- AI results show a collapsible **"How the AI decided"** panel from the result's `trace`, `sources`, `model`, `cached` and latency. Keep it one click away, not in the way.
- Mobile width 390 px must work: judges may open the app on a phone.

## 4. Check it in a browser
- Run `npx tsc --noEmit` and `npm run lint` (the Stop hook does this automatically for changed files).
- Ask the `ui-verifier` subagent to walk this screen at 1440 px and 390 px, including the loading, empty and error states. Fix what it reports before saying "done".

## Done when
The hero-flow step works on mock and on the real API, all four states are visible on demand, it passes type check and lint, and `ui-verifier` reports PASS for this step.
