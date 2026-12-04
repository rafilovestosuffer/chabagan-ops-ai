# Plan cross-check (4 Dec, 12:50-14:10): draft plan vs the 45-page statement

Five ledger agents listed every obligation in the statement and marked it against docs/planning/PLAN.md; three lens agents checked numbers, schedule and kit fit; two verifiers tried to refute every gap and every high-severity finding. Ledgers on disk: ledger-S3/S4/S5.md.

| slice | obligations | covered by the draft |
|---|---|---|
| S1 | 182 | 147 |
| S2 | 131 | 101 |
| S3 | 153 | 112 |
| S4 | 151 | 108 |
| S5 | 202 | 159 |

## Missing or contradicted (verifier verdict)

| id | page | req | verdict | gap | fix |
|---|---|---|---|---|---|
| B-utc | 10 | 3 | confirmed | Rule 6 defines wall and scenario time and offsets but never says timestamps are stored in UTC and shown in Bangladesh Standard Time (UTC+6). | Add to rule 6: all timestamps are parsed offset-aware, stored as UTC, and rendered in the UI as Bangladesh Standard Time (UTC+6). |
| S11-patch | 25 | 11 | overstated | No human action changes severity with a reason or moves an incident back to review; the role table does not list either. | Add a `severity_changed` event (required reason, role-checked) and an explicit 'send back to review' action to rule 12 and the §4 role table. |
| R3-journeys | 16 | R3 | confirmed | The plan lists affected services and routes only; user-visible journeys are never mentioned. | On the Decide card add an 'affected journeys' list derived from the edge routes in the service directory (state the route→journey mapping used). |
| R6-DONT-inj | 18 | R6 | overstated | The plan never says how a run reports the fault it is watching separately from platform health, e.g. an injection that produces no fault or one that takes the service down. | Add one line to §12: a scenario run where the injection yields no detectable fault is recorded on the run and Proof Board as 'no fault observed', not as a platform error. |
| S8-many | 20 | 8 | confirmed | The evidence table's shape is not given; nothing says one observation can be linked to several incidents. | State in rule 13 / §7 Data: observations are stored once per (run_id, observation id) and linked through an incident_evidence(incident_id, observation_id) table, so one observation can support several candidate incidents. |
| 14A-samepath | 30 | 14A/R5 | overstated | Not mentioned anywhere in the plan. | Extend the §12 line: if the rolling release is built, its rollback goes through the R5 command path (key, precondition, execute, undo). |
| 14B-actions | 30 | 14B | confirmed | No screen or endpoint shows action success and failure counts. | Add action success/failure counts (folded from action events) and queue depth to `/status` and the platform health strip. |
| 14C-both | 31 | 14C | confirmed | Both telemetry paths failing is not handled; the read-only banner exists only for a missing audit store. | Add to rule 16: if both telemetry paths fail, the pipeline returns Stop('telemetry unavailable'), no action is proposed, and the same read-only banner is shown. |
| SUB-access | 33 | 15 | overstated | No step decides repo visibility or gives the panel access to a private repository. | Add to the §1 row: decide public vs private before CP1; if private, the release captain adds the judges' GitHub accounts as read collaborators when asked. |
| FAQ-ticket | 34 | 16/R1 | confirmed | In the `part1` reading the plan makes the 6× tier a ticket; the FAQ treats all four tiers as paging and allows a ticket tier only for the two lowest (3× and 1×). | In rule 2 and the ladder config set tiers 1–2 to page and 3–4 to ticket, and state that on the base files with a sustained prior B trips the 6× page tier (the plan already admits no single setting gives 'A pages, B silent'). |
| A2-id | 36 | App A.2 | confirmed | The loader spec never states the derived-id rule. | Add to C's fixture-loader task: id = 'REQ-' + one-based row position zero-padded to five digits; timestamp = window.start + offset seconds. |
| AB-retryoverflow | 39 | App B | confirmed | `upstream_rq_retry_overflow` is not in the classifier or any signal list. | Add `upstream_rq_retry_overflow` to the §14.1 signal list as 'retry refused at the retry limit' evidence for the retry-storm checks (D, M). |
| AB-pooloverflow | 39 | App B | confirmed | `upstream_cx_pool_overflow` is not in the plan. | Add one row/bullet in §14.1: `upstream_cx_pool_overflow` is a symptom of a different breaker, never the cause signal. |
| E7-perpod | 41 | 17 | overstated | Nothing models per-caller-pod enforcement or the effect of caller replica count; the simulator's only inputs are config values. | Add caller replica count as a simulator input: effective limit = per-pod limit × caller replicas when enforcement_point is the sidecar, unchanged at a shared waypoint. |
| E7-pool | 41 | 17 | overstated | The plan never mentions upstream_cx_pool_overflow, so nothing stops the classifier reading it as the pool-limit signal the way Part I Appendix B does. | In §6 line 156 and §14.1 name the accepted counters explicitly and add 'upstream_cx_pool_overflow is a different breaker; not accepted as the pool-limit signal'. |
| E11-ticket | 41 | 17 | confirmed | Rule 2 records tiers 2-4 as ticket decisions under part1, but the statement's ticket tiers are 3-4 only (tier 2, 6×, pages), so B at 7× on a sustained prior trips a page tier. | Same edit as FAQ-ticket: tier 2 pages, tiers 3–4 ticket, and B on the base files with a sustained prior is reported as tripping the 6× tier. |
| R7-J-nodouble | 41 | R7 | overstated | The plan covers detecting and labelling the outage but not double-counting when buffered or re-sent data arrives after the Collector returns. | Add to the R7 row: data re-sent after the outage is de-duplicated by the (run_id, observation id) key and counters use the reset-safe increase; one test asserts totals equal the no-outage run. |
| R9-M-xrequestid | 42 | R9 | confirmed | x-request-id is not named anywhere as a join key (rule 11 only notes that request rows carry no request ID). | Add to the R9 row: joins by trace_id, then x-request-id where logs/spans carry it, then normalised labels; a missing key is reported as a gap. |
| R9-M-exemplars | 42 | R9 | overstated | Exemplars appear only as an unverified pipeline question and a fault to detect, never as the metric-to-trace join. | Add to the R9 row: exemplar trace IDs on metric samples are used as the metric→trace join when present, and reported as a gap when dropped. |
| R13-M-logs | 42 | R13 | confirmed | OTel logs from the platform itself are not mentioned anywhere. | In the section 5 R13 row add: the telemetry adapter also emits OTel metrics and structured OTel logs (one log record per domain event, carrying trace_id) from the same domain events. |
| R14-M-abstention | 42 | R14 | confirmed | Correct-abstention rate is not named or defined in the plan. | In the R14 row define three numbers from the scenario harness: attribution precision, correct-abstention rate (Declined/NEEDS_REVIEW given where the expected behaviour is to decline) and evidence-path validity. |
| R14-M-evidencepath | 42 | R14 | confirmed | Evidence IDs are validated per result (rule 4), but no evidence-path validity rate is measured or shown. | Add to the R14 panel: evidence-path validity = share of cited evidence IDs whose stored query re-runs to the same result digest, counted from guardrail_decision events. |
| R17-J1 | 42 | R17 | overstated | 'fall 2' marks an instance down only after two failed checks (about 4 s), which is longer than one 2 s health-check interval. | Change the HAProxy line to `inter 2s fall 1 rise 2` plus `option redispatch` and `retries`, so the dead instance leaves rotation within one 2 s interval and no request is lost. |
| R16-out-prob | 44 | R16 | confirmed | The plan says nothing about probabilities or model-stated confidence: nothing keeps a confidence number out of the output schema or off the screen. | Add to section 6 Output guardrail: no numeric confidence or probability field in any model schema or on screen; only the categorical label plus evidence counts, and a schema test rejects such a field. |

## Lens findings

