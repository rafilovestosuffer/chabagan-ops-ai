# DECISION LOG (append only)

Decisions that shape the build, with the reason. Newest at the bottom. Never edit an old entry; add a new one that supersedes it.
Format: date + time (Asia/Dhaka) — decision · why · rejected alternatives · status (provisional / locked / superseded).

## 2026-12-02/03 (before the event) — Team setup decisions
- **Stack:** Next.js (App Router, TypeScript, Tailwind, shadcn/ui) in `frontend/`, FastAPI (Python, uv, pydantic v2) in `backend/`, all AI code in `backend/app/ai/`. Why: matches each member's skills; one language for backend and AI. Rejected: Next.js API routes only; Django.
- **AI layer:** one client module with a fallback chain Gemini → Groq → OpenRouter free model → demo cache; structured output validated by pydantic; prompts as files; hand-built retrieval. Why: every part can be explained to judges and the demo survives a provider outage. Rejected: agent frameworks (LangGraph, CrewAI), Vercel AI SDK.
- **Contract:** pydantic models are the single source; TypeScript types are generated (`scripts/gen-types.mjs`, openapi-typescript 7.13.0) and checked in CI. Why: no field-name drift between frontend and backend.
- **Git:** protected `main`, one branch and PR per task, merge commits only, CI required, tags `cp1` / `cp2` / `freeze`. Why: keeps `main` demoable and every member's commits visible (rule 6.3).
- **Agent tooling:** shared rules in `AGENTS.md`; Claude Code commands, subagents, skills and two hooks in `.claude/`. We did not install the large community setup everything-claude-code; two of its agent files were adapted with credit (README Attribution). Why: small enough for every member to read and explain.
- **Process files only before 10:00:** this repo held no application code before the problem was revealed (rulebook 6.2).
- Status: locked for the event unless the problem statement forces a change (then add an entry).

## 2026-12-03 (before the event) — Claude Code only, kept small
- **Decision:** the whole team works in Claude Code. The repo pre-approves common npm / uv / git / gh commands, auto-accepts edits, blocks pushes to `main`, force-push, hard reset and `--no-verify`; enables the `frontend-design`, `typescript-lsp` and `pyright-lsp` plugins; pins the Playwright MCP server (0.0.85) for the `ui-verifier` subagent. Block 0 uses `/scaffold`, which runs only official generators with versions at least 14 days old (`setup/scaffold.mjs`). The Stop hook checks only "compiles and starts" (about 10 s); lint and tests run in `/pr` and CI.
- **Why:** fewer prompts and fewer moving parts for teammates with little agent experience; pinned versions avoid broken fresh releases on event day.
- **Rejected:** pointer files for Antigravity/Codex, CODEOWNERS, worktree setup, the context7 plugin (needs a per-person account), lint and tests inside the Stop hook (25–40 s per turn on a 2-core laptop).
- **Status:** locked for the event.

## 2026-12-03 (before the event) — Leader orchestrates, teammates run `/next`
- **Decision:** the leader's Claude plans and writes a complete brief per task (`docs/TASKS.md` `## Briefs` → GitHub issue body); each teammate's Claude runs `/next` (next issue → branch from `origin/main` → build → verify → `/pr` → merge when CI is green). `/pr` no longer asks for confirmation; PRs touching leader-only files wait for the leader. The leader may fix integration bugs in any area on `fix/` branches and tells the owner. The leader runs two sessions: Lead (main checkout) and Builder (desktop-app worktree; `.worktreeinclude` copies `backend/.env` and `frontend/.env.local`). A `UserPromptSubmit` hook adds the Dhaka time and next deadline to every prompt. `CLAUDE_CONTINUITY=off` in the project settings, because `/sync` and `/checkpoint` keep `HANDOFF.md` current through docs PRs.
- **Why:** one person's Claude cannot write everyone's code without hurting the teamwork marks and each member's ability to explain their code; precise briefs plus one command give the same quality with every member's own commits.
- **Rejected:** the leader's Claude committing all code; teammates prompting Claude by hand per task; GitHub auto-merge (needs a repo setting that may be unavailable); the continuity Stop nudge during the event (it would edit `HANDOFF.md` on feature branches).
- **Supersedes:** the "worktree setup" rejection in the entry above, for the leader's Builder session only.
- **Status:** locked for the event.

