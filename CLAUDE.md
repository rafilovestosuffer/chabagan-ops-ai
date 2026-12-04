@AGENTS.md

## Live team state
@HANDOFF.md

## Where to look first
- Rules and scoring: `docs/RULES.md`. The problem and what we promised: `docs/PROBLEM.md`, `docs/DEMO_SCRIPT.md`; the plan we built from: `docs/planning/FINAL_PLAN.md`.
- The contract: `backend/app/schemas.py` (source) → `shared/openapi.json` → `frontend/lib/api-types.ts` (generated). Endpoint list: `docs/API_CONTRACT.md`.
- Backend code style (read before writing any backend Python): `backend/CODING_STYLE.md`.
- Tasks: GitHub issues (`gh issue list`). Decisions: `DECISION_LOG.md`. Docs index: `docs/README.md`. Agent kit: `.claude/README.md`.
- Library docs, not memory (these APIs changed in 2025–2026): Next.js docs for the installed version are in `frontend/node_modules/next/dist/docs/` (see `frontend/AGENTS.md`); for Tailwind, shadcn/ui, FastAPI, pydantic, uv and Gemini fetch the official docs (those sites are pre-approved).

## Claude Code notes (team)
- Do not create `CLAUDE.local.md` in this repo. Put personal preferences in `~/.claude/CLAUDE.md` instead.
- Claude Pro users: run `/model sonnet` (or `/model opusplan`) at the start of each session to make the 5-hour limit last; `/clear` between tasks.
- Check limits with `/usage` (or `/status`). If `ANTHROPIC_API_KEY` is set in your shell, Claude Code bills the API instead of your plan: unset it.
- Plan mode (Shift+Tab) only for big work outside `/next` (`/next` plans by itself and would stall in plan mode). Never type `/plan`: that is Claude Code's built-in plan mode; our planning command is `/hack-plan` (leader only).
- Edits are auto-accepted in this repo and common npm / uv / git / gh commands are pre-approved (`.claude/settings.json`). Everyone pushes straight to `main` (no pull requests); force-push, hard reset and `--no-verify` are blocked.

## How work flows during the event
- Teammates run `/next` for every task: it takes their next GitHub issue (the issue body is the full brief), builds it, verifies it and pushes it to `main` with `/push`, which closes the issue.
- The leader's session orchestrates: `/hack-plan` writes the briefs and creates the issues; `/sync` reviews what landed since the last sync, checks that `main` runs, and fixes integration bugs (`fix(...)` commits); `/sync` and `/checkpoint` keep `HANDOFF.md` and the task status current with direct commits.
- A hook adds a `Clock:` line with the Dhaka time and the next deadline to every prompt. Plan the work to fit it. There is no feature freeze: features and fixes continue until the code freeze at 09:00 on 5 Dec (Rafi, 4 Dec 23:40; replaces the old 02:00 feature freeze and 08:00 freeze).

## Working mode for this repo during the event (takes priority over personal defaults)
- Work through a whole task autonomously: implement, run the checks and the app yourself, fix, then report what you verified. Do not stop to ask the human to run commands and paste output.
- Stay inside the task's files and the owner's folder. No refactors, renames or "improvements" outside the task.
- Never invent numbers: accuracy, latency or user counts come from a script we ran (`docs/EVAL.md`), or they stay as a visible placeholder.
- `HANDOFF.md` is the live team state (the leader updates it at each sync and checkpoint). `DECISION_LOG.md` records decisions with reasons (append only).
- Rule questions (timeline, scoring, what is allowed): `docs/RULES.md`, taken from the official rulebook. The problem statement overrides it where they differ.