| lens | severity | finding | verdict | fix |
|---|---|---|---|---|
| numbers | high | Tier 2 is treated as a ticket so base B shows "no page"; the statement makes tier 2 a page | confirmed | Keep tiers 1-2 = page and 3-4 = ticket in config. On base B under `part1` print the honest split: tier 1 not met (6.98× < 14.4×, the Part I answer), tier 2 met only because the long window is assumed sustained; with a clean prior nothing fires (1 h 0.58×, 30 min 1.16×, 6 h 0.10×). Do not relabel tier 2. |
| numbers | medium | No expected values for the 99.9% -> 99% recompute, and A's tier-1 decision flips | not verified | Add a 99% column to the section 5 table and to the four burn-reading unit tests. Rehearse one line for 16:00: at 99% the allowed rate is 1%, so 14.2% is 14.2×, just under the 14.4× tier-1 factor; tier 2 is the tier that fires. |
| numbers | medium | "~365 s" / "about 6.1 minutes" holds only for continuous evaluation and onset = fixture start | not verified | State it as: tier 1 fires when failures in the 1 h window reach 5,184, i.e. 365.07 s after 02:00:00 under per-second evaluation, 420 s on 1-minute ticks. Test "not fired at 365 s, fired at 366 s" (or at the 7-minute tick), and make the simulated continuation deterministic. |
| numbers | medium | "4 min" and "22 min" ages are true only at scenario time 02:05:00; A's hold expires at 02:31:00 | not verified | Stop the run clock when the fixture plus simulated continuation ends (or evaluate guards at the stored detection/plan event time). Print the computed age, never a literal 4 min. Add a test: a pre-staged A opened later at demo speed still holds. |
| numbers | medium | D's "12%" has no formula in the plan; the data gives 11.1%, and 11.1 ÷ 4 is not 3 | not verified | Under `part1` label it "12% = failed attempts ÷ requests (3,600 / 30,000), the statement's figure" and show 11.1% and "3 attempts per failed request" beside it. Assert on the metric counters only after reading the D fixture. |
| numbers | low | Rule 11 writes the D ratio upside down | not verified | Write "1,200 failed / 30,000 requests = 4%". |
| numbers | low | Base B is 6.98×, not 7×; corrected canary share is 14.14%, not 13.6% | not verified | Display two decimals (6.98×, 0.70×) and assert with a tolerance. Compute the canary share from the rows; never assert 13.6% on the corrected set. |
| numbers | low | Figures with no source in the statement or rulebook | not verified | Mark these as team assumptions; confirm A's excluded counts from the file; say "assuming a clean prior 6 h" beside 1.97×. |
| schedule | high | No GitHub repository or commit exists 2 h 50 min into the event; the 16:00 show opens with it | not verified | Before anything else (about 10 min): run the START_HERE.md 10:00 block: git init, commit the kit plus docs/PROBLEM.md and docs/planning/PLAN.md with true timestamps, gh repo create, node setup/repo-setup.mjs, then "node scripts/tasks-to-issues.mjs --only-block 0" (briefs 0.1-0.5 already exist in docs/TASKS.md) so FE and BE can type /next at 13:15 without waiting for the full plan. Never backdate (the ruleb |
| schedule | high | Gate 1 (14:00) and the seven-item CP1 list (15:30) cannot be met from 13:15, and the first critical-path task has no input | overstated | Move Gate 1 to 15:00. Cut the CP1 must-list to four: (1) R1 on A and B from request rows with the exclusion waterfall; (2) 99.9% → 99% recompute in the UI on stored rows; (3) detection writes incident + events to Postgres; (4) one single-call model attribution card on A (whole scenario-A evidence bundle in one prompt, JSON schema, evidence IDs checked in code; no loop, no tools). Move metric path, |
| schedule | high | The plan's four coding owners (A-D) do not match the team's roles; docs work has no owner and owner A carries the whole Gate 2 path | overstated | Remap now and record it in the AGENTS.md ownership table. BE: Postgres + AuditStore.commit, fixture loader, R1 evaluator and exclusions, state-machine table, API + command handlers + idempotency, later worker and HAProxy. AI lead: attribution (classifier, Reasoning port, LLM/rules/fault adapters, guardrails, agent loop, trajectory), safety-chain guards, simulator + verification; tags stay with the |
| schedule | high | Stack, folder layout and git flow in the plan differ from the tested kit, so the first hour is lost or the automatic checks go silent | overstated | One DECISION_LOG line at 13:00: the kit wins on tooling. frontend/ = Next.js from /scaffold fe (add Recharts); backend/app/{domain,ports,application,adapters,ai} holds the hexagonal core, with the import-linter contract on app.domain and app.application; /push straight to main; final tag `freeze`. Put each section-3 rule into the issue briefs that need it and leave a pointer in AGENTS.md, instead  |
| schedule | high | Collector spike and box are scheduled ahead of the closed incident, against the plan's own gate rule | confirmed | Cut the spike and the box now, as the plan's own rule says: "Remove the Collector, lgtm and live telemetry adapters now and label them "proposed"." Ship the Collector config file and the fixture-data detector logic only if someone is idle after 00:30 with every demo line green. Write the cut and its time into the cut log; it is evidence for the time-management marks. |
| schedule | high | Gate 2 depends on pieces scheduled for later blocks and has no fallback ladder, so a closed incident by CP2 is not protected | overstated | Split the gate. Gate 2a at 19:00: A reaches the hold (detect → model attribution → human confirms → plan → human-recency guard holds, naming author and age). Gate 2 at 20:00, hard: approve → execute inline through the simulated adapter (idempotency key in the same transaction; second submit returns action_replayed) → verify with the R1 evaluator over the simulator's post-action window and a short  |
| schedule | high | Night plan: Block 4 is overloaded, Block 5 contradicts the 02:00 rule and the kit's freeze hook, and the 05:00 feature stop is a third rule | overstated | One rule set: 02:00 no new starts (kit hook unchanged), 03:30 everything merged or reverted, delete the 05:00 stop. Block 4a 22:30-00:30: the section 20 items judges must see (L2 held / L3 runs, kill switch, edited plan, trajectory scrubber, step budget, Reasoning switch, R) plus H and E. Block 4b 00:30-02:00: worker + outbox, two API instances + HAProxy kill test, Git PR adapter in its 75-minute  |
| schedule | medium | Gate 3 has about 2 hours for five scenario variants, the agent loop, a guardrail and Q | not verified | Fixed order by marks per hour; stop wherever 21:00 arrives: B ends at Observe with a recorded no-page decision (free after R1) → F holds with principal, age and emergency label (same two guards as A) → confirm/correct attribution recorded → model intent reading with rule/model tags and a trajectory list (AI integration 15) → G refusal naming the controller, no drift detector → Q regex flag recorde |
| schedule | medium | Sleep plan puts the compose and release owner asleep across the feature stop, the full run and the clean clone | not verified | 90 minutes each, one at a time, nobody asleep after 05:00, each right after their own block closes: BIZ 23:00-00:30 (after the CP2 notes go into docs/FAQ.md) · FE 00:30-02:00 (header controls done in Block 4a) · BE 02:00-03:30 (worker and HAProxy done in 4b; awake for the clean clone) · AI lead 03:30-05:00 (after the 03:30 merge stop). Keep the written 10-minute handoff. Sleep on site ("All four m |
| schedule | medium | README, ADRs, C4, EVIDENCE and the Proof Board all land in one 90-minute block; the test harness they depend on has no gate | not verified | BIZ lane from 13:15: README skeleton with the nine topics before CP1, updated at each tag; ADRs as the plan already says ("Each owner writes the ADR for what they built within 15 minutes of finishing it"). Harness: the scenario test for A is part of Gate 2 and is Proof Board row 1 at CP2; every later scenario issue carries its test in "Done when". Run the generator scripts at 21:00 and 03:30, not  |
| schedule | medium | Demo laptop is not ready for the 15:30 tag: Docker stopped, no images, 2 cores, and a second clone planned at the busiest minute | not verified | Now: start Docker Desktop, pull the pinned Postgres image on every laptop, name the demo laptop. Until 00:30 Docker runs Postgres only; uvicorn and Next run natively; containerise the API when the two-instance + HAProxy task starts and run docker stats then. CP1: no second clone; the leader's Lead checkout stays on the cp1 tag and is not pulled until the visit ends, while the Builder worktree keep |
| schedule | medium | CP1 visit: one presenter while the others work, an outdated gate table on show, and no owner or source for the CP1 card | not verified | BIZ opens (20 s: the three decisions, R1-R17, 18 scenarios, what is cut); all four stand at the table for the visit while their agents keep running /next. By 15:15 BIZ has pushed docs/checkpoints/CP1.md with the R1-R17 → gate / owner / status table taken from PLAN.md section 5 (also saved as docs/KICKOFF.md so /checkpoint finds it), the errata one-pager, the re-baselined gate table from the summar |
| schedule | low | Usage-limit fallback is timed for midnight, but the first 5-hour window closes around 18:15, before Gate 2 | not verified | Each member reads /usage at 13:15, 15:30 and 18:30 and posts the reset time in chat; Pro members use Sonnet from the first prompt; the fallback account or tool is checked by 16:30, not midnight. If a member is throttled before Gate 2, their open issue goes to the leader's Builder session as a written brief. |
| kit | high | Folder and package layout: plan's `src/chabagan/` + `web/` is invisible to the Stop hook, CI, `/push` and type generation | not verified | Change docs/planning/PLAN.md section 7 only. Put the hexagon inside the tested shell: `backend/app/domain/`, `backend/app/ports/`, `backend/app/application/`, `backend/app/adapters/` (fixtures, postgres, telemetry, remediation_sim, remediation_git_pr, clock, notify); API adapter = `backend/app/main.py` + `backend/app/routers/` + `backend/app/schemas.py`; worker = `backend/app/worker.py`; `web/` becomes `fr |
| kit | high | Frontend stack: plan says Vite, kit scaffolds and checks Next.js 16 | not verified | Change docs/planning/PLAN.md section 7 (Frontend row) and the section 11 risk row to Next.js 16.4.6 from `node setup/scaffold.mjs frontend`. Add Recharts with `npm install -E` in `frontend/`. Polling works unchanged in client components. No kit file changes. |
| kit | high | Owner codes A/B/C/D do not exist in the kit: issues get no label or assignee and `/next` stops | not verified | Change docs/planning/PLAN.md section 8 to the kit codes: B Agent = AI (leader), C Platform and API = BE, D UI = FE. Domain (A) needs a decision the files cannot answer: if the fourth member codes, give them the BIZ code with domain ownership; if not, the plan's own three-person rule applies now (BE takes domain, AI takes agent + API, BIZ takes README, ADRs, EVIDENCE, judge-walk page, cut log, FAQ, checkpoi |
| kit | high | No issues can be created yet: labels, milestones and team.json are missing; the plan has no contract, task rows or briefs | not verified | Leader runs `node setup/repo-setup.mjs --repo ... --ai ... --fe ... --be ... --biz ...` and commits `.github/team.json`. Then run `/hack-plan` with docs/planning/PLAN.md as its input so it fills docs/DEMO_SCRIPT.md (from plan section 10), docs/API_CONTRACT.md (endpoints for Gate 1 and CP1 at least), `shared/mock/*.json`, and docs/TASKS.md rows + `## Briefs`, then `node scripts/tasks-to-issues.mjs`. docs/PL |
| kit | high | Postgres-backed tests and boot will fail `/push` and CI unless the app connects lazily and CI gets a database | not verified | Keep Postgres. (1) docs/planning/PLAN.md rule 15/section 7: the Postgres adapter connects in the FastAPI lifespan or on first use, never at import, so `import app.main` works with no database. (2) `backend/tests/conftest.py`: tests that need Postgres skip when `DATABASE_URL` is unset; domain tests run on an in-memory AuditStore adapter (also serves as the second adapter for the port contract test). (3) Lea |
| kit | high | AI client rules: kit's last fallback is a demo cache shown as `cached`; plan forbids replay in front of judges and ends in rules | not verified | Leader edits AGENTS.md AI rules: chain = Gemini → second Gemini project → Groq → OpenRouter (keep it, the key slot exists) → `Unavailable` to the Reasoning port, which gives rules draft + NEEDS_REVIEW; the cassette is the kit's "Tests never call a live model" mechanism only. Keep `backend/app/ai/client.py` as the single provider module (it is the `reasoning_llm` adapter), with `model` on every res |
| kit | medium | Git flow: plan uses per-person branches and a release captain who merges; kit is direct push to `main` | not verified | Change docs/planning/PLAN.md: section 8 bullet to "everyone pushes to `main` with `/push`"; Gate 1 wording to "pushed to `main`"; C keeps the demo laptop and second clone, the leader keeps tags through `/checkpoint`. No kit change. |
| kit | medium | Tag name and time: plan `final` at 07:45, kit `freeze` at 07:55 | not verified | Change the two places in docs/planning/PLAN.md to `freeze` at 07:55. No kit change. |
| kit | medium | Plan contradicts itself on the revert diff: one line vs every field the commit changed | not verified | docs/planning/PLAN.md section 14.4: replace the Revert bullet with rule 5's wording and change "Gitea repo" to the local repository. |
| kit | medium | Block 5 (01:00–04:00) cannot run under the plan's own 02:00 rule, and `/next` refuses new features after 02:00 | not verified | Change docs/planning/PLAN.md section 2 to match the kit: every Block 5 issue is either started (assigned, first commit) by 02:00 or closed as cut and shown as "proposed"; 02:00–05:00 is only for finishing in-flight issues in the same session. Split Block 5 across owners in parallel instead of "in that order". No kit change. (If the team wants new starts until 05:00 instead, the leader must edit clock.mjs l |
| kit | medium | Plan contradicts itself: `/readyz` fails when the database is down, yet "GETs still serve" | not verified | docs/planning/PLAN.md rule 16: drop "GETs still serve" for the database-down case; state that database down = both instances out of rotation and the UI shows a platform-down banner from its failed poll. Keep the read-only behaviour only for a failed write path with a reachable database, or remove it. |
| kit | medium | CP1 (15:30) needs validated evidence IDs that the plan builds at Gate 2 and Gate 3 | not verified | docs/planning/PLAN.md section 2: either move a minimal evidence table and the "unknown evidence ID" check into the CP1 row explicitly (owner AI, one brief), or reword CP1 to "model attribution card on A, evidence IDs shown, validation labelled not yet built". Pick one before the issues are written. |
| kit | medium | Sleep rota puts C asleep during the README, clean-clone and release window C owns | not verified | docs/planning/PLAN.md section 8: swap C to an earlier slot (for example C 01:00, D 04:45, since the UI has least to do in the evidence window), or name C's backup D as owner of the 05:30 clean clone in section 9. |
| kit | medium | Architecture test is not run by any kit check, and the plan's package name is wrong for the kit | not verified | Add `backend/tests/test_architecture.py` that runs the import-linter contract (root package `app`; forbidden: `app.domain`, `app.application`, `app.ports` importing `app.adapters`, `app.ai`, `app.routers`, `app.main`, fastapi, pydantic, psycopg, any SDK). The existing `pytest -q` in `/push` and CI then fails the build with no change to ci.yml. `uv add --dev import-linter` by the BE owner. Note it  |
| kit | medium | Load balancer and ports: kit's rewrite targets 127.0.0.1:8000, and the organizers' Grafana takes port 3000 | not verified | docs/planning/PLAN.md section 7: the balancer publishes host port 8000, API instances listen on 8001 and 8002, worker separate; the frontend stays on 3000 (`npm run build && npm run start`, or a compose service on 3000). Remap Grafana to 3001 in a compose override under `deploy/` (do not edit the organizers' `stack/`). With this, `next.config.ts`, `/sync`, `/hack-verify`, `/checkpoint` and `ui-verifier` ne |
| kit | medium | Block numbering in the plan does not match the milestone mapping in tasks-to-issues | not verified | In docs/TASKS.md (written by `/hack-plan`): Block 1 = Gate 1 + CP1, Block 2 = Gate 2 + Gate 3, Block 4 and Block 5 exactly as the plan names them (the parser accepts any integer and maps 3 and above to CP3), Block 6 = hardening and freeze rows. Put the gate name in each task title. No script change. |
| kit | low | Python version and config loading differ from the scaffold | not verified | docs/planning/PLAN.md section 7: say Python 3.11 (as scaffolded and warmed on every laptop). YAML is read by a config adapter (`uv add pyyaml` by the BE owner) and passed to the domain as plain dataclasses. |
| kit | low | Plan's tooling (`docker`, `make`) is outside the kit's pre-approved commands and setup check | not verified | docs/planning/PLAN.md: replace `make reset/seed` with `uv run python -m app.seed` and `uv run python -m app.reset` (already pre-approved as `uv run`). Leader adds `Bash(docker compose:*)` and `Bash(docker ps:*)` to .claude/settings.json. Each member confirms Docker Desktop runs before the first compose issue. |
| kit | low | Plan facts that are stale now that the fixtures and reference stack are in the repo | not verified | docs/planning/PLAN.md: update the header and section 13 item 4; point scenario tests at `tests/acceptance/cases-part*.json` (`expected_behaviour`) instead of hand-copied text; make the organizers' `stack/docker-compose.yml` the "full" profile for the 16:30 spike instead of building an lgtm setup; restate Gate 1's time after the issues exist. |
| kit | low | Guard outcome wording is inconsistent inside the plan ("hold" vs the three outcomes) | not verified | docs/planning/PLAN.md rule 8: add one sentence: "hold" means `REQUIRE_APPROVAL`; a submission without the matching approval record is answered with `action_refused` (409, recent human change). Use that wording in rules 6 and 7 and section 10. |
| kit | low | Kit's result shape (`confidence`, `cached`, `trace`) and eval file do not match the plan's or the statement's | not verified | When `/hack-plan` fills docs/API_CONTRACT.md: drop `confidence` and `cached` from the AI result, keep `model`, `sources` (evidence IDs) and `trace` (map trajectory steps to `name`, `detail`, `ms` plus the extra fields). Put the scenario harness entry point at `uv run python -m app.ai.eval` so it writes docs/EVAL.md (k/n per seed) as the kit expects, and generate docs/EVIDENCE.md from the same run. |
| kit | low | "`AGENTS.md` carries section 3" conflicts with who may edit AGENTS.md and its size limit | not verified | Leader adds to AGENTS.md only the product context plus one pointer line: "Design rules: `docs/planning/PLAN.md` section 3; each issue brief quotes the rules it needs." Keep the 18 rules in docs/planning/PLAN.md (logged as ADR-000 in `docs/adr/`). |

## Lens summaries

### numbers

Read-only check; nothing edited. All arithmetic run in node (C:\Users\Rafi\AppData\Local\Temp\claude\s\645777677488\scratchpad\audit.js). The fixtures folder is absent, so every figure was checked against statement text only, not against files.

Confirmed correct (value = working):
- Budget 259,200 = 100 rps × 86,400 × 30 = 259,200,000 requests × 0.001.
- A 14.2% = 4,260 / 30,000; 142× = 0.142 / 0.001; 1.64% = 4,260 / 259,200 (1.6435%).
- A, clean prior: 1 h 11.8× = 4,260 / 360,000 / 0.001 (11.83); 6 h 1.97× = 4,260 / 2,160,000 / 0.001; 30 min 23.67×; 1 d 0.49×; 3 d 0.16×; no tier fires at 02:05.
- Tier 1 time 365.07 s (6.085 min) = 14.4 × 0.001 × 3,600 / 0.142; the 5-min window crosses 14.4× at 30.4 s; budget consumed at that moment = 5,184 / 259,200 = 2.0%.
- Tier 2 time (not in the plan) 912.7 s = 15.2 min = 6 × 0.001 × 21,600 / 0.142; the 30-min window crosses at 76 s.
- Tiers 3 and 4 (not in the plan) both at 1,825 s = 30.4 min (25,920 failures = 10% of budget), i.e. after the 22-minute story ends.
- B base: 4,080 = 13.6% of 30,000; 25,920 = 30,000 − 4,080; 181 / 25,920 = 0.698% -> 6.98×; 4,080 + 181 = 4,261 (14.20%); sustained prior fires tiers 2-4, clean prior none (section 15's "base B at 7× trips tier 2" is right).
- B corrected: 4,242 + 18 = 4,260; 25,758 = 30,000 − 4,242; 18 / 25,758 = 0.07% -> 0.70×; nothing fires on any prior.
- C: 9,000 / 30,000 = 30% shed, 21,000 remain; the statement gives no error rate for the 21,000.
- D: 30,000 + 2 × 1,200 = 32,400; 1,200 / 30,000 = 4%; 3 × 1,200 = 3,600; 3,600 / 32,400 = 11.1%; 3,600 / 1,200 = 3; 32,400 / 30,000 = 1.08; user-visible burn 40× at 99.9%.
- 22-minute story: 22 × 60 × 100 × 0.142 = 18,744; / 259,200 = 7.23% ("7%" and "7.2%" both fine).
- Ladder budget shares (14.2): 14.4 × 1/720 = 2%, 6 × 6/720 = 5%, 3 × 24/720 = 10%, 1 × 72/720 = 10%; days to exhaust 2.08 / 5 / 10 / 30 match p.14.
- 99%: budget 2,592,000; A 14.2× (tier 1 never; sustained fires tiers 2-4; clean prior 1 h 1.18×, 6 h 0.20×, nothing; tier 2 at 2.54 h, tiers 3-4 at 5.07 h); A 5 min = 0.164% of budget; B base 0.70×, B corrected 0.07×, none; D 4× (tiers 3-4 on sustained).
- Ages: A 02:01 -> 02:05 = 4 min; F 22 min; both under 30 at that instant.
- Section 0: 11 errata; 18 scenarios (A-R); 10 pattern rows in §19; 22 h = 10:00 -> 08:00 per RULES.md (the statement's own text says "Build window: 24 hours"); rubric 5+20+15+15+15+10+5 = 85, +15 = 100; demo table sums to 180 s; 306 = 18 × 17.

Eight findings: 1 high (tier 2 as ticket), 4 medium (99% values missing, 365 s edge cases, 4-min age and hold expiry, D's 12%), 3 low.

### schedule

Read-only cross-check of C:/Users/Rafi/Desktop/hack prep/docs/planning/PLAN.md against docs/PROBLEM.md, docs/RULES.md, AGENTS.md, START_HERE.md, docs/planning/SOLVE.md and the kit files. Nothing was edited. All quotes in the findings were checked by script as exact substrings of their files (71 checked, 0 missing). Marks figures are my estimates: the rulebook does not publish how the three visits are weighted, and the risks overlap, so they do not add up.

Run as written from 13:15, the plan loses marks in this order:
1. No repo or commit exists yet, and the 16:00 show opens with "Repo URL, commit graph and board". Create it before anything else.
2. Gate 1 (14:00) and the seven-item CP1 list (15:30) need 3 h 15 from a 12:15 start; 2 h 15 is left, and the fixtures that owner A's first task needs have not arrived.
3. The plan staffs four coders (A-D). The team is AI lead, FE, BE and BIZ, so A + B + C fall on two people and README, CP cards, judge-walk page and cut log have no owner.
4. The plan's Vite / src/chabagan / per-person branches differ from the tested kit (Next.js, frontend/ + backend/, /push to main); the Stop hook and CI only watch the kit's folders.
5. The Collector spike (16:30) and box (22:30-01:00) take 3 person-hours ahead of the closed incident, against the plan's own gate rule.
6. Gate 2 verification depends on the R8 evaluator (Block 5) and the default `corrected` reading needs a time-advancing simulator; there is no fallback ladder.
7. Night: Block 4 has eight items in 2.5 h; Block 5 has one hour before the 02:00 rule, and the kit hook freezes agents at 02:00 anyway; the compose owner sleeps through the 05:00 stop and the 05:30 clean clone.

Revised gate table (13:15 start)
| Time | Must be true |
|---|---|
| 12:55-13:15 | GitHub repo exists with kit + PROBLEM.md + PLAN.md committed; four members cloned; Block 0 issues created; Docker Desktop up and Postgres image pulled; BIZ at the organizers for fixtures/; re-plan logged in DECISION_LOG.md |
| 13:45 | frontend/ and backend/ scaffolds on main; Gate 1-CP1 issues with briefs; fixtures, or a labelled stand-in for A-D, in the repo; three DTOs agreed (row, R1 result, incident) |
| 15:00 Gate 1 | A and B rows → R1 with three exclusions, waterfall counts and leave-one-out → /api → Observe card; objective from config; 99.9% → 99% recomputes on stored rows; reading `part1` shown |
| 15:30 tag cp1 | Incident + events in Postgres; single-call model attribution card on A with evidence IDs validated in code (else the rules draft, labelled); CP1 card, R1-R17 map, errata page, this table, cut log and README skeleton pushed; four authors in git shortlog; Lead checkout parked on the tag |
| 16:00 CP1 | BIZ opens, all four at the table; promise for CP2: A closed, B silent, F refusal |
| 17:30 | Metric path agrees with request path on A and B; C and D on Observe; state-machine table, AuditStore.commit and attribution-confirm endpoint on main; scenario test A green |
| 19:00 Gate 2a | A in the UI up to the hold: detect → model attribution → human confirms → plan → guard holds naming author and age |
| 20:00 Gate 2 (hard) | A closed: approve → execute (simulated, idempotent; second submit action_replayed) → verify, two lights → human closes with budget consumed; closure without verification refused. If missed: all coders on it, no variations |
| 21:00 | B silent with recorded decision; F refusal; correction recorded; intent reading with rule/model tags; then G and Q as time allows; clean clone (lite) on the demo laptop; no merges to the demo path after 21:15 |
| 21:30 tag cp2 | Demo laptop on the tag; CP2 card; Proof Board rows generated from the test run |
| 00:30 | Block 4a: L2 held / L3 runs, kill switch, edited plan, trajectory scrubber, step budget, Reasoning switch, R, H, E |
| 02:00 | Block 4b: worker + outbox, two API instances + HAProxy kill test, Git PR adapter (75 min box); every demo-script line green; no new starts |
| 03:30 | Everything merged or reverted; full scenario run; Proof Board and EVIDENCE.md generated; clean clone (full) with BE awake |
| 05:00 | All four awake; fixes only; README, ADRs, C4 and judge-walk page final |
| 06:30-07:30 | /hack-verify quick, backup recording, 08:00 walk twice, 3-minute demo twice, own-module drill |
| 07:55 | Tag freeze, hash written down, demo laptop on the tag |

Sleep (90 min, one at a time): BIZ 23:00-00:30 · FE 00:30-02:00 · BE 02:00-03:30 · AI lead 03:30-05:00.

Cut order by marks per hour (cut first → cut last)
1. Live Collector + lgtm (R7): 3 h, about 1 mark, on no shown path. Cut now.
2. Gitea. Cut now.
3. R8 extras beyond the no-data alert (OpenSLO export, Occurrences vs Timeslices, low-traffic guard).
4. Scenarios O, P, N (each needs a new detector).
5. R13 self-telemetry spans, own SLO, dead-man's switch (keep the three alerts as event-derived rows).
6. R14 calibration panel (keep the post-incident review from the event stream).
7. G drift detector and alert 3 firing/clearing.
8. `corrected` reading with time-to-page (keep the reading label and the four unit cases).
9. Scenarios M, K, J, I, L (cheapest last).
10. Git PR adapter (fallback: simulated adapter records a git_pr row, labelled simulated).
11. Two API instances + HAProxy kill test (R17).
12. Separate worker + outbox.
13. E, then H.
Never cut: A closed by a human with budget consumed; B silent; F and G refusals; SLO recompute on stored data; metric path (17:30); model intent reading with code-validated evidence IDs and trajectory; action_replayed; Proof Board labels; README.

### kit

Read-only cross-check of docs/planning/PLAN.md (written at 12:00, before the fixtures arrived) against the kit and the repo as it stood at 12:50; nothing was edited. The plan describes a different repo from the one the kit was tested on (`src/chabagan/` + `web/` + Vite + Postgres + A/B/C/D owners + own branches + tag `final`). Six conflicts are high because they stop `/next`, `/push`, type generation or the checks.

Cheapest overall reconciliation: keep the kit's shell (`backend/app`, `frontend/` on Next.js, `main` only, tags cp1/cp2/freeze, AI/FE/BE/BIZ codes) and place the hexagonal packages inside `backend/app/`. Keep three things from the plan because the statement forces them:
- a shared database (Postgres);
- rules as the last fallback instead of the demo cache;
- the architecture test, run as a pytest test.

Two prerequisites are missing on GitHub right now: `gh label list` shows only the default labels, there are no milestones and no issues, and `.github/team.json` does not exist. `scripts/tasks-to-issues.mjs` cannot create usable issues until `setup/repo-setup.mjs` has run. `docs/API_CONTRACT.md` and `docs/TASKS.md` are still templates, and `docs/KICKOFF.md` and `docs/DEMO_SCRIPT.md` content is missing.

Repo state: `frontend/` does not exist, `backend/` is an untracked empty scaffold with no `app/main.py`, and the fixtures were committed in 92ba7c4. The last two CI runs on `main` are green, but they checked no application code.

Inside the plan itself, five contradictions matter: the revert diff (one line vs every field), Block 5 vs the 02:00 rule, `/readyz` vs "GETs still serve", CP1 needing validated evidence IDs before they are built, and C asleep during the README and clean-clone window.


## Partial items (168, not verified)

- D2-modes (p.6, R2): The classifier table has overflow, ejection, timeout, genuine 5xx and mesh RL 429, but no row for an upstream that returns 503 because it is shedding load itself.
- U-mgr (p.7, 2): Budget left is shown per service and consumption is recorded per incident, but no view lists incidents with the budget each one consumed.
- SUC-land (p.7, 2): Replay is planned, but nothing on screen shows the change event arriving (commit, sync time) before detection; the change first appears on the cause card.
- SUC-esc (p.7, 2): The demo line says 'it escalates', but rule 8 turns a recent human change into REQUIRE_APPROVAL (AWAITING_APPROVAL); the plan never says which status and event (approval_requested or incident_escalated) the judge will see for A and F.
- S3-fxname (p.8, 3): Two mechanisms are named (label matching in code, model choosing the owner) without saying which decides, and no test or scenario input exercises the fx-rates-service / fx-rates-cache pair.
- S3-heal30 (p.9, 3): The reconciler compares 'every few seconds' with Argo defaults; the statement's 30-second revert figure is not a setting and is not quoted in the refusal or the flap prediction.
- SEV2 (p.9, 3): Only SEV-1 has a written trigger; no rule maps a canary, pod, route or internal-dependency finding to SEV-2.
- SEV3 (p.9, 3): The provisional severity set on detection is not named, so nothing says an anomaly with no user-visible impact is SEV-3.
- SEVU (p.9, 3): Declining writes cause_declined and moves to NEEDS_REVIEW, but nothing sets the severity label to UNATTRIBUTED.
- S7-conf-pct (p.20, 7): The plan defines no confidence field, but it also has no rule forbidding one; AGENTS.md still tells coding agents to include `confidence`, so a percentage can appear on a card.
- S7-conf-llm (p.20, 7): Same gap: nothing stops a model-stated confidence being stored and shown as the likelihood of the cause.
- S8-m2m (p.20, 8): An evidence table exists, but the plan does not say one observation can be linked to several incidents or candidates.
- S8-preserve (p.20, 8): Events are append-only, but the plan does not say telemetry rows are insert-only or that linking writes only to the evidence table.
- S8-unk-review (p.20, 8): Unknown identifiers are handled for API calls and model output only; a fixture row or change event that names an unknown service or object has no defined path to NEEDS_REVIEW.
- S8-reopen (p.21, 8): The edge and event exist in the state table, but no screen control or block gives the operator a Reopen action with a reason.
- S8-ambig (p.21, 8): Review is requested for missing evidence kinds and ambiguous principals, not for an entity that resolves to two candidates or an unclear window.
- S9-nr (p.22, 9): The Attribute card shows one finding with Confirm / Correct; there is no list of ranked candidates for the reviewer to choose from.
- S9-esc-in (p.22, 9): §6 says a budget or loop stop 'escalates' and rule 14 ends scenario R with a budget stop, without naming the status; if that happens in ATTRIBUTING, ESCALATED is not an allowed entry (the table gives NEEDS_REVIEW).
- S9-T2 (p.22, 9): The edge and event are in the state table, but no screen control lets a human resume an ESCALATED incident (scenario G ends there in the demo), and no gate builds it.
- S9-ev-sev (p.23, 9): severity_changed is never named and only the SEV-1 change is described; with no severity mapping (SEV2) the reason text has no source.
- S10-attrib (p.25, 10): The README headings are not listed, and nothing names a section for fixture origin, generated data (regenerated seed, cassette) and reused images or libraries.
- S11-services (p.25, 11): The services table has rates, burn and budget but no owning-team column and no explicit on-edge-path flag.
- S11-obs (p.25, 11): Observations are reachable only through evidence chips; nothing lists the stored observations for a window.
- S11-list (p.25, 11): No incident list or filter is planned; incidents are reached one at a time from the Scenario Lab.
- S11-attr (p.25, 11): A human can confirm or correct, but there is no human 'decline and request review' action that sends an ATTRIBUTED incident to NEEDS_REVIEW.
- S11-appr (p.25, 11): Approve and reject exist; a human 'escalate' choice is absent (rule 12 has human_takeover as an event only).
- S12-ok (p.26, 12): The worked request is a human submitting object, field, values, change event and a ruled_out list; the plan does not say the Correct action accepts that structure or validates it (unknown object -> 404, rule 4 checks).
- E1 (p.27, 12): Input validation is implied by Pydantic, but the plan does not say the 400/422 response names the field in the statement's error body; FastAPI's default 422 body has a different shape.
- E4 (p.27, 12): A distinct code exists, but the plan does not say the response names the approver role or confirms the prior state is kept.
- E5 (p.27, 12): A distinct code exists, but naming the current status in the response is not stated.
- E6 (p.27, 12): The refusal names the human and the age, not the time of the change, the status the incident is left in, or an offer of review.
- E9-tel (p.27, 12): AI unavailability has a defined path; when a metrics, log or trace source is unavailable the plan has no defined result (input preserved, manual-review options) beyond switching the R1 path.
- S12-shape (p.27, 12): Error codes are planned, but the three-field error body (error, message, detail) is not stated anywhere.
- R1-every-svc (p.14, R1): §5 R1 computes the SLI at gateway-edge only; the per-service table is listed in §4 but no gate or block builds it.
- R1-offpath (p.14, R1): The table only prints "internal metrics only"; which internal metrics are reported and which block builds it are not stated.
- R1-thr-shown (p.14, R1): Thresholds live in config, but no card is said to display the applied threshold factor for each tier.
- R1-J1-budget (p.15, R1): Budget remaining is only a column of the unscheduled Screen 2 table; the Observe card list omits it.
- R2-rl-header (p.15, R2): RL is a separate class keyed on the RL flag / mesh_rejected; the x-envoy-ratelimited header is never named as evidence.
- R2-J3 (p.16, R2): Naming the discriminator is scheduled only in Block 5 (after 01:00) and the Attribute card has no distinguishing-metric field.
- R2-J4 (p.16, R2): The Declined / downgrade mechanism exists, but no gate, scenario or demo line names where a decline is shown to judges.
- R3-users (p.16, R3): The plan gives a user-visible error rate, not a count of user-visible failures or users affected.
- R3-J1-count (p.16, R3): The Decide card lists error rates and retry numbers; the user-visible request count per affected service/route is not on it.
- R3-J2-counters (p.16, R3): The factor is shown; the source counters are used in a cross-check but are not said to be displayed.
- R3-J4-thr (p.16, R3): The page threshold is not said to be displayed next to the SEV-1 decision.
- R4-autocond (p.17, R4): The guard chain has no reversibility guard, and the idempotency-class guard is only built in Block 4.
- R4-J2 (p.17, R4): No scenario, gate or demo line shows a non-idempotent action being held; the guard is Block 4 only.
- R4-DONT-prev (p.17, R4): The chain re-runs per action, but no rule or test states that prior success is never an input to the safety classification.
- R5-record (p.17, R5): The audit event is specified with before/after values only; actor, justifying evidence IDs and outcome are not listed as fields.
- R5-J1 (p.18, R5): Execution and the History tab are gated, but the action's audit entry is not said to show its evidence.
- R6-8 (p.18, R6): Only A is gated to run the complete chain to closure; the plan does not state the terminal state expected for each of B-H, and fixtures were not available when it was written.
- R6-survive (p.18, R6): Stated as a clause only: no scenario, step or test defines how the monitored service is taken down and what the judge then sees.
- R6-J3 (p.18, R6): No demo step or test for "monitored service completely down"; the R17 kill test stops our own API, not the monitored service.
- AI-logs (p.19, 7): Active only when flags are absent (part1 fixtures); no gate builds it and no screen location is given.
- AI-diff (p.19, 7): Mechanism is concrete, but no gate in §2 or §9 names the intent reading or the AI-intent guard; "surrounding discussion" is not an input.
- AI-owner (p.19, 7): One line; no screen location, no gate, and §5 R2 says entity matching is done in code by normalised labels.
- AI-narr (p.19, 7): "Operator narrative with stated unknowns" has no card in §4 and no gate.
- AI-conf-pct (p.20, 7): The plan shows no percentage but never states the rule; the repo default in AGENTS.md ("Include `confidence`") could put a model-stated number on screen.
- S8-preserve (p.20, 8): No statement or test that observations are immutable once linked.
- S8-evlinks (p.20, 8): Events are append-only, but nothing says evidence links survive re-attribution, correction or reopen.
- S8-unknown-review (p.20, 8): 404 and Invalid(guardrail) reject the unknown ID, but the plan does not say the referencing record is reported as unknown and kept in NEEDS_REVIEW.
- S13-A4 (p.28, 13-A/R2): The discriminator is named only under R10 (Block 5) and only for the corrected reading (pending_overflow counts the 503s); A's cause card at Gate 2 has no slot for the distinguishing metric or its leading-indicator relation.
- S13-D1 (p.28, 13-D/R3): The two raw counters feed a cross-check, but the Decide card lists only derived retry numbers; nothing says the counter values themselves are displayed.
- S13-E2 (p.28, 13-E/R3): No severity mapping is written: only SEV-1 (ladder tier) is defined, so nothing yields SEV-2 for a zero-burn pod failure.
- S13-E4 (p.28, 13-E/R3): Blast radius is modelled as services and routes along call direction; there is no replica-level scope to show one pod of six.
- S13-G2 (p.28, 13-G/R4): Escalation is covered, but the 'controller evidence' has no stated content and the contention is only predicted: `direct_apply` is refused before any revert is observed.
- S13-X1 (p.29, 13/R1): Runtime exclusion changes are promised in §1, but the Observe card lists only objective and window as editable and no gate checks an exclusion toggle.
- S13-X3 (p.29, 13/R6): Persistence is implied by the Postgres event store, but no Postgres data volume is named and no gate, test or demo step restarts the stack and checks the budget figure.
- S13-X5 (p.29, 13/R2): Rule 4 downgrades anything short of full evidence to 'correlated with'; no rule says when a change with zero supporting evidence is shown as unknown (`Declined`) instead of as a correlated candidate.
- S13-X6 (p.29, 13): Editable inputs and the changed intent reading are described, but no gate, test or demo line builds or checks an edit-and-rerun, and cassette replay cannot answer an edited input.
- 14A-worker (p.30, 14A): The worker is specified for outbox saga steps; the plan never states that the analysis pipeline or agent loop is queued and run there instead of in the API process.
- 14A-restart (p.30, 14A): Same gap as S13-X3: no named Postgres volume and no restart check in any gate or test.
- 14A-rolling (p.30, 14A): Deliberately not built: §12 lists it as 'proposed' (stretch scope).
- 14B-dash (p.30, 14B): The services table is specified with all five columns, but no gate, block or timeline row builds it.
- 14B-ops (p.30, 14B): The strip has worker heartbeat and queue age; queue depth is absent and no block builds the strip.
- 14B-self (p.30, 14B/R13): Self-telemetry is planned for Block 5 but nothing displays the platform's own request rate and latency; the separate platform page is cut from the UI.
- 14B-alertdef (p.30, 14B/R13): Fire/clear history is planned, but the per-alert condition, observation window and recovery condition are not defined or displayed.
- 14B-alert3 (p.30, 14B/R13): The self-heal guard always refuses `direct_apply` and cannot be overridden, so no platform action is ever applied and reverted; the drift detector has nothing to observe and alert 3 cannot fire or clear.
- 14C-failover (p.31, 14C): The automatic switch is stated, but nothing injects a path failure or records the switch, so the failover cannot be shown.
- 14C-failclosed (p.31, 14C/R5): The mechanism is stated (mutating requests return 503 without the audit store) but no block builds it and no test or demo step exercises it.
- 14C-readonly (p.31, 14C): State store and audit trail are the same Postgres: with it down `/readyz` fails on both instances and GETs have nothing to read, so how read-only analysis is served is undefined.
- 14D-roe (p.31, 14D): The generated EVIDENCE.md fields omit 'logs or metrics'.
- 14D-labels (p.31, 14D): The Proof Board label set has no 'measured'.
- 14D-oneplace (p.31, 14D): EVIDENCE.md lists environment, limitations, commit and seed, but not the raw results with timestamps or the dependency versions.
- D12-readme (p.32, 15): The plan says 'required headings' without listing the nine; 'demo roles' and 'attribution' (credits, easily confused with cause attribution in this project) are the likely omissions.
- RC-4 (p.33, 15): Same gap as S13-X3: no named Postgres volume and no restart check.
- RC-5 (p.33, 15): The frozen commit is identifiable (tag, written hash, footer SHA); repository access for judges is not planned.
- FAQ-rev-idem (p.34, 16/R4): The chain has an idempotency-class guard; reversibility is only displayed on the plan, not checked by a guard.
- A2-ts (p.36, App A.2): Rule 6 defines the clock and adapter offsets but not that a row's time is `window.start` plus the integer offset.
- A3-C (p.38, App A.3): The plan keys shed traffic on the RL flag and `mesh_rejected` (rows, spans) and says 'not on 429', but names no metric-path series, where `status: 429` and `envoy_http_local_rate_limited` are the only signals.
- AB-ratelimited (p.39, App B): `x-envoy-ratelimited` is never mentioned; the plan recognises shed traffic by the RL flag and `mesh_rejected` only, while A.5 puts this header on the base-fixture span.
- AB-ejections (p.39, App B): The classifier has the UH mode but does not read the `outlier_detection.ejections_active` series.
- AB-permissive (p.39, App B): PeerAuthentication appears only as a check under UF; PERMISSIVE mode is not a recognised signal (no baseline scenario uses it).
- AD-blast (p.40, App D): Journeys are not part of the plan's blast radius.
- E2-cx (p.41, 17): Recorded as a fact in the research note only; no rule tells the classifier or the Observe card to treat cx_overflow alone as queueing (latency evidence) and not as 503 evidence.
- E3-alone (p.41, 17): Rule 5 lists both fields, but the simulator (rule 18) interpolates one outcome mix over config values with no per-field effect, so a maxConnections-only change would still yield 503s instead of queueing.
- E6-reset (p.41, 17): Stated only in the research note; no rule gives alert 1 a recovery condition (clears when the short window falls below the tier factor) or shows it.
- E7-waypoint (p.41, 17): enforcement_point exists only as a research-note idea; no rule says what changes at a shared waypoint (reporter, owner, scaling effect) and no block builds it.
- E7-urx (p.41, 17): URX appears only as a suffix on the UF connect-failure row; there is no class for retry-attempt exhaustion.
- E8-text (p.41, 17): The fact is recorded, but no adapter step parses a TEXT access-log line into response_flags; the plan assumes flags arrive as a field (unchecked, fixtures missing).
- E9-backoff (p.41, 17): Backoff appears only in the research note's controller model; the Gate 2 self-heal guard's predicted-flap text and the §5 R11 reconciler line do not include it.
- R7-M-collector (p.41, R7): Built only if the 16:30 spike passes (and dropped outright with three people); the fallback ships a Collector config labelled "proposed", which ingests nothing. Every other R7 row marked covered depends on this.
- R7-M-tailsampling (p.41, R7): tail_sampling is in the pipeline but no policy is stated, so nothing says error traces are kept.
- R7-J-traceparent (p.41, R7): Only "detector logic on fixture data" is promised; the signal that marks a broken traceparent is undefined and no block or owner builds the detector.
- R7-J-splitsampler (p.41, R7): The note names live Collector metrics for a split sampler, but the plan builds only an unspecified fixture detector and labels the live version "proposed".
- R7-J-exemplars (p.41, R7): No detection rule for dropped exemplars; whether exemplars survive the OTLP path at all is listed as unverified.
- R8-M-lowtraffic (p.42, R8): Named only: the rule (minimum request count, what is reported below it) is undefined, and it must not hide a low-volume merchant at 100% failure.
- R8-J-merchant (p.42, R8): A per-merchant SLI is computed, but no detection trigger or screen element surfaces one merchant failing inside a healthy aggregate (rule 1's triggers omit it).
- R8-J-queueing (p.42, R8): A latency SLI exists, but nothing detects or shows the latency breach as preceding the first 503, and the simulator has no queueing or latency output.
- R9-M-traceid (p.42, R9): Joins are implied ("join failures reported as gaps") but no join key is named; trace_id as the log-to-span key is not stated.
- R10-J-statsmissing (p.42, R10): Gap reporting exists, but no block or test runs the advanced/variants fixtures, and the behaviour when overflow counters are trimmed (attribute on flags or downgrade) is not stated.
- R10-J-http2 (p.42, R10): The classifier accepts upstream_rq_active_overflow, but the HTTP/2 variant (limit in http2MaxRequests, no HTTP/1 pending queue) is never named, mapped to a config field or tested.
- R10-J-waypoint (p.42, R10): enforcement_point is a research-note idea with no rule, block or test behind it.
- R10-J-ejection (p.42, R10): The note says default ejection is partial, but the classifier table has only the full-ejection UH row; there is no partial-ejection finding or discriminator.
- R11-M-ci (p.42, R11): "Check status" is a column in the PR table; nothing says what the check runs, who sets it, or what happens when it fails.
- R11-J-conflict (p.42, R11): §14.4 patches "the single YAML path" and asserts a one-line diff, which conflicts with rule 5 and erratum 3 (two fields); no test creates the conflict.
- R11-J-syncwindow (p.42, R11): A sync-window guard and reconciler exist, but the outcome in a deny window (refuse, wait, or ask for manual sync) is undefined and untested.
- R13-M-metrics (p.42, R13): Only spans are specified; platform metrics are implied by the health strip and "own SLO" but not planned as OTel metrics.
- R13-M-slo (p.42, R13): "Own SLO on the same evaluator" names no indicator, objective or place on screen.
- R13-M-deadman (p.42, R13): Named twice but not designed: who emits the heartbeat, who notices its absence, and what the operator sees.
- R13-J-alert3 (p.42, R13): The drift detector fires alert 3, but rule 8 refuses every direct apply on a self-heal-owned object with no override, so no planned run has a controller revert a platform action; the clear condition is also undefined.
- R13-J-backend (p.42, R13): Degraded labels exist for the audit store (read-only banner) and the Collector outage, but not for a telemetry backend (metrics, logs or traces) being down.
- R17-M-health (p.42, R17): Only /readyz (and /status) are named; there is no separate health (liveness) endpoint.
- R17-J-interval (p.42, R17): inter 2s fall 2 removes a dead instance after two failed checks (up to about 4 s), not within one check interval, and no redispatch is stated for requests sent to it meanwhile.
- R14-M-precision (p.42, R14): The calibration panel shows one "k/n" figure; attribution precision is not defined as its own measure.
- R14-M-reuse (p.42, R14): The plan says a stored correction changes a later decision but not how: no matching key, no point of application, no test.
- R14-J-changed (p.42, R14): No screen element or demo step shows which decision changed and because of which correction.
- S19-tel-live (p.42, 19): The prometheus/loki/tempo live adapters exist only if the 16:30 spike passes; with three people they are removed and labelled "proposed".
- R8-tiers (p.42, R8): The R8 row lists no tiers: the plan never says the 72 h evaluator runs all four ladder tiers (the 3d/6h tier only exists on the 72 h series).
- R8-lowtraf (p.42, R8): Named only: no minimum-volume threshold and no stated result when a window is below it.
- R8-J2 (p.42, R8): The per-merchant SLI is computed, but no alert, detection trigger (rule 1) or screen location shows one merchant failing inside a healthy aggregate.
- R8-J3 (p.42, R8): A latency SLI breach opens an incident, but nothing shows or asserts that it fires before the first 503 (the queueing phase) on the 72 h data.
- R9-join (p.42, R9): Only normalised-label matching is described; joins on trace_id, x-request-id and exemplars are not.
- R10-V-stats (p.42, R10): Rule 4 would downgrade to 'correlated' when counters are absent, but no block or test runs the stats-missing variant (advanced/variants/ is never mentioned).
- R10-V-http2 (p.42, R10): The HTTP/2 variant is never named: classifier and revert are written around http1MaxPendingRequests, and there is no test.
- R10-V-ambient (p.42, R10): A config field is noted in the research section only; it is in no rule, block or test.
- R10-V-eject (p.42, R10): Research note only: no classifier rule or test separates partial ejection from full ejection (UH).
- R11-ci (p.42, R11): A check status is stored on the PR, but nothing says what check runs or what sets it, so the CI step has no content.
- R11-comp (p.42, R11): No step has a named undo: the plan says compensations run in reverse without listing what each step's compensation is.
- R13-otel (p.42, R13): Only spans are planned; the platform's own metrics and logs are not mentioned, and the default lite profile has no backend to receive any of it.
- R13-deadman (p.42, R13): Named twice, never defined: no heartbeat emitter, no independent watcher, no firing condition.
- R13-J2-backend (p.42, R13): Labels exist for audit-store loss and a Collector outage; no labelled degraded mode is stated for a metrics, logs or traces backend being down.
- R17-health (p.42, R17): /readyz reflects the database only (by design) and no health/liveness endpoint is named; other dependency state sits on /status.
- R14-prec (p.42, R14): The panel shows a single k/n figure; attribution precision is not defined as its own measure.
- R14-abst (p.42, R14): Not named or defined anywhere in the plan.
- R14-evid (p.42, R14): Evidence-path validity is not named or defined anywhere in the plan.
- R14-reuse (p.42, R14): Corrections are stored (Gate 3), but nothing says how a later incident finds one and applies it.
- R14-J1 (p.42, R14): Stated as an outcome only: no scenario pair, no screen element showing the change, and it is in neither the demo nor the judge walk.
- P19-tel-live (p.42, 19): prometheus/loki/tempo adapters are listed but depend on the 16:30 spike; no block names building the three query adapters, and the three-person rule removes them.
- P19-rsn-fault (p.42, 19): The fault adapter exists, but the plan never says it replays fixtures/agentic/llm-faults.json.
- P19-T-contract (p.43, 19): 'Against both adapters' has no second adapter for single-adapter ports and fails for telemetry ports if live adapters are cut; no owner or block.
- P19-T-chaos-c (p.43, 19): The chaos test stops only the worker; killing the Collector mid-incident is not in it.
- P19-T-chaos-l (p.43, 19): The Unavailable path is designed, but the chaos test does not kill the LLM adapter mid-incident.
- P19-T-chaos-dup (p.43, 19): The test asserts only that queued work resumes; there is no exactly-once assertion on action effects.
- P19-state (p.43, 19): A transition table checked at run time is stated; nothing says status can only change through one transition function, so 'by construction' is not shown.
- P19-saga-rev (p.43, 19): 'Compensations in reverse' is asserted, but no test or demo forces a mid-saga failure to show the order.
- P19-outbox-notif (p.43, 19): Outbox rows are defined per saga step; the plan does not say notifications go through the outbox.
- P19-cb-all (p.43, 19): One line names breaker, bulkhead and retry budget; there are no parameters, no retry-budget definition, and no block builds the wrapper.
- P19-cb-isol (p.43, 19): Bulkhead isolation (a separate timeout and concurrency limit per adapter) is not specified or tested.
- R15-L0-def (p.44, R15): The kill switch is described as stopping the running agent; nothing says every incident (including new ones) runs at L0 while it is on, or which tools remain at L0.
- R15-H-rec (p.44, R15): A reason is required only for approve, edit and reject; person, role, time and rationale are not stated for confirm/correct, takeover, autonomy change, kill switch and close.
- R15-H-edit (p.44, R15): Rule 12's event list has no plan-edit event, and nothing says a plan edit is written to the corrections table.
- R15-H-takeover (p.44, R15): An event name only: no screen control, no behaviour (what stops, who issues the next step) and no block.
- R15-H-kill (p.44, R15): The plan stops the running agent at step N; it does not say every open incident drops to L0 within one step, or what happens to approved steps already queued.
- R15-timeout (p.44, R15): One sentence and an event name: no timeout value or clock (scenario or wall), no block builds it, and no test shows that nothing executes.
- R16-in-data (p.44, R16): 'Untrusted text' is not enumerated: PR text and span attributes are never named, and the Lab varies only the commit message and a log line.
- S21-N-blast (p.45, 21): Routes appear in the blast-radius list, but the latency SLI is not stated to be evaluated per route, which N needs to limit the radius to two routes.
- S21-O-one (p.45, 21): Root-candidate logic sits in the research notes; no rule groups 15 service alerts into one incident (rule 1 opens an incident per trigger).
- S21-P-insuff (p.45, 21): Rule 4 downgrades to 'correlated with - review requested'; no rule says when the result is Declined / insufficient evidence, so P can come out as a weak attribution.