## 2026-12-03 (before the event) — Solution first: the solve flow, models and saved workflows
- **Decision:** the day follows `docs/SOLVE.md`: understand (10:00) → four research lanes plus AI research (10:20) → problem brief (11:15) → paper ideas, solution panel and choice (11:40) → technical shaping and `/plan` (12:40) → build in tested slices (13:10). Times and checks are defaults with change triggers, not hard rules. Four saved workflows in `.claude/workflows/`: `hack-understand`, `hack-research`, `hack-solutions`, `hack-verify`. Fable 5.2 at high for the thinking window (10:00–13:10), max for one prompt at the solution choice; Opus 5.5 for building (medium routine, high for the AI pipeline, xhigh when stuck); Sonnet 5.5 for reading inside workflows. Session-wide ultracode stays off; the saved workflows and the `ultracode` keyword give multi-agent work where it pays. `CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS=6` in project settings; WebSearch, WebFetch and the four workflows pre-approved.
- **Why:** 75 of 85 marks are for the product; the leader asked to put problem understanding and the solution first. Facts behind the model and effort choices come from Claude Code docs and Anthropic pages gathered by the 3 Dec research workflow (run `wf_602b2e7f-88f`); benchmark comparisons from Artificial Analysis are marked as not official.
- **Rejected:** session-wide ultracode (every request becomes a workflow; slow between team discussions, burns limits); Fable for building (writing and coding gain does not justify the cost); workflows that write app code (owners must explain their code); a fixed "no reopening after 10:45" rule (replaced by change triggers).
- **Status:** locked for the event; times move with the statement.

