# AGENTS.md — shared rules for every coding agent on this team

Read by Claude Code (via `CLAUDE.md` → `@AGENTS.md`). Keep under 150 lines.
Event: AI Builders Hackathon 2026 finale. Code freeze 09:00 on 5 Dec, no feature freeze before it (Rafi, 4 Dec 23:40). Judges score at 16:00, 22:00 and the final review, and may ask any member to explain their own code. Rules, timeline and scoring: `docs/RULES.md`. The problem statement (`docs/PROBLEM.md`) overrides any default below.

## Product context
- Problem: `docs/PROBLEM.md` (official statement; requirements R1–R17 and scenarios A–R are defined there). How we chose and planned: `docs/planning/`.
- One-sentence product: an AI incident commander for a service mesh that measures user harm against the SLO, attributes the failure to a specific change with evidence, and runs only the recovery steps a coded safety chain and a named human allow.
- Hero flow (the demo): `docs/DEMO_SCRIPT.md`. Build plan: `docs/planning/FINAL_PLAN.md`; tasks were GitHub issues.
- API contract (source of truth): `docs/API_CONTRACT.md`.

## Stack and commands
- Block 0: each owner runs `/scaffold fe|be|ai`. Generators and versions are pinned in `setup/scaffold.mjs`; never `@latest`. `frontend/.npmrc` and `backend/pyproject.toml` (`exclude-newer`) keep later installs at versions at least 14 days old.
- `frontend/` — Next.js 16 (App Router, TypeScript), Tailwind 4, shadcn/ui. Run: `cd frontend && npm install && npm run dev` (port 3000). Check: `npm run lint && npx tsc --noEmit`. Version-matched Next.js docs: `frontend/node_modules/next/dist/docs/` (see `frontend/AGENTS.md`).
- `backend/` — FastAPI, Python 3.11+, pydantic v2, managed with uv. Run: `cd backend && uv sync && uv run uvicorn app.main:app --reload --reload-dir app --port 8000`. Check: `uv run pytest -q`. On Windows set `PYTHONUTF8=1`. **Code style: follow `backend/CODING_STYLE.md` for every backend file** (layers, file header with STEP flow, sections, verb_noun functions with docstrings, audited state changes).
- All API routes live under `/api/...`. The browser only talks to port 3000: `frontend/next.config.ts` rewrites `/api/:path*` to the backend on 127.0.0.1:8000 (no CORS problems, one port for phone or tunnel demos). For the final demo run `npm run build && npm run start`, not `next dev`.
- `backend/app/ai/` — all AI code (LLM client, prompts, pipelines, evaluation).
- `shared/mock/` — mock JSON for every endpoint. In Block 0 the backend serves every contract endpoint as a stub returning these (walking skeleton); real logic replaces the stub without changing the shape.
- `frontend/lib/api-types.ts` — GENERATED from the backend schemas by `node scripts/gen-types.mjs` (also writes `shared/openapi.json`). Never edit it by hand, never hand-write a duplicate type. The frontend calls the API through one typed `openapi-fetch` client in `frontend/lib/api.ts`.
- Secrets: `.env` files only (git-ignored). `.env.example` lists names, never values.

## Ownership (do not edit another owner's area; ask in chat instead)
| Area | Owner |
|---|---|
| `frontend/` | FE |
| `backend/app/` except `ai/` | BE |
| `backend/app/ai/`, `docs/API_CONTRACT.md`, `AGENTS.md` | AI lead (team leader) |
| `docs/`, `README.md` (pitch, README text, checkpoint cards) | BIZ |
| `package.json`, lockfiles, `pyproject.toml`, `uv.lock` | the owner of that folder only |
Generated files (`frontend/lib/api-types.ts`, `shared/openapi.json`) travel with the schema change that produced them. Contract changes: leader approves; update `docs/API_CONTRACT.md` + `backend/app/schemas.py`, run `node scripts/gen-types.mjs`, and commit the regenerated types in the same commit. CI job `contract` fails if they drift.
The leader may fix integration bugs in any area (commit `fix(<area>): ...`) and tells the owner in chat, so the owner can still explain that code.

## Git: everyone pushes straight to `main`
- One branch: `main`. No pull requests, no feature branches. Folder ownership is what keeps four people's pushes from colliding. `main` must always run the hero flow.
- Send work with `/push [issue]` as soon as one step works: it stages only your task's files, runs the quick checks for your folder, commits, `git pull --rebase --autostash origin main`, then `git push origin HEAD:main` (the same command works in a worktree). A commit with `Closes #<issue>` closes the issue when it reaches `main`.
- Push every 20–40 minutes of work with conventional messages (`feat(fe): ...`, `fix(be): ...`, `docs: ...`). Each human commits from their own GitHub account. Keep the agent's co-author trailer: it is the honest record.
- `git pull --rebase` only replays your own unpushed commits. Never force-push, never `reset --hard`, never rewrite pushed history. To undo a pushed commit: `git revert <hash>` and push.
- CI runs on every push to `main` as an alarm, not a gate. `/next` reads the latest result first; the owner of a red job fixes it before their next task. If your push breaks the hero flow and you cannot fix it in 15 minutes, revert it.
- Contract: `backend/app/schemas.py` implements exactly what `docs/API_CONTRACT.md` says. To change the contract, post it in chat; the leader approves and updates `API_CONTRACT.md`, then the schema change and the regenerated types go in one commit. Only the leader edits `backend/app/ai/reasoning.py`, `AGENTS.md` and `.github/`.
- Tags: `cp1`, `cp2` on `main` before each checkpoint visit, `freeze` at 08:55. The final demo runs from `freeze`.
- Never commit `.env`, keys, tokens, `node_modules/`, `.venv/`, large data files. The pre-commit hook blocks keys and `.env` files: run `git config core.hooksPath .githooks` once after cloning.

