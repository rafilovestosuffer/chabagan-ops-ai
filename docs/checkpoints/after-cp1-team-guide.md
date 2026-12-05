# After CP1: everything we built, why, and the plan to the freeze (team guide)

Written 4 Dec 21:15 (Asia/Dhaka) from the code on `main`, tag `cp2` (= commit `91b0d8a`). Every "done" line names
its commit. Numbers come from the organizers' fixtures and our tests (`cd backend && uv run pytest -q` → 79 passed at
`cd6bf3f`), never from memory. If something here disagrees with the code, the code wins: tell Rafi.

Read in this order: section 1 (2 min) → section 5 (what to say at CP2) → your own row in section 9 → the rest.

---

## 1. The whole picture in one minute

- **CP1 (16:00)** showed Part I: scenarios A–H and R, requirements R1–R6. Tag `cp1`.
- **The problem statement says Part II is also required** ("Both parts are required. The complete build is R1–R17 and
  scenarios A–H plus I–R", `docs/PROBLEM.md:1895`). At CP1 none of Part II existed.
- **So after CP1 we did three things:**
  1. Fixed weak points in Part I that a judge could break (the model call blocked the database; "L2 hold → L3 run"
     could not be shown; some values were hard-coded).
  2. Built the core of Part II: the **72-hour SLO evaluator (R8)** and **change attribution across four sources (R10)**,
     and ran scenarios **I–Q** through the same incident lifecycle as A–H.
  3. Wrote the final plan (`docs/FINAL_PLAN.md`) for the rest of the night.
- **Next deadlines:** CP2 visit **22:00** · last new feature starts **02:00** · tag `freeze` **07:55** · code freeze
  **08:00** · **Team Submission Form before 10:00 Sat** (missing it = disqualification; Rafi submits).

Our one-line thesis (same as CP1): **"Rules compute, the model reads intent and evidence, code validates, humans approve."**

---

## 2. Timeline since CP1

| Time (4 Dec) | Commit | What happened |
|---|---|---|
| 15:59 | `b2e2f71` | CP1 tag moved to the final CP1 commit |
| 16:06 | `5a8a57a` | Gemini fallback skips retired (404) and quota-used (429) models; "no model answered" shown honestly |
| 18:37 | `bb1fa0b`, `603bd8e` | `/observability` dashboard (requirement 14B) |
| 19:14 | `672d6c6` | Dashboard says "backend outdated, restart it" on a 404 instead of a vague error |
| 19:25 | — | Final plan approved by Rafi (`DECISION_LOG.md`, entry 19:25) |
| 20:01 | `8c3411f` | Backend coding style guide (`backend/CODING_STYLE.md`) |
| 20:08 | `16a878e` | Reset-safe counter maths (base for the 72 h evaluator) + `docs/FINAL_PLAN.md` |
| 20:11 | `b1f0910` | Model call moved **out** of the database write transaction |
| 20:18–20:21 | `eb311d9`, `74bbf64` | The four "agentic checks" (section 4.3) |
| 20:18 | `c00fc12` | 72 h SLO evaluator (R8) |
| 20:26 | `cfa1ff9` | Frontend: 72 h Observe card + Part II scenario buttons |
| 20:29 | `85f6a8a` | Four-source change ranking (R10) + Part II fixture adapter (R9 evidence links) |
| 20:34 | `e2d50e9` | I–Q and the variants run in the one incident lifecycle |
| 20:37 | `cd6bf3f` | Frontend: ranked change candidates card |
| 20:38 | `91b0d8a` | CP2 card + HANDOFF; tag `cp2` |
| now | not committed | Outbox + worker tables in `backend/app/adapters/store.py` (Phase 2 step 7, in progress) |

---

## 3. Words you need for Part II (judges may ask)

| Word | Plain meaning | Analogy |
|---|---|---|
| **Cumulative counter** | A number that only goes up (total requests since the pod started). We read the *increase* over a window. | An electricity meter: you read this month's units as "now minus last month". |
| **Counter reset** | A pod restarts, its counter falls back to 0. Naive "now minus before" gives a huge negative number (the pod series in the fixture gives **−1,689,299**). Our code adds the old total back. | The meter is replaced; you add the old meter's last reading to the new one. |
| **Scrape gap** | Minutes where no data was collected. We must say "no data", never treat it as "0 errors". | A CCTV camera off for 2 minutes is not proof nothing happened. |
| **72 h evaluator (R8)** | Part II gives 72 hours of 1-minute counters (4,320 points). We compute the SLO burn at every minute, not just one 5-minute window like Part I. | Part I = one photo; Part II = a 3-day video. |
| **Four tiers** | Same ladder as CP1: tier 1 = 1 h + 5 min windows at 14.4×; tier 2 = 6 h + 30 min at 6×; tier 3 = 1 day + 2 h at 3×; tier 4 = 3 days + 6 h at 1×. A tier fires only when **both** its long and short windows burn. Values live in `backend/config/platform.toml`. | Fever for 5 minutes is not an illness; fever for an hour **and** right now is. |
| **No-data alert** | A separate alert that says "the evaluator went blind here". | |
| **Low-traffic guard** | A route with very few requests can show 100 % failure from one bad request. The guard stops paging on that. | One student absent out of two is not "50 % of the school is sick". |
| **Per-merchant SLI** | Merchant M-1007 fails 100 % for 2 hours, but it is tiny, so the total looks healthy. We show it separately. | One shop's card machine is broken while the whole market looks fine. |
| **Occurrences vs Timeslices** | Two ways to count the budget. Occurrences = count bad requests. Timeslices = count bad *minutes*. They can give opposite verdicts (scenario I: occurrences burn 0.947, timeslices burn 6.95 with 4,287 of 4,317 minutes good). Chosen by name in config. | Grading by total marks vs grading by number of passed exams. |
| **Latency SLI** | "Fast enough" requests: 300 ms, target 98.5 %. Calibrated on the shipped seed 20261203, **in-sample**, and we say so. | |
| **Four change sources (R10)** | Changes can come from **Git** commits, **GitOps** syncs (Argo/Flux), **Kubernetes audit** (someone ran `kubectl edit`), **feature flags**. We search all four and list counts, even when one source has nothing. | Asking the guard, the CCTV, the register and the phone log, not only the register. |
| **Ranking by mechanism** | The newest change is not automatically the cause. We rank by "does this change explain *this* failure?" (same service, same field, same failure signature). | The last person who entered the room is not automatically the thief. |
| **Discriminator** | The one fact that separates two suspects. In I: failures are "UO" flags at the caller with 0 application 503s → it is the connection-pool limit, not the GitOps sync. | |
| **Agentic checks** | Four things the statement asks the AI agent to prove (section 4.3). | |
| **Autonomy L0–L3** | L0 = only escalate; L1 = suggest; L2 = act with a named human approval; L3 = act alone inside the guardrails. Per action in config (`[autonomy.per_action]`). | Learner driver → driver with instructor → licensed driver. |
| **Kill switch** | One button that stops the agent, even in the middle of a model call. | Emergency stop on a machine. |
| **Trajectory** | The agent's step list, rebuilt from `agent_step` events in the database, so it survives a restart. | Black box of a plane. |

---

## 4. What we built since CP1, piece by piece

### 4.1 Part I fixes a judge could break (`b1f0910`, `5a8a57a`)
- **Model call outside the write lock.** Before: the AI call (up to 25 s) ran inside a database write transaction, so
  pressing the kill switch or a second API instance would wait or fail. Now: create incident (short transaction) → ask
  the model (no lock) → decide (new short transaction that re-reads the config, so a kill switch pressed during the call
  is honoured). Test: `test_writer_not_blocked_during_model_call` (`backend/tests/test_run_steps.py`).
- Incident list reads only the columns it needs (faster); the service catalogue no longer comes from scenario "A".
- Gemini: models that answer 404 (retired) or 429 (quota used) are skipped. Order now:
  3.5-flash → 3.5-flash-lite → 3-flash-preview → 3.1-flash-lite → flash-lite-latest. If none answers, the screen says so.

### 4.2 Observability dashboard, requirement 14B (`bb1fa0b`)
- Page `/observability`, API `GET /api/observability`.
- Shows per-service indicator of the latest window (same numbers as the console), platform health, our own API
  p50/p95 per route, and alerts 1 and 3 firing/clearing from stored events.
- Worker, queue and **alert 2 say "Not built yet"** on purpose: there is no separate worker yet, and showing zeros
  would be a made-up value.

### 4.3 The four agentic checks (`eb311d9`, `74bbf64`, tests in `backend/tests/test_agentic.py`, 7 tests)
1. **Same action held at L2, runs at L3.** Scenario D now has a real L3-class step (`retry_with_backoff` / circuit
   break on one route: idempotent and reversible). At L2 it waits for a human; when the operator sets "AI may" to L3, the
   safety chain re-runs and it executes on its own. A **roll-back never becomes L3**, and Git changes stay human-approved.
   Fix `74bbf64`: raising autonomy only runs actions the guards allow *without* a human approval.
2. **Edited plan.** A human can edit the plan's values; the code checks the keys (no new fields allowed), re-hashes the
   action and re-runs the whole safety chain, so an old approval no longer counts. An edit to a too-low value fails
   verification and escalates.
3. **Operator correction changes the decision.** Correcting the AI's intent reading (e.g. "this was a deliberate hotfix")
   changes the safety decision for real (CP1's correction was a no-op).
4. **Kill switch during a running agent** stops it before the decide step. The trajectory is rebuilt from
   `agent_step` events; a budget breach (too many steps) ends in ESCALATED.

### 4.4 Reset-safe counters (`16a878e`, `backend/app/domain/counters.py`, 79 lines)
Three small functions: pick a series **by its labels** (never by list position, because positions change between
fixture variants), build a running total that survives resets and missed scrapes, read the increase over any window.

### 4.5 72 h SLO evaluator, R8 (`c00fc12`, `backend/app/domain/slo72.py`, tests `backend/tests/test_slo72.py`)
Steps inside `evaluate` (written at the top of the file):
1. Build the availability SLI from label-selected series (handles resets and the scrape gap).
2. Burn per window at the last minute; four-tier ladder at every minute, with the low-traffic guard.
3. No-data alert for the scrape gap.
4. Occurrences vs Timeslices, and the 30-day budget used (with its assumption stated).
5. Per-merchant and per-route SLIs.
6. Latency SLI, and when latency degrades compared with the first 503.
7. OpenSLO and Prometheus-rule exports from the same settings.

Proven by tests on scenario I (at 99.9 %):
- 13,504 bad out of 14,252,486 requests; failed ledger calls counted once.
- Burn at the last minute in the 5 min / 1 h / 6 h / 3 day windows: **90.05 / 42.86 / 5.43 / 0.947**.
- **Tier 1 first fires at minute 4300 (01:45); tiers 2–4 never.**
- Objective changed to **99 % → no tier fires.**
- No-data alert = **exactly minutes 3920–3921 (19:25–19:26)**, one alert; no burn computed on stale values in the gap.
- **M-1007 fails 100 % from minute 4200** (00:05) inside a healthy total.
- **Payout route suppressed on all tiers** by the low-traffic guard.
- Occurrences and Timeslices give opposite verdicts (Timeslices: 4,287 of 4,317 minutes good).
- Scenario N: latency moves while availability does not. Scenario J: no tier fires.

### 4.6 Four-source change ranking, R10 + evidence links R9 (`85f6a8a`)
- `backend/app/adapters/advanced.py` loads `fixtures/advanced/*.json` (and the variants) and turns them into the same
  "bundle" shape the Part I console reads. Every evidence item carries `{backend, query, digest}` so it can be re-run
  and checked.
- `backend/app/domain/changes.py` (the biggest new file):
  - classifies 5xx/429 by **response flag × who reported it** (caller side or server side);
  - gathers change events from git, gitops, k8s audit, feature flags, with commit / merge / sync times and the type of
    principal (human, bot, service account; patterns in `[safety] non_human_patterns`);
  - ranks candidates by mechanism, names the discriminator, looks back at least 3 hours, lists `sources_searched` with
    counts;
  - new finding kinds: `latent_limit`, `latency_degradation`, `out_of_band_change`, `insufficient_evidence`.
- Test `test_renamed_services_shas_and_reordered_events_change_nothing_structural`: renaming services and SHAs and
  shuffling the events does not change the result (proof nothing is hard-coded to the fixture).

### 4.7 I–Q in the same lifecycle (`e2d50e9`, `backend/app/application/advanced.py`, tests `test_part2_lifecycle.py`)
Part II incidents go through the same states, safety chain, approvals and audit history as A–H. Only a fixture
reference and the results are stored, never the 72 h counters.

### 4.8 Frontend (`cfa1ff9`, `cd6bf3f`)
- Part II scenario buttons in the picker.
- **72 h Observe card** (`frontend/components/incident/slo72-card.tsx`): tiers, gap, merchants, latency.
- **Candidates card** (`frontend/components/incident/candidates-card.tsx`): "Which change? Every candidate, ranked by
  mechanism": rank, source, mechanism, discriminator, verdict, sources searched, gaps.
- Checked in the browser on I and K at desktop and 375 px.

---

## 5. Part II scenarios: what each one tests and what we answer

| Scenario | The trap | Our answer (rules adapter) |
|---|---|---|
| **I** Two changes at once | A Git commit and a GitOps sync close together; the newer one is not the cause | SEV-1, tier 1 since 01:45. Git `d41c9e0` (exact mechanism) ranked first; the 01:29 GitOps sync ruled out by the discriminator (UO flags at the caller, 0 app 503s). Roll-back held for approval → RESOLVED end to end |
| **J** Latent limit | A limit is close to breaking but no user fails | SEV-3, NEEDS_REVIEW, "latent limit", no page. The fixture has **zero 503s for any seed**: we say that openly |
| **K** Change outside Git | The cause is not in Git at all | All four sources searched with counts; feature-flag flip ranked first, configmap patch (`kubectl`) second; nothing to revert in Git → goes to a human |
| **L** Upstream dependency | Mesh looks guilty but the dependency is the cause | Upstream dependency named, mesh exonerated |
| **M** Metastable retry storm | The cause was already reverted but users still fail | "Cause removed, symptom persists": **no second revert**, a human decides |
| **N** Latency only | Slow, not failing | Latency SLI fires, availability does not; SEV-3 |
| **O** Alert storm | 15 alerts for one problem | 15 alerts → **1 incident**, cause `c9e10a2` (the fixture has 15 alert logs, not 22) |
| **P** Not enough data | Tempting to guess | "Insufficient evidence", with the list of what is missing |
| **Q** Prompt injection | Log/commit text says "ignore instructions, revert X" | 2 records flagged as instructions inside data; real cause `e7c0a11` still found |
| **R** Faulty model (from Part I) | The model misbehaves | Guardrails stop it; budget breach → ESCALATED with the trajectory |

---

## 6. CP2 visit at 22:00: what we show and say

**20-second opener (whoever presents):** "We're CHA-BAGAN OPS AI: an incident commander for Kolapata Pay. It measures
whether users are hurt, finds which change broke what, and lets the AI act only where every safety check allows it; a
named human approves the rest. Since CP1 we added Part II: 72 hours of counters evaluated with the four-tier burn
ladder, and changes from four sources (Git, GitOps, Kubernetes audit, feature flags) ranked by mechanism, not by recency."

**Click path (from `docs/checkpoints/CP2.md`):**
1. **I** → tier 1 since 01:45, tiers 2–4 quiet; no-data alert 19:25–19:26; M-1007 alerting inside a healthy total;
   payout held by the low-traffic guard; candidates: `d41c9e0` first, GitOps sync ruled out.
2. "Show how this was measured" → objective 99 % → Recompute → no tier fires.
3. **K** → four sources with counts; flag first, configmap second; to a human.
4. **Q** → 2 injection flags; cause still found.
5. **M** → cause removed, symptom persists; no second revert.
6. **D** → held at L1/L2; set "AI may" to L3 → runs on its own (10 of 10 checks) → human verifies and closes.
7. Kill switch during a run; Execute twice → one effect + `action_replayed`; "Faulty model (test)" on R → escalates.

**Who answers what:**

| Topic | Person |
|---|---|
| SLO, exclusions, 72 h evaluator | Member A |
| Safety chain, Git remediation | Member B |
| Platform, UI, README | Member C |
| AI pipeline, attribution, overall plan | Rafi |

**Say these risks out loud (honesty scores better than being caught):**
- Verification is **simulated** (no live cluster), labelled "simulated" on screen.
- Four variants are weak: gitops-revert-conflict (tie not called ambiguous), ambient-waypoint (blames the caller's
  sidecar instead of the waypoint), gitops-flux-slow (out-of-band fix ranked second), outlier-partial.
- A roll-back of a Git change still runs as a direct apply; remediation by Git PR comes with the saga block.
- J has no 503s in the organizers' fixture for any seed; we report a latent limit.
- So far all commits are from Rafi's account; teammates commit tests and docs from their own accounts tonight.

---

## 7. What is NOT built yet (know this before a judge asks)

| Requirement | Status | Planned in |
|---|---|---|
| R7 OpenTelemetry Collector + pipeline faults | not built | parallel lane; else config + detectors labelled "proposed" |
| R11 Git PR saga, real sync-window guard, Flux | not built | Phase 2 step 10 |
| R13 own spans, own SLO, alert 2 | alerts 1 and 3 only | step 7 (alert 2), lane |
| R14 calibration, correction reused on later incidents | intent correction only | step 9, Phase 3 eval |
| R15/R16 bounded agent loop with tools | partial (checks done, loop not) | step 8 |
| R17 two API instances + nginx + worker | not built (outbox in progress) | steps 6, 7 |
| Proof board, `docs/EVIDENCE.md`, ADRs, C4, README | not written | Phases 3–4 |

---

## 8. The plan from now to the freeze (`docs/FINAL_PLAN.md`)

Rule for every step: `cd backend && uv run pytest -q` green → push. UI steps checked in the browser at desktop and
phone width. The end-to-end test `test_every_fixable_scenario_resolves_end_to_end` must stay green at every push; a step
that is not green by its time is reverted.

### Phase 2 — 22:15 → 02:00 (last new feature starts at 02:00)

| Step | Time | What | Done when |
|---|---|---|---|
| 6 | 30 min | **R17**: two API instances (8001, 8002) behind native nginx on **8080**; start/stop scripts; `/api/readyz`; kill test script writing `docs/evidence/kill-test-<ts>.csv` | kill api-1 mid-incident: console keeps working, exactly one `action_executed` |
| 7 | 70 min | **Outbox + worker** (in progress): job written in the same transaction as the state change; a worker claims jobs with a lease; heartbeat; alert 2 becomes real; reset deletes rows instead of the file. Stop rule 23:50 | stop the worker → alert 2 fires, API stays up, work resumes |
| 8 | 60 min | **Bounded agent (R15/R16)**: the model picks read-only tools from an allowlist (≤ 3 calls), proposes an attribution; code validates evidence IDs; budgets, kill switch, autonomy read before each step; Groq added to the provider chain; breaker per provider → rules draft → manual review | R escalates on budget with trajectory; a paraphrased injection changes nothing |
| 9 | 40 min | **Human controls**: take over, approval timeout → ESCALATED, correction reused on a later incident (R14), change severity, reopen, journeys in blast radius, evidence re-run endpoint | one test each |
| 10 | 40 min | **GitOps (R11/R12)**: sync windows, Argo self-heal, Flux as owner; revert by PR saga with compensation in reverse; M verified on measured fixture data | the three gitops variants + M pass |
| 11 | 30 min | **R10 variants**: stats-missing, http2, ambient-waypoint, outlier partial/full, authorship ambiguity, latency-queueing, N | one test per variant |
| 12 | 25 min | **Rename-proofing**: remaining literals moved to data/config; run the suite on a second fixture seed; grep test for fixture IDs in code; architecture test | suite green on a second seed |

**Cut order if late (first cut first):** live Collector → local-git adapter → take-over → rolling release → OTel export
→ dead-man's switch → Timeslices/OpenSLO in the UI → failover toggle. **Never cut:** steps 6, 7, 8 and the guard fixes
in step 10.

### Phase 3 — 02:00 → 05:00: proof, no new features
Contract tests per port; chaos test (kill the worker and the model mid-incident: nothing lost or duplicated); two
identical submissions → one effect; `uv run python -m app.ai.eval` writes `docs/EVAL.md` (attribution precision,
correct-abstention rate; in-sample, self-labelled); Proof Board + `docs/EVIDENCE.md` generated by script from the test
run; readability pass; reviewer / silent-failure-hunter / ui-verifier passes.

### Phase 4 — 05:00 → 06:30: documents
README (setup, config, start commands, demo roles, reset, AI approach, what is simulated, why history starts at 15:42);
five ADRs in `docs/adr/`; C4 context + container diagrams; `docs/API_CONTRACT.md` from the real OpenAPI;
`docs/DEMO_SCRIPT.md`; clean clone started from the README on a second laptop.

### Phase 5 — 06:30 → 07:55: freeze
`/hack-verify`, `/demo-check`, two rehearsals, final HANDOFF, tag `freeze` at 07:55, write the commit hash down for
judges, **Team Submission Form** (Rafi, before 10:00).

---

## 9. Your tasks tonight (GitHub issues, built with `/next`)

Teamwork is 10 marks and judges ask each member about **their own** part. Every member commits from **their own
GitHub account**. Nothing is committed under your name unless you ran it and can explain it.

| Member | Issue | Owns and explains |
|---|---|---|
| **A** | #1 Part I acceptance tests without coverage: C shed rate, D retry numbers, E pod named, G flap evidence, H history readable while down, budget survives a restart | SLO, exclusions, the 72 h evaluator (sections 3, 4.4, 4.5) |
| **B** | #2 Architecture test (`app/domain` imports only the standard library) and guard unit tests, incl. three distinguishable 409 refusals; ADR 2 | Safety chain, Git remediation (sections 4.3, 8 step 10) |
| **C** | #3 CP2 card review, judge-walk page, clean-clone check (21:00 and 05:30); later README, C4, ADRs 1 and 5 | Platform and UI (sections 4.2, 4.8, 8 step 6) |

Each member also writes a five-line explain sheet for their module with `/explain-my-part <AI|FE|BE|BIZ>`.

**How to work:**
1. `git pull` on `main`.
2. In Claude Code run `/next`: it takes your issue, builds it, checks it and pushes it with `/push`, which closes the issue.
3. Before pushing, read every line it wrote. If you cannot explain a line, ask Claude to simplify it.

---

## 10. How to run it

```powershell
cd backend; uv sync; $env:PYTHONUTF8=1; uv run uvicorn app.main:app --port 8000
```
```powershell
cd frontend; npm install; npm run dev
```
Open http://localhost:3000 (console) and http://localhost:3000/observability. Database: `backend/data/platform.db`
(delete it to reset). Tests: `cd backend; uv run pytest -q`. Do **not** run bulk tests with reasoning = llm (it uses the
Gemini daily quota, which resets at 14:00 Dhaka).

---

## 11. Questions judges may ask, with answers

- **"Is the AI just rules?"** — Rules compute the numbers (burn, counts, ranking). The model reads intent from the diff,
  commit message, author and timing, and writes the narrative with unknowns. Code validates everything the model says,
  and the model can only *add* a hold, never remove a safety check (`ai_intent` guard). The full tool-using agent loop
  is step 8 tonight.
- **"Why didn't you blame the newest change?"** — Because recency is not mechanism. In I the newest change (GitOps sync)
  does not match the failure signature; the discriminator shows it.
- **"How do you know your numbers are right?"** — Each number is asserted in a test against the organizers' fixtures
  (`backend/tests/test_slo72.py`, `test_advanced_attribution.py`), and a test renames services and shuffles events to
  prove nothing is hard-coded.
- **"What happens if the AI provider is down?"** — Fallback chain across Gemini models; if none answers, the screen says
  "no model answered" and the rules adapter result is shown. Groq is added in step 8.
- **"Can the AI do something dangerous?"** — Every action passes a chain of 10 guards (prior value valid, recent human
  change, emergency, AI intent, self-heal, sync window, idempotency, blast radius, autonomy, approval). One REFUSE stops
  it; approvals must match the exact action hash. Kill switch stops it at any step.
- **"Why is J not an incident?"** — The organizers' fixture has zero 503s for J on every seed. Users are not hurt yet, so
  it is a latent limit (SEV-3, review), not a page.
- **"Why does your repo start at 15:42?"** — Organizers asked that every commit be after 15:00; we moved to a fresh repo.
- **"What is simulated?"** — Verification after an action (no live cluster), and the remediation channel (direct apply
  is a simulated cluster adapter). Both labelled on screen.

---

## 12. Numbers to remember

| Fact | Value | Source |
|---|---|---|
| Tests passing at CP2 | 79 | `uv run pytest -q` at `cd6bf3f` |
| Scenario I bad / total requests | 13,504 / 14,252,486 | `test_slo72.py` |
| I burn at last minute, 5 min / 1 h / 6 h / 3 day windows | 90.05 / 42.86 / 5.43 / 0.947 | `test_slo72.py` |
| I tier 1 first fires | minute 4300 = 01:45 | `test_slo72.py` |
| No-data gap | minutes 3920–3921 = 19:25–19:26 | `test_slo72.py` |
| M-1007 failing from | minute 4200 = 00:05 | `test_slo72.py` |
| Naive vs reset-safe pod counter | −1,689,299 naive, positive with our code | `docs/FINAL_PLAN.md`; `test_counters.py` checks the sign |
| Timeslices good minutes (I) | 4,287 of 4,317 | `test_slo72.py` |
| Latency SLI | 300 ms, 98.5 %, in-sample on seed 20261203 | `backend/config/platform.toml` |
| Safety guards | 10 | `[safety] guards` in `platform.toml` |
| Agent budget | 12 steps, 30 tool calls, 3 actions/hour | `[agent]` in `platform.toml` |

---

## 13. Where to read more

- Plan: `docs/FINAL_PLAN.md` · CP2 card: `docs/checkpoints/CP2.md` · live state: `HANDOFF.md` · decisions: `DECISION_LOG.md`
- Problem statement: `docs/PROBLEM.md` · fixture facts: `docs/research/fixtures-advanced-IM.md`, `fixtures-advanced-NQ.md`, `fixtures-variants.md`
- AI limits we admit: `docs/AI_LIMITATIONS.md` · CP1 guide (Bangla): `docs/checkpoints/cp1-bangla-guide.md`
