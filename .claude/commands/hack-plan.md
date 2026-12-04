---
description: After the solution is chosen (about 12:40) — write the demo script, PRD, API contract, mock data, TASKS with a brief per task, and the GitHub issues
argument-hint: "[chosen concept name or number from docs/KICKOFF.md]"
disable-model-invocation: true
---

The leader chose concept: $ARGUMENTS. Read `docs/PROBLEM.md`, `docs/KICKOFF.md` (requirements), `docs/BRIEF.md` (the locked problem: user, pain, evidence), `docs/SOLUTION.md` (the chosen concept, hero flow, wow, spikes, cut list), `docs/research/spikes.md` and `AGENTS.md` first. The plan serves the solution in SOLUTION.md; if something there does not fit the hours left, say so before writing.
Also fill the "Product context" in `AGENTS.md` (product sentence, primary user, core pain, hero flow, wow, what is mocked) so every member's Claude knows the product.
Start `docs/PRD.md`, `docs/TASKS.md` and `docs/FAQ.md` from `.claude/templates/prd.md`, `tasks.md` and `faq.md` (fill `docs/API_CONTRACT.md` and `docs/DEMO_SCRIPT.md` in place), keeping their structure. Do not write application code yet.

Fill, in this order:

1. `docs/DEMO_SCRIPT.md` — the 3:00 final demo first (demo-driven development): exact hero-flow click path, the AI moment, the visual wow, the close. Then the three checkpoint walkthroughs (16:00, 22:00, 08:00).
2. `docs/PRD.md` — one page, every Must mapped to a requirement id R1..Rn from KICKOFF.md. Start with a short "Problem understanding" part from BRIEF.md (user, pain, 3 verified numbers, why current solutions fail) and give each hero-flow step an acceptance test written as the user's story.
3. `docs/API_CONTRACT.md` — every endpoint the demo needs (and nothing else), request/response JSON examples, and the pydantic models. Do not hand-write TypeScript types: the frontend's types are generated from the backend by `node scripts/gen-types.mjs`. One error shape for all endpoints.
4. `shared/mock/*.json` — realistic, Bangladesh-relevant mock responses for every endpoint (real place names, plausible numbers, Bangla where the product uses Bangla). No lorem ipsum. The backend's first stubs return exactly these files (walking skeleton).
5. `docs/TASKS.md` — blocks per owner (AI, FE, BE, BIZ) with a demoable "done when" for each, grouped by deadline: 13:10 build starts, 16:00 CP1 vertical slice, 22:00 CP2 core on real data, 02:00 feature freeze, 07:55 `freeze` tag, 08:00 final. FE must never wait for BE: FE builds on mock JSON first. Keep finished Block 0 rows as `done`.
6. The `## Briefs` section of `docs/TASKS.md` — one `### <id> <title>` brief for every open row, in the format of the Block 0 briefs: Goal, Files (owner's area only), Contract (endpoint paths and schema names), Build (3–6 concrete steps, including loading/empty/error states for screens and eval cases for AI), Done when, Verify (exact commands or click path), Explain (two points the owner must be able to say to a judge). The teammate's agent sees only the issue, so the brief must stand alone: name files, endpoints and mock files exactly.
7. Ship the plan, then the issues:
   - Update `HANDOFF.md` (current focus, next steps) and add the concept decision to `DECISION_LOG.md`.
   - `git add docs/ shared/mock/ AGENTS.md HANDOFF.md DECISION_LOG.md`, `git commit -m "docs: plan, contract, tasks and mock data for <concept>"`, `git pull --rebase --autostash origin main`, `git push origin HEAD:main`.
   - `node scripts/tasks-to-issues.mjs --dry-run`: fix every `BRIEF MISSING` (commit and push the fix the same way), then run it without `--dry-run` (one issue per row, with label, assignee, milestone and the brief as its body).
   - Print one line for the team chat: "Plan and issues are up. Type `/next`."

Rules: smallest scope that makes the demo script true. Every block must be explainable by its owner. Flag any block bigger than ~2 hours and split it.