## Verification (automatic, do not disable)
- Claude Code runs `.claude/hooks/stop-check.mjs` before the agent may finish: type check for changed frontend files; real-bug lint and `import app.main` for changed backend files (lint and tests run in `/push`; the production build in CI and `/sync`). If it blocks, fix the errors in your own area. `SKIP_CHECKS=1` only if the check itself is broken, and tell the leader.
- Claude Code also blocks `git commit` when a key or `.env` file would be committed (`.claude/hooks/guard-secrets.mjs`).
- Outside Claude Code: run your folder's check command before every commit; the git pre-commit hook still guards secrets.
- Subagents (`.claude/agents/`): `reviewer` on the commits since the last sync (inside `/sync`) and before checkpoints; `silent-failure-hunter` before CP2 and CP3 and after any `reasoning.py` change; `ui-verifier` after UI changes. Skills (`.claude/skills/`): `ai-feature`, `screen`.

## How to work (agents)
1. Plan before coding: restate the task, list files you will touch, then implement. Stay inside the owner's area.
2. Build the smallest thing that makes the next demo step true. No auth/signup, settings pages, admin panels or extra languages unless `docs/PROBLEM.md` requires them. Use a seeded demo user.
3. After every change, run the check command for that folder. For UI changes, open the page in a browser tool (the `playwright` server from `.mcp.json`, or Chrome) at desktop and mobile width and look at the screenshot before saying "done".
4. Write code the owner can explain in two minutes: plain names, small functions, a 2-line docstring at the top of each module saying what it does. No clever one-liners, no dead code, no unused dependencies.
5. If a fix fails twice, stop, summarise what you tried, and ask the human.

## UI rules
- shadcn/ui components only (install via `npx shadcn@4.23.0 add <name>`); one icon set (lucide); design tokens in CSS variables (colors, radius, font) chosen once in Block 0. No lorem ipsum anywhere.
- Every screen in the hero flow has loading, empty and error states. Show progress text for anything slower than 1 s; stream AI output where possible.
- Data on screen looks real and local (Bangladesh place names, BDT, Bangla text where the product uses Bangla).
- Avoid generated-page tells: no random gradient hero with a big number, no decorative 01/02/03 numbering, no all-caps labels everywhere.

## AI rules (backend/app/ai)
These defaults cover LLM calls. If the problem needs another kind of model (vision, speech, tabular ML, forecasting, a given dataset or API), keep the same principles: one module for model calls, timeouts, an honest fallback or cached result, a validated output schema, a visible trace, and an eval with measured numbers.
- All model calls go through one module (`backend/app/ai/reasoning.py`) with: a per-model timeout, a budget for the whole chain, a breaker that rests a model after a quota error or timeout (`breaker.py`), a provider fallback chain **Gemini (OpenAI-compatible endpoint) → Groq → rules draft**, and a `model` field saying who answered. When every provider fails, the incident goes to a human with the error shown; nothing is presented as a model answer.
- Gemini free tier: develop on a Flash-Lite model, use the stronger Flash model for the demo path, and keep one unused API key for the demo. Free-tier prompts may be used by Google, so send only synthetic or open data, never real personal data.
- Gemini daily quotas reset at midnight Pacific (14:00 Dhaka). The demo path uses its own untouched project/key.
- If the product needs retrieval, hand-build it (embed chunks once with a Gemini embedding model, store vectors locally, rank by cosine, cite page numbers) so the owner can explain it; no managed black box unless ours fails by CP1.
- Structured output only: define a pydantic schema for every AI result and validate it. Include `confidence` and `sources` where they make sense, plus `trace` (steps with `name`, `detail`, `ms`) that the UI shows in a "How the AI decided" panel.
- API keys are read when a call is made, never at import time: the backend must boot with no keys (CI checks `import app.main`). Tests never call a live model; they use the demo cache or a fake client.
- The AI sits in the core flow, not in a side chatbot. The user can see why (sources, steps) and can correct or approve the result.
- Keep prompts in `backend/app/ai/prompts/` as files, not inline strings. Keep a small hand-checked test set in `backend/app/ai/eval/` and a script that prints accuracy and latency; judges will ask "how accurate is it?".
- Never present medical, legal or financial output as final advice; show uncertainty.

## Commands (`.claude/commands/`) and saved workflows (`.claude/workflows/`)
Everyone: `/next` (every task: next issue → build → verify → `/push`) · `/push [issue]` (send work to `main`) · `/research <lane>` (10:20, once your scaffold is pushed) · `/explain-my-part <AI|FE|BE|BIZ>` (before CP2 and CP3).
Leader: `/hack-understand` (10:00; `/kickoff` if workflows fail) · `/hack-research` · `/hack-solutions` · `/hack-plan` (about 12:40) · `/sync` (every ~2 h) · `/hack-verify` (before each checkpoint) · `/checkpoint 1|2|3` · `/demo-check` (before the 09:00 freeze). When and how: `docs/planning/SOLVE.md`.