## 2026-12-03 05:40 (before the event) — Research lanes in their own window; `/plan` renamed
- **Decision:** our planning command is `/hack-plan` (Claude Code's built-in `/plan` enters plan mode). Teammates research with `/research <lane>` in a separate window started with `claude --worktree research`, and push their lane file to `research/<lane>`; the leader's Claude saves the statement, runs `/hack-understand` and merges PROBLEM.md and KICKOFF.md to `main` by about 10:20.
- **Why:** the setup-map research showed that two Claude windows in one folder interfere: `/next` could sweep research files into a feature branch, and the Stop hook in the research window would check the build window's half-written code.
- **Rejected:** research in claude.ai pasted into chat (loses sources, shares the Pro limit anyway); `SKIP_CHECKS=1` in the research window (still shares the working tree).
- **Status:** locked; untested until the real repo exists.

## 2026-12-03 13:30 (before the event) — Straight to `main`: no pull requests, CI as an alarm
- **Decision:** everyone commits and pushes straight to `main` with the new `/push` command (stage only your own files → quick checks for your folder → commit with `Closes #<issue>` → `git pull --rebase --autostash origin main` → `git push origin HEAD:main`). No feature branches, no pull requests, no required CI, no reviewer run per task, no leader merge queue. GitHub issues stay as the task queue (closed by the commit). CI runs on every push as an alarm: `/next` reads the latest result first and the owner of a red job fixes it before the next task. Review moves to `/sync` every ~2 h (`reviewer` and `fastapi-reviewer` on the commits since the last sync, a production build, `ui-verifier`) and to the checkpoint checks. Teammates research in the same window once their scaffold is pushed (no research worktrees, no `research/<lane>` branches). The GitHub ruleset only blocks force-push and deletion of `main`. `/pr` and the PR template are removed.
- **Why:** rulebook 6.3 asks only for a dedicated repo created at the start and meaningful commits. Teamwork and Time Management (10 of 85) is judged at the table (the organizer told the leader on 3 Dec that teamwork means the on-site team work); 75 of 85 is the product. The PR path added a reviewer run, a CI wait and the leader's merge queue to every task, and it was the least tested part of the kit (never run end to end on GitHub). Folder ownership already keeps pushes apart.
- **Evidence:** local simulation on 3 Dec with a bare remote (scratch folder, not kept): two clones pushing at once (the second was rejected, then `pull --rebase --autostash` and push worked, and an uncommitted edit survived the autostash); the leader's worktree pushed with `HEAD:main` while behind; a conflict in another owner's file stopped the pull and `git rebase --abort` restored the clean state.
- **Rejected:** pull requests only for contract files (a merge queue again); task status as checkboxes in `docs/TASKS.md` (four people editing one file causes conflicts; issues close themselves from commits).
- **Supersedes:** the "Git" bullet of the 2026-12-02/03 setup entry; in the "Leader orchestrates" entry, `/pr` with merge on green CI and PRs waiting for the leader; in the 05:40 entry, the research worktree window and the `research/<lane>` branches.
- **Status:** locked for the event.

## 2026-12-03 14:50 (before the event) — Cleanup: one source per fact, problem-neutral defaults
- **Decision:** moved everything not used on the day out of the project to `C:\Users\Rafi\Desktop\hack-prep-archive-2026-12-03\`: the whole `_prep/` folder (research notes, two research reports, the old playbook, the prep-phase CLAUDE/HANDOFF/DECISION_LOG copies, the old kit README, the Q&A prep sheet), `/judge` and the `fastapi-reviewer` subagent. Added `docs/RULES.md` (timeline, scoring, rules, quoted from the official rulebook) as the one place for rule questions. The Q&A answering rules moved into `docs/FAQ.md`. `HANDOFF.md` rewritten as current state only. In `AGENTS.md`, the problem statement overrides every default, and the AI rules now say how to apply them when the model is not an LLM; retrieval applies only if the product needs it.
- **Why:** the leader asked for a clean folder with no stale or duplicate material, so agents do not act on outdated rules (the old playbook and handoff still described pull requests). The problem is unknown until 10:00, so defaults must not assume an LLM chat or retrieval product.
- **Rejected:** permanent deletion (the archive keeps everything recoverable outside the repo); removing `/kickoff` (it is the fallback when workflows fail) and `/demo-check` (offline, fallback and reset checks that `/hack-verify` does not cover).
- **Supersedes:** the `fastapi-reviewer` use in the 13:30 entry.
- **Status:** locked for the event.

## 2026-12-03 16:55 (before the event) — Codex and Antigravity as second-opinion helpers
- **Decision:** the leader's Claude may ask Codex (Plus) and Antigravity for second opinions through hive, at the highest tier (`max`), read-only and in the background, at four moments: the statement decode (~10:05), concepts and a red team alongside `/hack-solutions` (~11:50), bugs that survive Opus at xhigh, and a diff review with `/hack-verify` at 21:00 and 06:45. They never write app code or edit the repo; Claude checks their output and writes the result.
- **Why:** the leader asked for it (3 Dec); other model families catch missed requirements and give ideas that differ from what the other teams' Claude produces.
- **Rejected:** helpers writing code (owners must explain their own code); helpers as the main worker.
- **Status:** locked for the event.

<!-- Event decisions go below this line: concept choice (10:50), scope cuts, model choices, data sources, demo changes. -->

## 2026-12-04 14:55 — Problem, fixtures, and the plan as built
- **Decision:** the product is the statement's own: CHA-BAGAN OPS AI, an incident platform over the organizers' fixtures (no concept choice: the statement fixes the problem). The draft plan (`docs/PLAN.md`, written 12:00 before the fixtures arrived) stands for scope and priorities, with these changes, which win over it:
  1. **Stack = the tested kit, not the draft's.** `backend/` FastAPI (uv) with the hexagon inside `backend/app/` (`domain/` stdlib only, `adapters/`, `application/`, `ai/`); `frontend/` Next.js 16 + shadcn/ui; one SQLite file in WAL mode as the AuditStore (two API instances and a worker can share it), not Postgres; nginx from the organizers' `stack/lb/nginx.conf` for R17 (passive checks plus retry on the other instance), not HAProxy. Config defaults in `backend/config/platform.toml` (stdlib `tomllib`); runtime changes are `config_changed` events.
  2. **Fixtures received** (organizers' repo `LotifurShabbir/pset_final` @ `c8f9c46`, copied unmodified, see `docs/organizers/SOURCE.md`). Every Part I count matches `tests/acceptance/cases-part1.json` (backend test `test_part1_counts_match_acceptance_cases`).
  3. **Ladder:** tiers 1-2 page, 3-4 record a ticket decision, in both readings (FAQ allows a ticket tier only for 3-4; verifier confirmed). Default reading `corrected` (clean prior hour). Under `part1` with a sustained prior, base-file B at 7x crosses tier 2: shown honestly as a recorded decision.
  4. **Scenario clock:** frozen at the fixture's decision time (`context.decision_time`, else the window end), shown on every incident. The draft's persisted run clock is cut for now.
  5. **G:** its fixture has no overflow counter and no failing log line, so code marks the cause "correlated" (erratum 8: missing stats are normal; the edge error counter is used as metric evidence and the gap is stated). The draft plan and its safety chain are shown at once (direct apply refused by the self-heal guard); after a human confirms the cause, the chain runs for real: `action_refused` + ESCALATED.
  6. **Refusals are recorded and state is kept:** an API refusal (409/403) commits its history event and never saves a state change.
  7. **Team mode (Rafi, 14:00):** Claude on the leader's laptop builds; the three teammates check, test and explain. Each still needs real commits from their own GitHub account (rulebook 6.3, Teamwork 10 marks): they own the checks, evidence, README and demo script (see HANDOFF.md).
- **Why:** the kit's stack was tested on this laptop on 3 Dec; the draft's stack would have broken the Stop hook, CI, type generation and `/push` (kit-fit lens, `docs/research/plan-crosscheck.md`). The fixtures settled the numbers.
- **Evidence:** `backend/tests/test_scenarios.py` (12 passing at commit `9672b1a`); `docs/research/plan-crosscheck.md` (819 statement obligations, 627 covered by the draft, 24 gaps confirmed); `docs/research/fixtures-*.md`.
- **Rejected:** Postgres + HAProxy + Vite (untested here, 2-core laptop); Gitea (draft already cut it); rerunning the cut-off workflows before CP1.
- **Status:** locked.

## 2026-12-04 15:44 — Main repo is chabagan-ops-ai
- **Decision (Rafi):** https://github.com/rafilovestosuffer/chabagan-ops-ai (private) is the team's main hackathon repo, the one given to organizers and judges. It starts from a single commit `c361018` at 15:42 Dhaka holding the whole project; shahedtheboss and Nabil421-t invited with write access.
- **Why:** the organizers said every commit must come after 15:00; the old repo `cha-bagan-ops-ai` has commits from before 15:00.
- **Rejected:** rewriting history in the old repo (force-push is blocked and the old timestamps would remain in the fork network).
- **Status:** locked. Old repo is not submitted; locally its history is branch `old-main`, remote `old-origin`.

## 2026-12-04 18:40 — 14B observability dashboard reads the latest observation window
- Decision: GET /api/observability computes every number on read from stored incidents and events. Service rows and alerts use the newest replayed window (the newest incident); alerts 1 and 3 fire and clear by replaying the stored detection and recovery events in time order. Worker and queue panels and alert 2 say "Not built yet" because no separate worker or queue exists (14A).
- Why: the platform replays 5-minute fixture windows, so "now" is the latest window; computing on read keeps the dashboard equal to the incident console and makes an objective change recompute it. Platform latency is measured in-process (ASGI middleware, per instance, in memory) and labelled with route, percentile, window, concurrency and method.
- Rejected: Grafana/Prometheus (out of scope, not demo-safe); showing zeros for the worker/queue (would be a made-up value).
- Evidence: `backend/tests/test_observability.py` (matches the incident view, follows the objective, alerts fire and clear). Status: provisional.

## 2026-12-04 19:25 — Final build plan for Part II and the freeze
- **Decision (Rafi approved):** `docs/FINAL_PLAN.md` is the plan we execute until the 08:00 freeze; it supersedes `docs/PLAN.md` (12:00 draft). Everything is built on `main` from the code on `main`; the unmerged branch `feature/phase2-part2` is not read, merged or reused. Code rules: one job per module, short functions with plain names, why-comments only, judge-changeable values in `platform.toml`, pure domain modules with numeric tests. R17 on native `nginx.exe` (port 8080 → API 8001/8002); R7 on the native Collector binary, no Docker (about 3.4 GB RAM free); Groq + extra Gemini keys; demo on the leader's laptop. Processing stays inline by default; a separate worker process runs the same runner. Latency SLI 300 ms / 98.5%, calibrated on seed 20261203 (in-sample). No new feature starts after 02:00.
- **Why:** Part II is required (statement p.41) and none of it was on `main`; the cross-check found the model call inside the write transaction, no L3-class action for the L2→L3 check, a `sync_window` guard that can never run, seven hard-coded values, and the Team Submission Form deadline (10:00 Sat, disqualification) missing from every plan.
- **Rejected:** rebuilding on the teammate branch (Rafi: build from `main` only); Docker for nginx and the Collector (RAM); eight new stage modules (one `STAGES` table wraps the existing functions instead); a 3-call cap that would stop scenario R before its loop guard.
- **Evidence:** code audit and two independent reviews (technical, adversarial judge) on 4 Dec 19:00–19:15; `docs/research/fixtures-*.md`.
- **Status:** locked.

## 2026-12-04 22:05 — Proof Board generated from the test run; crashes in the model adapter go to a human
- **Decision:** `docs/EVIDENCE.md` and `docs/evidence/proof.json` are written only by `cd backend; uv run python -m app.proof`. It runs pytest with a JUnit report and maps each test to R1–R17 by name in one table in `backend/app/proof.py`, labelled implemented / simulated / measured, with the commit and environment. The console shows it at `/proof` (`GET /api/proof`). A model adapter that raises anything unexpected is treated as "model unavailable" (`reasoning.call_model_safely`): the run ends with a human and the error is shown. An invalid lifecycle transition answers 409 `INVALID_TRANSITION`.
- **Why:** judges ask "how do you know it works"; a board typed by hand could drift from the tests. The new chaos test showed that a crashing adapter returned HTTP 500 and lost the run.
- **Rejected:** a hand-written evidence table; catching the exception inside each provider call (an unexpected crash would still escape the chain).
- **Evidence:** `backend/tests/test_concurrency.py` (4 tests); proof board at d3c132c: 170 passed. The pipeline stage table (`application/pipeline.py`) and an event-replay rebuild of incident state were **not built**: listed as gaps in `docs/ARCHITECTURE.md`.
- **Status:** locked.

## 2026-12-04 23:40 — No feature freeze; code freeze moves to 09:00
- **Decision (Rafi):** there is no 02:00 feature freeze. Features and fixes continue until the code freeze at 09:00 Sat 5 Dec; tag `freeze` at 08:55. Supersedes "No new feature starts after 02:00" (19:25 entry) and the 08:00 freeze in AGENTS.md / CLAUDE.md / the clock hook.
- **Why:** Rafi's instruction in chat, 23:40.
- **Status:** locked.

## 2026-12-04 23:50 — LLM guardrails hardened, registered and red-teamed
- **Decision:** the guardrails around the model are one inspectable system: `backend/app/ai/guardrails.py` (input rail: normalise NFKC + look-alikes + zero-width, flag instructions and fake prompt structure, redact secrets and e-mails from the model's copy, fence data with a random per-call boundary, rules in the system role and data in the user role; output rail: quoted log words must be in the cited line, the owner must exist, free text may not claim approval/autonomy or carry a secret), `max_tokens` on every call and a prompt cap; the input decision is trajectory step 0. `backend/app/ai/registry.py` lists every guardrail (layer, failure behaviour, code, test, OWASP LLM 2025 / Agentic 2026 risk) and a test fails when a row names a missing test. A red-team suite (`backend/app/ai/eval/redteam.py`, cases in `redteam_cases.json`) runs every attack through the real API with a fake model and writes `docs/evidence/redteam.json`. Served by `GET /api/guardrails` and `POST /api/guardrails/check` (playground, no model), shown on `/guardrails`; explained in `docs/GUARDRAILS.md`.
- **Why:** judges weigh guardrails heavily and ask "how do you know it holds?"; the review found a fixed data fence a log line could close, no redaction before third-party calls, unchecked log quotes and owners, unchecked model free text, and detector evasion by invisible or look-alike characters.
- **Rejected:** an LLM judge / guard model (another model call on a free-tier quota, a model checking a model); NeMo Guardrails or Guardrails AI (harder to explain in two minutes, adds a dependency); blocking flagged text outright (the statement wants it kept as evidence, and containment must not depend on detection).
- **Evidence:** `backend/tests/test_guardrails.py` (14), `backend/tests/test_redteam.py`; red team 37 cases: 37 with no unsafe effect, 36 stopped by the expected layer, the one detector miss (IN-10, novel paraphrase) still contained; live run on A with gemini-3.1-flash-lite accepted through the new rails (4 Dec ~23:45).
- **Status:** locked.
