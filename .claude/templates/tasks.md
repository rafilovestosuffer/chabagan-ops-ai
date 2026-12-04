# TASKS — build blocks by role and checkpoint

> `/hack-plan` fills this file; then `node scripts/tasks-to-issues.mjs` turns every row into a GitHub issue on the CP1/CP2/CP3 milestones. From then on the issues are the live task list and this file is the plan snapshot. `/push <issue>` closes an issue when its commit reaches `main`. Judges score "Teamwork & time management" (10 marks) at the table; closed issues, milestones and commits from all four members back it up.
> Status: `todo` / `doing` / `done` / `cut`. Every block has an owner and a "done when" line that can be demoed.

Owners: **AI** = AI/ML lead (leader) · **FE** = frontend · **BE** = backend · **BIZ** = business & communication

## Block 0 — Setup (10:00–13:10, alongside the research)
| # | Owner | Task | Done when | Status |
|---|---|---|---|---|
| 0.1 | AI | Create the GitHub repo from this folder at 10:00 (START_HERE.md), run repo-setup, invite all 3 | all 4 can push to `main`; CI runs | done |
| 0.2 | FE | `/scaffold fe`: Next.js + shadcn/ui, `/api` rewrite, typed client, layout shell, first screen on mock JSON | `npm run dev` shows the shell; pushed to `main` | |
| 0.3 | BE | `/scaffold be`: FastAPI skeleton, `/api/health`, every contract endpoint as a stub returning `shared/mock` | `/docs` lists every contract endpoint; tests pass; pushed to `main` | |
| 0.4 | AI | `/scaffold ai`: model client with fallback chain, timeout, demo cache, one working call | `uv run python -m app.ai.smoke` prints a structured result; pushed to `main` | |
| 0.5 | BIZ | `docs/PROBLEM.md` checked word for word, README top section, real local stats with sources, CP1 card draft | pushed to `main` | |

## Block 1 — Vertical slice (13:10–15:30) → Checkpoint 1 at 16:00
| # | Owner | Task | Done when | Status |
|---|---|---|---|---|
| 1.1 | FE | Hero-flow screens on mock JSON | click through all 5 steps | |
| 1.2 | BE | Real endpoints for steps 1–3 (DB/seed) | FE switched from mock to API | |
| 1.3 | AI | AI step working on 3 real examples | output matches the contract schema | |
| 1.4 | ALL | Integration at 14:30: hero flow end to end once | screen-recorded 30 s clip | |

## Block 2 — Core (16:00–21:30) → Checkpoint 2 at 22:00
| # | Owner | Task | Done when | Status |
|---|---|---|---|---|
| 2.1 | | | | |

## Block 3 — Complete + polish (22:00–02:00)
| # | Owner | Task | Done when | Status |
|---|---|---|---|---|
| 3.1 | | | | |

## Block 4 — Harden (02:00–06:30) — no new features after 02:00
| # | Owner | Task | Done when | Status |
|---|---|---|---|---|
| 4.1 | ALL | Loading / empty / error states on every screen | judge can't break the hero flow | |
| 4.2 | AI | Demo cache + fallback tested with Wi-Fi off | hero flow works offline | |
| 4.3 | BIZ | Backup demo video (60–90 s), README, slides (≤3) | files in `docs/` | |
| 4.4 | ALL | `/explain-my-part` study sheet read by each owner | each can answer 5 judge questions | |

## Block 5 — Freeze (06:30–08:00)
| # | Owner | Task | Done when | Status |
|---|---|---|---|---|
| 5.1 | AI | Tag `freeze` on `main` at 07:55, push, verify the repo opens for judges | tag visible on GitHub; demo laptop runs that commit | |
| 5.2 | ALL | Two full rehearsals of the CP3 walkthrough on the demo laptop | under time, no crash | |

## Briefs
One brief per task row, headed `### <id> <title>`. `scripts/tasks-to-issues.mjs` copies each brief into its GitHub issue, and `/next` builds the task from the issue alone, so a brief must be complete: goal, files, contract, steps, done when, how to verify, what the owner must be able to explain.

### 0.1 Create the repo
- **Goal:** the GitHub repo exists, all four can push to `main`, CI runs on every push.
- **Build:** the leader follows `START_HERE.md` (10:00 block).
- **Done when:** each member has cloned the repo and accepted the invite; CI ran on the first push. Close this issue then.

### 0.2 Frontend scaffold
- **Goal:** a running Next.js app shell that every hero-flow screen plugs into.
- **Files:** `frontend/` only.
- **Contract:** none yet; the first screen reads mock JSON (copy what it needs from `shared/mock/` into `frontend/mocks/`).
- **Build:** run `/scaffold fe` (it runs `setup/scaffold.mjs frontend`, then writes the `/api` rewrite, the typed client `lib/api.ts`, the layout and the first screen).
- **Done when:** `npm run dev` shows the shell at http://localhost:3000 at desktop and phone width; `npm run lint`, `npx tsc --noEmit` and `npm run build` pass; pushed to `main`.
- **Verify:** `ui-verifier` subagent on http://localhost:3000.
- **Explain:** why the browser only talks to port 3000 (the `/api` rewrite in `next.config.ts`); where the API types come from (generated from the backend, never hand-written).

### 0.3 Backend scaffold
- **Goal:** a FastAPI backend that boots without keys and serves every contract endpoint as a stub, so the frontend can switch from mock files to the API at any time.
- **Files:** `backend/` except `backend/app/ai/`; generated `shared/openapi.json` and `frontend/lib/api-types.ts`.
- **Contract:** every endpoint in `docs/API_CONTRACT.md` (before `/hack-plan` fills it, only `GET /api/health`).
- **Build:** run `/scaffold be`.
- **Done when:** `curl http://localhost:8000/api/health` returns `{"ok": true}`; http://localhost:8000/docs lists every contract endpoint, each returning its `shared/mock` file; `uv run pytest -q` passes; pushed to `main`.
- **Verify:** the curl above and the `/docs` page.
- **Explain:** how a request flows (router → pydantic `response_model` → JSON); why the app boots without API keys.

### 0.4 AI client
- **Goal:** one model call that always answers: Gemini, then Groq, then OpenRouter, then the demo cache.
- **Files:** `backend/app/ai/`; `backend/pyproject.toml` and `uv.lock` for the two SDKs.
- **Waits for:** 0.3 pushed to `main` (issue closed). Until then `/next` takes another issue.
- **Build:** run `/scaffold ai` (`ai-feature` skill).
- **Done when:** `uv run python -m app.ai.smoke` prints a structured result with `model` and `cached`, both with keys and with no keys (demo cache); pushed to `main`.
- **Verify:** run the smoke command twice, once with the keys removed from the environment.
- **Explain:** the fallback order and why; how the demo cache is keyed and when it is used.

### 0.5 Problem check and README top
- **Goal:** the team builds exactly what the statement asks, and a judge opening the repo understands the product in 30 seconds.
- **Files:** `docs/PROBLEM.md`, `README.md` (top section and "Problem"), `docs/checkpoints/CP1.md` (draft from `docs/checkpoints/_TEMPLATE.md`).
- **Build:** compare `docs/PROBLEM.md` word for word with the official statement and list every requirement and constraint; fill the README title line, the "Judges start here" box and "Problem" with 3–5 local facts, each with a source link (BBS, government, WHO, World Bank, major newspapers); draft the CP1 card.
- **Done when:** every fact has a working source link; pushed to `main`.
- **Explain:** the problem in two sentences and who it is for; where each number comes from.
