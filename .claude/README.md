# Agentic workflow: how this team built with Claude Code

Four people built CHA-BAGAN OPS AI in 22 hours, each with a Claude Code agent. This folder holds the agent setup: rules,
commands, subagents, skills, multi-agent workflows and hooks. Claude Code loads it when it opens the repo; nothing in
it runs in the product.

The rules every agent follows are in [`../AGENTS.md`](../AGENTS.md), loaded through [`../CLAUDE.md`](../CLAUDE.md).
Shared state between sessions is in [`../HANDOFF.md`](../HANDOFF.md) (current state) and
[`../DECISION_LOG.md`](../DECISION_LOG.md) (decisions with reasons, append only).

## Layout

```
.claude/
├── settings.json        permissions (pre-approved npm / uv / git / gh commands, denied force-push, reset --hard, .env reads), hooks, env
├── launch.json          dev servers for the desktop app's preview: backend :8000, frontend :3000, production build :3101
├── commands/            slash commands typed by a person (/next, /push, /sync, ...)
├── agents/              subagents with a narrow job and limited tools (reviewer, silent-failure-hunter, ui-verifier)
├── skills/              coding patterns the agent loads by itself when a task matches (ai-feature, screen)
├── workflows/           multi-agent workflow scripts (hack-understand, hack-research, hack-solutions, hack-verify)
├── hooks/               scripts Claude Code runs on events (clock, stop-check, guard-secrets)
└── templates/           starting files the commands copy (PRD, tasks, FAQ, checkpoint card, research lane)
```

Related files outside this folder: [`../.mcp.json`](../.mcp.json) (Playwright browser server for UI checks),
[`../.githooks/pre-commit`](../.githooks/pre-commit) (the secret guard for commits made outside Claude Code),
[`../.github/workflows/ci.yml`](../.github/workflows/ci.yml) (frontend, backend and contract jobs on every push),
[`../.worktreeinclude`](../.worktreeinclude) (copies local `.env` files into agent worktrees),
[`../setup/`](../setup/) (laptop check, pinned scaffold, GitHub repo setup) and
[`../scripts/tasks-to-issues.mjs`](../scripts/tasks-to-issues.mjs) (task table → GitHub issues).

## Commands (`commands/`)

| Command | Who | When | What it does |
|---|---|---|---|
| `/next [issue]` | everyone | every task | Takes the next GitHub issue (its body is the full brief), builds it inside the owner's folder, verifies it, sends it with `/push`. |
| `/push [issue]` | everyone | each working step | Stages only the task's files, runs the folder's checks, commits, `pull --rebase`, pushes to `main`; `Closes #issue`. |
| `/scaffold fe\|be\|ai` | each owner | Block 0 | Generates `frontend/` or `backend/` with the pinned generators in `setup/scaffold.mjs`, writes the first real files. |
| `/kickoff` | leader | 10:00 | One-session decode of the statement (fallback when the `hack-understand` workflow cannot run). |
| `/research A\|B\|C\|D` | everyone | 10:20 | Researches one lane of the problem, every row with a source, from `templates/research-lane.md`. |
| `/hack-plan` | leader | after the solution is chosen | Demo script, PRD, API contract, mock data, task briefs and GitHub issues. |
| `/sync` | leader | every ~2 h | CI status, review of what landed (with the `reviewer` subagent), hero flow on `main`, `HANDOFF.md` update. |
| `/checkpoint 1\|2\|3` | leader / BIZ | 30 min before judging | Checkpoint card from git log and the running app (`templates/checkpoint-card.md` → `docs/checkpoints/`). |
| `/demo-check` | leader | before the code freeze | Walks the demo script, tests fallbacks, offline mode and reset. |
| `/explain-my-part AI\|FE\|BE\|BIZ` | everyone | before CP2 and CP3 | Study sheet so each member can explain their own code to the judges. |

## Subagents (`agents/`)

| Agent | Tools | Used for |
|---|---|---|
| `reviewer` | read-only + Bash | Commits since the last sync: demo-breaking bugs, contract drift, ownership violations, secrets, missing UI states. |
| `silent-failure-hunter` | read-only + Bash | Swallowed errors and fallbacks that hide failure in the backend, the AI fallback chain and the frontend data layer. |
| `ui-verifier` | browser | Walks the hero flow at desktop and phone width: console errors, loading/empty/error states, layout breaks. |

## Skills (`skills/`)

| Skill | Loaded when |
|---|---|
| `ai-feature` | A task touches `backend/app/ai/` or adds an endpoint that calls a model: schema, prompt file, client with fallback, eval cases, route, generated types, trace for the UI. |
| `screen` | A task adds or changes a page or component in `frontend/`: typed client, loading/empty/error states, shadcn/ui, trace panel, browser check. |

## Multi-agent workflows (`workflows/`)

| Workflow | Output | What the agents do |
|---|---|---|
| `hack-understand` | `docs/KICKOFF.md` | Parallel readers decode requirements, stakeholders, hidden constraints and questions for the organizers. |
| `hack-research` | `docs/research/ai-<mode>.md` | Plans questions, searches, verifies every row against its source, fills gaps. |
| `hack-solutions` | `docs/SOLUTION.md` | Generates concepts from several angles, scores them with independent judges, red-teams the top ones. |
| `hack-verify` | report | Checks the running app the way judges will: hero flow, break-it tests, AI quality, requirement coverage, rubric score. Never edits code. |

During the event the statement was decoded and cross-checked by agents too: five ledger agents listed every obligation in
the 45-page statement against the plan (`docs/research/ledger-S1..S5.md`, `docs/research/plan-crosscheck.md`).

## Hooks (`hooks/`, wired in `settings.json`)

| Hook | Event | What it does |
|---|---|---|
| `clock.mjs` | UserPromptSubmit | Adds the Dhaka time and the next deadline to every prompt, so every agent plans to the clock. |
| `stop-check.mjs` | Stop | Before an agent may say "done": type check for changed frontend files; real-bug lint and `import app.main` for changed backend files. |
| `guard-secrets.mjs` | PreToolUse (Bash) | Blocks a `git commit` that would add an API key or a `.env` file. The same script runs as the git pre-commit hook. |

## Guarantees this setup gives

- An agent cannot finish with a broken type check or a backend that does not boot (`stop-check`).
- Keys and `.env` files cannot be committed, inside or outside Claude Code (`guard-secrets`, `.githooks/pre-commit`).
- Force-push, `reset --hard` and `--no-verify` are denied in `settings.json`; everyone pushes to `main`, folder ownership keeps pushes apart.
- The frontend's API types are generated from the backend schemas and CI fails if they drift (`scripts/gen-types.mjs --check`).
- Numbers in docs come from scripts that were run (`docs/EVAL.md`, `docs/EVIDENCE.md`), never typed by hand.
