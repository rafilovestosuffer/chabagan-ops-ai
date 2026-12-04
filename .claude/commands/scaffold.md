---
description: Block 0 for one owner — generate frontend/ or backend/ with the pinned official generators, write the first real files, verify, push to main
argument-hint: "fe | be | ai"
disable-model-invocation: true
---

Scaffold for: $ARGUMENTS. Read `AGENTS.md`, `docs/API_CONTRACT.md` and `docs/DEMO_SCRIPT.md` first (if `/hack-plan` has not filled them yet, scaffold anyway and use only `/api/health`).
Start from the latest `main`: `git pull --rebase --autostash origin main`. The generators are pinned in `setup/scaffold.mjs`; never swap in `@latest`.

## fe (frontend owner)
1. `node setup/scaffold.mjs frontend` with a 10-minute Bash timeout (about 8 minutes on a slow laptop; it is fast if the caches were warmed). It creates `frontend/` with Next.js 16.4.6, Tailwind 4, shadcn/ui (radix, nova preset, button card input textarea badge skeleton sonner dialog tabs), openapi-fetch and openapi-typescript. It also generates `frontend/AGENTS.md`, which points to the Next.js docs for this exact version in `node_modules/next/dist/docs/`: use those docs, not memory.
2. Write the first real files:
   - `next.config.ts`: keep what the generator wrote and add a rewrite from `/api/:path*` to `http://127.0.0.1:8000/api/:path*`. The browser then talks only to port 3000: no CORS, and one port for a phone or tunnel demo.
   - `lib/api.ts`: one `openapi-fetch` client, `createClient<paths>({ baseUrl: "" })`, typed from `lib/api-types.ts` once the backend exists (until then, screens read `frontend/mocks/*.json` through this file only).
   - `app/layout.tsx`: product name, the design tokens chosen for this product (use the frontend-design skill), the sonner `<Toaster />`, Bangla-capable font fallback if the product uses Bangla.
   - `app/page.tsx`: the first hero-flow screen from `docs/DEMO_SCRIPT.md` on mock data, with loading, empty and error states (`screen` skill).
3. Verify: `npx tsc --noEmit`, `npm run lint`, then `npm run dev` and have the `ui-verifier` subagent open http://localhost:3000 at desktop and phone width.
4. Run `/push <issue>` with the commit message `feat(fe): scaffold Next.js app with shadcn/ui`.

## be (backend owner)
1. `node setup/scaffold.mjs backend` (about 1 minute). It creates `backend/` with uv (Python 3.11, `exclude-newer = "14 days"`), FastAPI 0.165.0, pydantic-settings, pytest, ruff, httpx, and empty package folders `app/`, `app/routers/`, `app/ai/`, `tests/`.
2. Write the first real files:
   - `app/config.py`: pydantic-settings `Settings` reading `backend/.env`; every API key optional (default `None`) so the app boots without keys; `cors_origins` default `["http://localhost:3000", "http://127.0.0.1:3000"]`.
   - `app/main.py`: `FastAPI(title=...)`, CORS from settings, `include_router(...)` for each router, `GET /api/health` → `{"ok": true}`. Nothing else in this file.
   - `app/schemas.py`: the pydantic models from `docs/API_CONTRACT.md`, including the shared error shape.
   - `app/routers/<feature>.py`: one `APIRouter(prefix="/api/...")` per feature; every contract endpoint returns its `shared/mock/<endpoint>.json`, validated by its `response_model` (walking skeleton).
   - `tests/test_health.py` and one test per stub endpoint (status 200, response matches the schema).
3. Verify: `uv run pytest -q`, then `uv run uvicorn app.main:app --reload --reload-dir app --port 8000`, `curl http://localhost:8000/api/health`, and check that http://localhost:8000/docs lists every contract endpoint.
4. If `frontend/` exists on `main`, run `node scripts/gen-types.mjs` and commit `shared/openapi.json` + `frontend/lib/api-types.ts`.
5. Run `/push <issue>` with the commit message `feat(be): FastAPI skeleton with contract stubs`.

## ai (AI lead, after the backend skeleton is on `main`)
1. `cd backend && uv add google-genai openai` (the `openai` SDK talks to Groq and OpenRouter through their OpenAI-compatible endpoints; `exclude-newer` keeps versions at least 14 days old).
2. Follow the `ai-feature` skill: `app/ai/client.py` (timeout, capped retries, fallback chain Gemini → Groq → OpenRouter → demo cache, `model` and `cached` set honestly), one prompt file, five eval cases, and `uv run python -m app.ai.smoke` printing one structured result.
3. Run `/push <issue>` with the commit message `feat(ai): model client with fallback chain and demo cache`.
