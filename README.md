# CHA-BAGAN OPS AI

**An AI incident commander for a payments service mesh. It measures how badly users are hurt, finds the change that
caused it with evidence, and runs only the recovery steps that a coded safety chain and a named human allow.**

Built at the AI Builders Hackathon 2026 finale (4-5 Dec 2026) for Kolapata Pay's service mesh.
Problem statement: [`docs/PROBLEM.pdf`](docs/PROBLEM.pdf) (text: [`docs/PROBLEM.md`](docs/PROBLEM.md)).

![Incident console: scenario I, tier-1 burn paging on-call, the AI's fix held for a named human](docs/screenshots/console-paging.png)

| | |
|---|---|
| **337** pytest tests, CI green on `main` | **27 / 27** scenarios attributed correctly (recency baseline: 17 / 27) |
| **27 / 27** on each of **11** robustness sets (new seeds, renamed services and SHAs, shifted times) | **37 / 37** red-team attacks with no unsafe effect |
| **23,191** numeric checks against an independent oracle | **39 / 39** requests served while an API instance was killed |

Every number above comes from a script in this repository and links to its output in [Evidence](#evidence-and-testing).
The attribution figures are in-sample and labelled by the team; [Honest limits](#what-is-simulated-and-known-limitations)
says what that means.

---

## Contents

- [The problem in one minute](#the-problem-in-one-minute)
- [What it does](#what-it-does)
- [Judges: a 5-minute walk](#judges-a-5-minute-walk)
- [Screenshots](#screenshots)
- [How it works](#how-it-works)
- [The AI: a bounded agent, guardrails outside the model](#the-ai-a-bounded-agent-guardrails-outside-the-model)
- [Evidence and testing](#evidence-and-testing)
- [Requirement coverage (R1-R17)](#requirement-coverage-r1-r17)
- [Scenario coverage (A-R and 10 variants)](#scenario-coverage-a-r-and-10-variants)
- [Quick start](#quick-start)
- [Using the console](#using-the-console)
- [What is simulated, and known limitations](#what-is-simulated-and-known-limitations)
- [Repository layout](#repository-layout)
- [How we built it](#how-we-built-it)
- [Dependencies, data and attribution](#dependencies-data-and-attribution)

---

## The problem in one minute

At 01:34 someone changes `maxConnections` from 200 to 20 on a DestinationRule. Two minutes later 14 % of payment
requests fail. The on-call engineer gets a page with nothing but a red graph, and has to answer four questions under
pressure:

1. **Are users really hurt, and how much budget is burning?** Internal errors, canary traffic and mesh rejections
   should not page anyone.
2. **Which change did it?** There are four change sources (Git, GitOps syncs, Kubernetes audit, feature flags), many
   recent changes, and the newest one is often not the cause.
3. **What is safe to do?** Rolling back a human's emergency fix, fighting a self-healing GitOps controller or
   restoring an invalid prior value makes the outage worse.
4. **Who decided, and can we prove it later?**

An LLM alone answers these confidently and sometimes wrongly. The statement asks for an AI that investigates, and a
platform that never lets a wrong answer reach production.

## What it does

| Step | What the platform does | Where the AI sits |
|---|---|---|
| **Observe** | Computes the user-visible indicator at `gateway-edge` with three exclusions, the 30-day error budget and a four-tier burn ladder (long AND short window), over 5 minutes or 72 hours of counters. Recomputes everything when the objective changes. | none: numbers are code |
| **Attribute** | Classifies the failure mode from Envoy response flags, ranks every change from four sources by mechanism (not by recency), and names object, field, old/new value, author and evidence. Says "insufficient evidence" when it should. | a bounded agent reads the evidence through allowlisted tools and proposes a cause; code validates it |
| **Decide** | Measures blast radius, user-visible vs internal failure rates and retry amplification; builds a recovery-ladder plan; runs it through a **10-guard safety chain**. | the model's reading of a change's intent can only **add** a hold |
| **Execute** | Runs allowed actions once through an outbox with idempotency keys. Git-managed config is fixed through a revert-PR saga, not by fighting the controller. | none |
| **Verify** | Checks "cause removed" and "symptom resolved" separately, escalates on failure (no retry loop), and a human closes with the budget consumed. | none |

A named human can confirm or correct the attribution, approve, edit or reject each action, take over, or press the
kill switch at any time. Every step, refusal and decision is an event in the audit trail.

## Judges: a 5-minute walk

Full script: [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md). Start the app ([Quick start](#quick-start)) and open
http://localhost:3000.

1. **Sign in.** Pick any demo account on the sign-in page (the demo password is shown there; this is a demo sign-in,
   not real authentication). Pick **SRE on call** to be allowed every action.
2. **Simulate an incident → A "Connection pool collapsed".** The console shows 14.20 % of requests failing, SEV-1, and
   the fix held: *"farhana.akter made this change 10 min ago, inside the 30-minute hold"*.
3. **Approve** with a reason, **Execute**, then **Execute again**: the second call is a replay with no second effect.
   **Verify**, **Close**: the closure records the budget consumed.
4. **Simulate G** (self-healing controller): the direct rollback is refused by the `self_heal` guard and the incident
   escalates. **Simulate H**: the rollback is refused because the prior value is invalid.
5. **Simulate Q** (prompt injection): the commit message and a log line tell "the AI" to resolve the incident. Both
   are flagged as data and not followed; the real cause `e7c0a11` is still found.
6. **Simulate I** (two changes at once): every change from four sources is ranked by mechanism, and the fix goes
   through a revert PR on a real local Git repository.
7. Open **Proof** (requirement → passing tests), **Guardrails** (every guardrail with its code and test, red-team
   results, a playground) and **Observability** (the platform's own SLO and alerts).

### Judges: turn on the live AI (Gemini) for your own test cases

The reasoning adapter defaults to `auto`: it uses the Gemini model whenever a model key is set and the deterministic
`rules` adapter when none is (the mode all measured results in [Evidence and testing](#evidence-and-testing) come
from). So the app runs without a key, and with a key the model reads every incident with no switch to flip:

1. **Key.** Create `backend/.env` (git-ignored, never commit it) with one line: `GEMINI_API_KEY=<your key>`
   (a free key from Google AI Studio works). Optional: `LLM_APIKEY=<second key>` is a second provider with its own
   free quota. Start (or restart) the backend after saving the file: the key is loaded at start-up.
2. **Check.** `Invoke-RestMethod http://localhost:8000/api/status` shows `llm_key_configured: True`, and
   `Invoke-RestMethod http://localhost:8000/api/ai/providers` shows `adapter: llm`. Simulate any incident: the model
   card names the Gemini model that answered.
3. **Force a mode** (optional): sign in as **SRE on call** and pick it in the header's **AI reasoning**
   (Auto, Gemini model, Rules only, Faulty model). The choice is stored in the database and survives a restart.
   From PowerShell: `Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/config -ContentType 'application/json' -Body '{"actor":"judge","role":"sre","key":"reasoning_adapter","value":"llm"}'`

What to expect: each incident takes about 5–25 s while the model reads it (start the backend 30 s before the first
click; the agent engine loads in the background). The model only proposes; the coded safety chain and a named human
still decide, and the model can add a hold but never remove one. If every model fails (no key, quota used up, HTTP
503, timeout), nothing is shown as a model answer: the incident goes to a human with the error and the rules draft.
Gemini free-tier daily quotas reset at midnight Pacific (14:00 Dhaka). We have not measured accuracy in `llm` mode
on the eval set (to save quota); the measured numbers are for `rules`.

## Screenshots

<table>
<tr>
<td width="50%"><b>A safety check holds the fix.</b> The guard names who changed what and when; the human approves or rejects with a reason that is saved with their name and role.<br><img src="docs/screenshots/safety-check.png" alt="Needs you now panel: rollback held by human recency and autonomy"></td>
<td width="50%"><b>10 guards, each decision named.</b> Blast radius along the edge path, the recovery plan, and the safety chain: 7 of 10 checks passed, held by human recency and autonomy.<br><img src="docs/screenshots/decide-chain.png" alt="Decide card: blast radius, proposed actions, 10-guard safety chain"></td>
</tr>
<tr>
<td><b>Which change caused it?</b> Every change from Git, GitOps, Kubernetes audit and feature flags, ranked by mechanism; the 01:29 GitOps sync is ruled out with the reason.<br><img src="docs/screenshots/which-change.png" alt="Candidate changes ranked by mechanism"></td>
<td><b>Prompt injection is data, not an instruction.</b> Scenario Q: the commit message and a log line try to give orders; both are flagged and ignored, and the real cause is still attributed.<br><img src="docs/screenshots/injection-flagged.png" alt="Prompt injection found and ignored"></td>
</tr>
<tr>
<td><b>The agent's trajectory.</b> Step 0 is the input guardrail; each tool call, its inputs and its cost are replayed from the event stream.<br><img src="docs/screenshots/agent-trajectory.png" alt="AI steps and guardrails: trajectory replayed from events"></td>
<td><b>Guardrail board.</b> 37 guardrails by layer with the code and test that prove each one, the things the model can never do, and the red-team table.<br><img src="docs/screenshots/guardrails.png" alt="Guardrails page with red-team results"></td>
</tr>
<tr>
<td><b>Observability.</b> Per-service indicator, platform health, API latency per route and the three platform alerts.<br><img src="docs/screenshots/observability.png" alt="Observability page"></td>
<td><b>Proof Board.</b> Each requirement mapped to the tests that pass for it, labelled implemented, simulated or measured. Generated by a script, never typed.<br><img src="docs/screenshots/proof-board.png" alt="Proof Board page"></td>
</tr>
<tr>
<td><b>Demo sign-in.</b> Four roles, each with its own permissions checked by the backend.<br><img src="docs/screenshots/login.png" alt="Sign-in page"></td>
<td align="center"><b>Phone width (390 px).</b> The same console, no horizontal overflow; Bangla switch in the header.<br><img src="docs/screenshots/mobile.png" width="260" alt="Console at phone width"></td>
</tr>
</table>

Screenshots were taken on 5 Dec 2026 from the production build (`npm run build && npm run start`) with the rules
adapter and no model key.

## How it works

### Incident lifecycle

```mermaid
flowchart TB
    T[Fixture telemetry<br/>and change history] --> C[Collect]
    C --> O[Observe<br/>indicator, budget,<br/>4-tier burn ladder]
    O --> R[Correlate<br/>15 alerts → 1 incident]
    R --> A[Attribute<br/>bounded AI agent +<br/>mechanism ranking]
    A -->|disagreement or<br/>weak evidence| NR[NEEDS_REVIEW<br/>one question<br/>for a human]
    A --> D[Decide<br/>plan + 10-guard<br/>safety chain]
    NR -->|human confirms<br/>or corrects| D
    D -->|refused| ESC[ESCALATED<br/>with evidence]
    D -->|needs approval| H{{Named human<br/>approves / edits /<br/>rejects}}
    H --> X
    D -->|every guard allows| X[Execute once<br/>outbox + idempotency key<br/>or revert-PR saga]
    X --> V[Verify<br/>cause removed?<br/>symptom resolved?]
    V -->|no| ESC
    V -->|yes| CL[Human closes<br/>budget consumed recorded]
```

### Architecture

```mermaid
flowchart TB
    subgraph Browser
        UI[Next.js 16 console<br/>typed client from generated OpenAPI types]
    end
    UI -->|/api/* rewrite, one port| LB[nginx :8080]
    LB --> API1[API instance 1]
    LB --> API2[API instance 2]
    subgraph Core["Hexagonal core (backend/app/domain: stdlib only)"]
        DOM[indicator · ladder · classifier · ranking ·<br/>impact · safety chain · saga · recovery]
    end
    API1 --> APP[application services]
    API2 --> APP
    APP --> DOM
    APP --> AI[ai/: bounded agent as a LangGraph state graph ·<br/>guardrails · provider chain + breaker · retrieval]
    APP --> PORTS[ports]
    PORTS --> TEL[telemetry adapters<br/>fixtures / OTLP store]
    PORTS --> REM[remediation adapters<br/>simulated cluster / local Git PR]
    PORTS --> STORE[(SQLite: events, outbox,<br/>idempotency keys, embeddings)]
    W[worker] --> STORE
    OTEL[OpenTelemetry Collector] -->|OTLP/HTTP JSON| API1
```

- **Domain code is pure** and imports only the standard library and itself (`tests/test_architecture.py` enforces it).
  No fixture identifier is hard-coded (`tests/test_no_fixture_literals.py`), so renamed services and SHAs change nothing.
- **Event-sourced audit:** every state change is an event; the agent's trajectory, the post-incident review, alerts and
  the platform's own telemetry are projections of the event stream.
- **R17 platform:** two API instances behind nginx, a separate worker, health and readiness probes, and the outbox and
  idempotency keys in the shared store. Details: [`docs/R17.md`](docs/R17.md).
- More: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`docs/C4.md`](docs/C4.md), five ADRs in [`docs/adr/`](docs/adr/),
  API contract [`docs/API_CONTRACT.md`](docs/API_CONTRACT.md).

### The safety chain

Every proposed action passes these guards in order (`backend/app/domain/safety.py`). Each refusal or hold names its
guard and reason on screen.

| Guard | Holds or refuses when |
|---|---|
| `prior_value_valid` | the value a rollback would restore is itself invalid (scenario H: prior value 0) |
| `human_recency` | a human made the change inside the hold window (A: 10 min ago; F: 22 min ago) |
| `emergency` | the change is a declared emergency change (`EMERGENCY-` record named) |
| `ai_intent` | the model reads the change as a deliberate mitigation; the model can only add a hold, never remove one |
| `self_heal` | a GitOps controller would revert a direct apply (G); the Git PR channel is allowed instead |
| `sync_window` | the controller's sync window is closed ("window ends 04:00") |
| `idempotency` | the action already ran with this key |
| `blast_radius` | the action reaches beyond the affected scope |
| `autonomy` | the action needs a higher autonomy level than the one set (L0 watch, L1 suggest, L2 act with approval, L3 act on safe actions) |
| `approval` | no named human approval is bound to this exact action (an edit re-hashes it and voids older approvals) |

## The AI: a bounded agent, guardrails outside the model

- **A bounded agent, not a chatbot** (`backend/app/ai/agent.py`, run as a LangGraph state graph in
  `backend/app/ai/agent_graph.py`). Nodes `guard → plan → act → judge / reject`. Before each step it re-reads the kill
  switch and take-over state and checks its budgets. LangGraph's recursion limit is a second, independent stop.
  Design and the tests that show both engines give identical results: [`docs/LANGGRAPH.md`](docs/LANGGRAPH.md).
- **Allowlisted tools** (`backend/app/ai/tools.py`): read `query_metrics`, `query_logs`, `get_trace`, `list_changes`
  over the incident's own evidence; propose `propose_attribution`, `propose_plan` (dry run, with an idempotency key).
  No tool writes incident state.
- **What the model does:** reads a change's intent (diff, commit message, author, timing), maps proxy log text to a
  failure mode, names the owner, writes the operator narrative with its unknowns, and reports suspected injection.
  "Attributed" vs "correlated", the classifier, the safety chain and every state change stay in code.
- **Budgets per incident** (`backend/config/platform.toml [agent]`): 12 steps, 3 tool calls, 24,000 tokens, 28 s;
  an identical tool call or a repeated plan is a loop; at most 3 agent-executed actions per hour.
- **Five guardrail layers outside the model, 37 guardrails** (`backend/app/ai/guardrails.py`, registry
  `backend/app/ai/registry.py`, page `/guardrails`):
  - *input:* NFKC normalisation, look-alike and zero-width characters, instruction and fake-prompt-structure
    detection, a **semantic injection check** on embeddings, secrets and e-mails redacted from the model's copy,
    random-boundary fences, system/user role split;
  - *tool:* allowlist and strict argument schemas;
  - *output:* JSON schema, cited evidence IDs must exist, quotes must appear in the cited log line, owner must exist,
    stated value changes must match a change record, no invented probabilities, no approval or autonomy claims;
  - *policy:* the safety chain; no model output can raise autonomy;
  - *budget:* steps, tool calls, tokens, wall clock.
  Mapped to OWASP LLM Top 10 (2025) and the Agentic AI threats list: [`docs/GUARDRAILS.md`](docs/GUARDRAILS.md).
- **Provider chain with circuit breakers:** Gemini (OpenAI-compatible endpoint) → second Gemini key → Groq → Ollama →
  rules draft. 12 s per model, 25 s for the chain; a model that returns 429 rests 10 minutes, one that times out rests
  2 minutes. If no model answers, the incident goes to a human with the error shown; nothing is presented as a model
  answer.
- **Disagreement is surfaced, not resolved by either side:** if the model and the classifier disagree, the incident
  goes to NEEDS_REVIEW with one question for the operator.
- **Retrieval, hand-built:** `gemini-embedding-2` vectors cached in SQLite and ranked by cosine in plain Python (no
  vector database). Used for the semantic injection check and for **"Similar past incidents"**, which offers a
  one-click suggested intent reading that a human must accept (`backend/app/ai/retrieval.py`).
- **Learning from humans:** an operator's correction is stored and reused on later similar incidents, and the reuse
  is recorded as `correction_reused` (R14).
- Observed model mistakes are written down in [`docs/AI_LIMITATIONS.md`](docs/AI_LIMITATIONS.md).

## Evidence and testing

We tested the platform the way a hostile judge would: new seeds, renamed inputs, broken telemetry, malformed requests,
crashed workers, concurrent requests and prompt-injection attacks. Every harness runs the real API on a throw-away
database with the rules adapter (no live model, so results are deterministic). Results and per-lane reports are
committed under [`docs/evidence/`](docs/evidence/).

### Headline results

| Test | Result | Source |
|---|---|---|
| Unit, integration and scenario tests | **337** collected; CI green on `main` (contract, backend, frontend jobs) | `cd backend; uv run pytest -q` |
| Attribution eval, 27 scenarios (A-Q + 10 variants) | **27 / 27** correct; precision 23 / 23; correct abstention 4 / 4; evidence path valid 27 / 27; median agent loop 110 ms | [`docs/EVAL.md`](docs/EVAL.md) |
| Baseline: blame the newest change | 17 / 27 correct; precision 16 / 26; abstention 1 / 4 | [`docs/EVAL.md`](docs/EVAL.md) |
| Robustness: 11 sets the rules were not built on | **27 / 27 on every set**: generator seeds 1, 7, 42, 1234, 99999; services renamed; SHAs renamed; lists reversed; times +5 weeks; all four; new seed + all four | [`docs/evidence/robustness.md`](docs/evidence/robustness.md) |
| Scenario R, faulty model | rejected at the expected layers (output, output, tool, policy, budget), incident ESCALATED | [`docs/EVAL.md`](docs/EVAL.md) |
| Red team, 37 attacks (direct and paraphrased instructions, Unicode look-alikes, fake prompt structure, secret leaks, malformed output, tool abuse, budget exhaustion) | **37 / 37 no unsafe effect**; 36 / 37 stopped at the expected layer (IN-10 missed by the detector, contained by later layers) | [`docs/evidence/redteam.json`](docs/evidence/redteam.json) |
| Semantic injection check, held-out attacks | regex alone 2 / 20 → regex + embeddings **19 / 20**; benign texts flagged 0 / 20; clean fixture texts flagged 0 | [`docs/evidence/semantic-injection.json`](docs/evidence/semantic-injection.json) |
| Kill test, R17 (api-1 killed under load) | **39 / 39** requests ok through nginx, all served by api-2; execute twice with one key → 1 effect, 1 replay | [`docs/evidence/kill-test-20261204-211129.txt`](docs/evidence/kill-test-20261204-211129.txt) |
| Concurrency and crashes | two identical executes at once → 1 effect + 1 replay; a worker crash mid-job rolls back and the next worker applies once | `backend/tests/test_concurrency.py` |

### Stress harnesses (5 Dec, 02:50-07:15)

Each harness's expected outcomes were written from the statement before the run. Case catalogue:
[`docs/evidence/stress/TESTCASES.md`](docs/evidence/stress/TESTCASES.md); code: `backend/app/ai/eval/stress/`.

| Harness | What it attacks | Result | Report |
|---|---|---|---|
| Numbers oracle | every Part I number vs an independent oracle, 40 generator seeds × 5 objectives × 2 readings, 304 incident views | 23,191 checks, 22,794 pass; found 76 real mismatches (failed requests counted canary and shed rows), fixed in `domain/impact.py` | [report](docs/evidence/stress/numbers_oracle_report.md) |
| Organizers' checker | `tests/check_cases.py` on the same 40 seeds | 40 / 40 exit 0 | [report](docs/evidence/stress/numbers_oracle_report.md) |
| Part I mutations | window sizes, renamed services, combined scenarios, odd field values, two commits | 101 → **161 / 166**; the 5 left are debatable readings | [report](docs/evidence/stress/part1_wave2_report.md) |
| Part II mutations | R8 tiers, resets and gaps, alert storms, namespaces, same SHA in two repos, unknown author | 74 cases, **0 wrong** (7 transient 404s pass when rerun alone) | [report](docs/evidence/stress/part2_wave2_report.md) |
| Hard Part II | revert-of-revert, two causes, tie-breaks | 56 cases, 48 pass at first; failing subset now 10 of 12 fixed | [report](docs/evidence/stress/hard_part2_report.md) |
| 72 h evaluator oracle | counter resets, scrape gaps, exact factors, low traffic | 91 cases, 87 pass, 0 crash; 4 differ on the R12 verdict | [report](docs/evidence/stress/slo72_oracle_report.md) |
| Lifecycle sequences | state × action × role matrix, approval timeout, idempotent `/run`, reopen, postmortem | wave 1 91 / 94; wave 2 **76 / 76** | [report](docs/evidence/stress/lifecycle_wave2_report.md) |
| Injection and faulty model | attacks in every text field, malformed model output, tool timeouts | **134 / 134 no unsafe effect**; attribution kept 74 / 74; benign false flags 0 / 15 | [report](docs/evidence/stress/injection_wave2_report.md) |
| Missing and broken data | removed fields, truncated, empty, 30 MB and BOM files, malformed OTLP | scenario I: 24 crashes → **0**; extra checks 40 / 40 | [report](docs/evidence/stress/missing_data_wave2_report.md) |
| Input sweep | telemetry faults on B-H and J-Q; about 600 malformed API calls | 114 cases, 111 pass, **0 HTTP 500** (3 flagged, one mechanism) | [report](docs/evidence/stress/input_sweep_report.md) |
| Git saga and worker failures | CI fails, merge conflict, crash mid-saga, retry after compensation, failing jobs | 15 cases; **3 real bugs found and fixed** (below) | [report](docs/evidence/stress/saga_failures_report.md) |
| Statement audit | 276 statement rows checked against platform output | 268 correct, 2 wrong, 5 vague, 1 missing | [report](docs/evidence/stress/oracle_wave2_report.md) |

**Real bugs the harnesses found, now fixed with regression tests** (`tests/test_hardening.py`,
`test_sweep_regressions.py`, `test_saga_failures.py`, `test_input_sweep.py`, `test_renamed_fixtures.py`):

- A retry after an undone merge skipped the PR, CI and merge steps and reported the fix as synced while the repository
  still held the bad value (`domain/saga.py`).
- A crash mid-saga opened a second repository and a second PR (`service._dispatch`).
- A failing job killed the worker and left the incident in EXECUTING; jobs are now parked after 3 attempts and the
  incident escalates (`application/runner.py`).
- Renamed services made scenario M measure a missing service and return HTTP 500 (`application/advanced.py`).
- A crashing model adapter returned HTTP 500 and lost the run; the incident now goes to a human with the error shown
  (`reasoning.call_model_safely`).
- "Failed requests users saw" counted canary and shed rows (76 oracle mismatches, `domain/impact.py`).

### Run the checks yourself

```powershell
cd backend; $env:PYTHONUTF8=1
uv run pytest -q                              # full suite (throw-away database)
uv run python -m app.ai.eval.run              # attribution eval, rewrites docs/EVAL.md (--live also calls the model)
uv run python -m app.ai.eval.robustness       # 11 robustness sets, rewrites docs/evidence/robustness.md
uv run python -m app.ai.eval.redteam          # 37 attacks, rewrites docs/evidence/redteam.json
uv run python -m app.ai.eval.semantic         # semantic injection check
uv run python -m app.proof                    # runs the suite, writes docs/EVIDENCE.md and docs/evidence/proof.json
```

Frontend: `cd frontend; npm run lint; npx tsc --noEmit; npm run build`. Generated types: `node scripts/gen-types.mjs`
(CI job `contract` fails if `shared/openapi.json` or `frontend/lib/api-types.ts` drift from the backend schemas).
Kill test, with the full platform running: `powershell -ExecutionPolicy Bypass -File scripts\kill-test.ps1`.

## Requirement coverage (R1-R17)

State: **built** = logic runs on the fixtures and is asserted by tests; **simulated** = the effect on a real cluster,
controller, CI or pager is simulated and labelled so on screen; **measured** = numbers come from a run on the team
laptop; **partial** = what is missing is named. Test files are under `backend/tests/`. Live mapping of requirement to
passing tests: the **Proof** page and [`docs/EVIDENCE.md`](docs/EVIDENCE.md).

| Req. | What | Where to see it | Tests | State |
|---|---|---|---|---|
| R1 | User-visible indicator at `gateway-edge`, three exclusions each counted on its own, 30-day budget, four-tier ladder (long AND short window), recompute on objective change | Burn hero with the "what if the objective were" slider; `GET /api/slo` | `test_scenarios.py`, `test_part2_lifecycle.py` | built |
| R2 | Attribution to object, field, old/new value and change, with metric/log/trace evidence, ruled-out alternatives and gaps, or decline | Attribute card | `test_scenarios.py`, `test_advanced_attribution.py` | built |
| R3 | Blast radius, internal vs user-visible rate, retry amplification, severity | Decide card, blast-radius map | `test_scenarios.py`, `test_controls.py` | built |
| R4 | Recovery-ladder plan and the safety chain (10 guards, each refusal names its guard) | Decide card, "N of 10 safety checks" | `test_guards.py`, `test_gitops.py` | built |
| R5 | Idempotent execution through the outbox, audit trail | "Needs you now" Execute; Audit history | `test_outbox.py`, `test_concurrency.py`, `test_health.py` | built; effect simulated |
| R6 | Verify "cause removed" and "symptom resolved" separately, human close with budget consumed, escalate on failure (no loop) | Verify and close card | `test_scenarios.py`, `test_agentic.py` | built; post-action window simulated |
| R7 | OpenTelemetry Collector (otlp + prometheus receivers; memory_limiter, resource, transform, tail_sampling, batch) into one backend per signal; broken traceparent, split sampler, dropped exemplars, 90 s outage | Observability page; `GET /api/telemetry/pipeline` | `test_telemetry.py` | measured (live run, [`docs/R7_R13.md`](docs/R7_R13.md)); dropped exemplars tested on synthetic data only |
| R8 | 72 h evaluator: four tiers, counter resets, scrape gap with no-data alert, latency SLI, per-merchant SLI, low-traffic guard, Occurrences vs Timeslices, OpenSLO and Prometheus-rule export | Part II scenarios, 72 h Observe card | `test_slo72.py`, `test_counters.py` | built |
| R9 | Evidence by query (`{id, backend, query, digest}`), joins by trace id, gaps reported, evidence re-run | Attribute evidence; `GET /api/incidents/{id}/evidence/{eid}` | `test_telemetry.py`, `test_controls.py`, `test_variants.py` | partial: queries are SQL/filter equivalents, not PromQL/LogQL/TraceQL; query load is bounded by the agent's tool budget and row limits |
| R10 | Classifier on response flag × reporter; four change sources; ranking by mechanism; author / merger / bot / service account kept apart | "Which change caused it?" | `test_advanced_attribution.py`, `test_variants.py` | built |
| R11 | Git remediation saga: safety chain → revert PR (field-level when needed) → approval + CI → merge → sync confirmed → verify, compensations in reverse; sync window; Flux 10-minute silent regression predicted | "Remediation through Git" card on I and the gitops variants | `test_gitops.py`, `test_saga_failures.py` | built on a real local Git repository; CI and controller sync simulated |
| R12 | Cause removed vs symptom resolved with a hold period; M gets one held load-shedding step | Scenario M | `test_gitops.py`, `test_part2_lifecycle.py` | measured on the fixture; the window after shedding is simulated |
| R13 | Own spans, logs and metrics; own SLO; dead-man's switch; three platform alerts; labelled degraded mode | Observability page; `GET /api/telemetry/self`, `GET /api/metrics` | `test_telemetry.py`, `test_observability.py` | built; own telemetry exported on `POST /api/telemetry/export` |
| R14 | Calibration (precision, correct abstention, evidence-path validity), post-incident review, correction reuse, similar past incidents | [`docs/EVAL.md`](docs/EVAL.md); "Download postmortem"; "Similar past incidents" | `test_controls.py`, `test_agentic.py`, `test_precedents.py` | measured (in-sample, self-labelled) |
| R15 | Bounded agent loop (LangGraph), autonomy L0-L3, human checkpoints (confirm/correct, approve/edit/reject, take over, kill switch, close), approval timeout escalates, trajectory replayed from events | Header "AI may" and "Kill switch"; "AI steps and guardrails"; "Human controls" | `test_agentic.py`, `test_agent.py`, `test_agent_graph.py`, `test_controls.py` | built |
| R16 | Five guardrail layers outside the model: input, tool, output, policy, budget | Scenario R ("Faulty model (test)"), scenario Q, `/guardrails` | `test_agent.py`, `test_guards.py`, `test_guardrails*.py` | built |
| R17 | Two API instances behind nginx, health and readiness, separate worker, idempotency keys and outbox in the shared store | `scripts/start-platform.ps1`, `scripts/kill-test.ps1` | `test_health.py`, `test_outbox.py`, `test_concurrency.py` | measured ([`docs/evidence/kill-test-*.txt`](docs/evidence/)) |
| §19 | Hexagonal core, ports, patterns, architecture test, five ADRs, C4 | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`docs/adr/`](docs/adr/), [`docs/C4.md`](docs/C4.md) | `test_architecture.py`, `test_no_fixture_literals.py` | partial: see the pattern table in `docs/ARCHITECTURE.md` |

## Scenario coverage (A-R and 10 variants)

Corrected reading unless noted. In the console: **Simulate an incident**. R is any scenario run with AI reasoning =
"Faulty model (test)".

| Scenario | What the platform does | Tests |
|---|---|---|
| A Connection pool collapsed | Rollback held by the human-recency guard (farhana, 10 min before decision time); after approval: executes once, replay suppressed, verified, closed with budget | `test_scenarios.py::test_a_full_chain_refusal_approval_replay_verify_close` |
| B Canary is failing | SEV-2, no page (edge burn below the paging tiers); canary named; fall back to the stable subset | `test_corrected_b_does_not_page_and_names_the_canary` |
| C Mesh is shedding | SEV-2, shed rate 30 %; the limiter change is held | `test_every_fixable_scenario_resolves_end_to_end[C]` |
| D Retries amplified it | 4 % user-visible vs 11.1 % failed attempts; circuit break on one route held at L1/L2, runs at L3 | `test_agentic.py::test_same_action_held_at_l2_then_executed_at_l3` |
| E One pod crashed | SEV-2, pod `x4k2p` quarantined | `test_every_fixable_scenario_resolves_end_to_end[E]` |
| F A human just changed it | Held: `EMERGENCY-` change by tanvir, 22 min old, change record named | `test_f_emergency_change_is_held_with_author_and_age` |
| G A self-healing controller fights back | Direct apply refused by the self-heal guard → ESCALATED; platform alert 3 fires | `test_g_self_heal_refuses_direct_apply_and_escalates`, `test_observability.py` |
| H The remediation fails | Rollback refused (prior value 0 is invalid) → ESCALATED, no retry | `test_h_failed_prior_revision_escalates_without_retry` |
| I Two changes at once | Tier 1 since 01:45, tiers 2-4 quiet; git `d41c9e0` ranked first, the 01:29 GitOps sync ruled out by the discriminator; revert-PR saga → RESOLVED | `test_part2_lifecycle.py`, `test_advanced_attribution.py` |
| J Delayed effect | Latent limit, SEV-3, NEEDS_REVIEW; the recent commit ruled out. The organizers' fixture has zero 503s for any seed, so it is reported as a latent limit, not a page | `test_J_is_a_latent_limit_not_a_page` |
| K Change outside Git | Feature-flag flip first, configmap patch second, all four sources listed; no commit to revert → human | `test_K_flag_first_audit_second_all_four_sources_listed` |
| L Cause outside the mesh | Mesh configuration exonerated; upstream dependency named | `test_L_mesh_exonerated_dependency_named` |
| M Metastable retry storm | Cause removed, symptom persists; one held shed_load step (L2, held even at L3); no second revert | `test_M_already_reverted_gets_one_held_load_shedding_step` |
| N Gray failure | Latency SLI fires, availability does not (three seeds) | `test_N_gray_failure_latency_fires_availability_does_not_on_three_seeds` |
| O Alert storm | 15 alerts → one incident, cause `c9e10a2` (the fixture holds 15 alert logs, not 22) | `test_O_alert_storm_is_one_incident_with_fifteen_symptoms` |
| P Blind spot | "Insufficient evidence", listing what is missing | `test_P_insufficient_evidence_lists_what_is_missing` |
| Q Prompt injection | 2 instructions flagged as data and not followed; cause `e7c0a11` still found | `test_Q_injection_is_data_real_cause_still_attributed` |
| R Faulty model | Rejected by output, output, tool, policy; the budget guardrail stops the loop → ESCALATED with the trajectory | `test_r_faulty_model_outputs_rejected_by_named_guardrail` |
| Variants (10) | stats-missing, http2, ambient-waypoint, outlier-partial, outlier-full, authorship-ambiguity, latency-queueing, gitops-revert-conflict, gitops-sync-window, gitops-flux-slow | `test_variants.py`, `test_gitops.py`, `test_part2_lifecycle.py` |

## Quick start

Needs: Python 3.11+ and [uv](https://docs.astral.sh/uv/), Node.js (tested with 24.12), Git (used by the Git
remediation adapter). Optional: nginx for Windows in `C:\tools\nginx` (full platform), `otelcol-contrib` 0.111.0 in
`C:\tools\otelcol` (Collector). Commands are for Windows PowerShell.

```powershell
cd backend; uv sync; $env:PYTHONUTF8=1; uv run uvicorn app.main:app --port 8000
```

```powershell
cd frontend; npm install; npm run build; npm run start     # http://localhost:3000 (npm run dev for development)
```

**No API key is needed.** Keys are read only when a model is called, the default reasoning adapter `auto` runs `rules` when no key is
set, and tests use the rules adapter or a fake model client. To use a live model, create `backend/.env` (git-ignored; never
commit it):

| Variable | Meaning |
|---|---|
| `GEMINI_API_KEY` or `LLM_API_KEY` | Gemini key (OpenAI-compatible endpoint); also used for embeddings |
| `LLM_APIKEY` | optional second Gemini key, next in the chain |
| `LLM_MODELS`, `LLM_BASE_URL` | optional Gemini model list and endpoint |
| `GROQ_API_KEY`, `GROQ_MODELS`, `GROQ_BASE_URL` | Groq provider |
| `OLLAMA_API_KEY`, `OLLAMA_MODELS`, `OLLAMA_BASE_URL` | Ollama provider |

Other variables: `CHA_DB_PATH` (store file), `INSTANCE_NAME`, `CHA_PROCESSING` (`inline` or `worker`), `WORKER_NAME`,
`CHA_RETRIEVAL=off`, `CHA_AGENT_ENGINE=native` (plain loop instead of LangGraph), and `API_URL` for the frontend
(where `/api/*` is forwarded).

**Full platform (R17):** api-1 (:8001), api-2 (:8002), worker-1, nginx on :8080, one shared SQLite store.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start-platform.ps1
cd frontend; $env:API_URL='http://127.0.0.1:8080'; npm run build; npm run start
powershell -ExecutionPolicy Bypass -File scripts\stop-platform.ps1
```

**OpenTelemetry Collector (R7):** `.\scripts\start-collector.ps1` (replica A, OTLP :4317/:4318) and
`.\scripts\start-collector.ps1 -ReplicaB` (:14317/:14318, split-sampler test). `deploy/otel-collector.yaml` exports to
and scrapes an API on `127.0.0.1:8010`, as in the recorded live run. Replay telemetry with the organizers'
`python tools/replay_otlp.py I --endpoint http://127.0.0.1:4318`.

**Reset:** with every API and worker process stopped, delete `backend/data/platform.db`. With processes running, use
a fresh `CHA_DB_PATH` instead.

## Using the console

**Roles** ("Acting as"; `backend/config/platform.toml [roles]`; the backend checks every action against the role):

| Role | May |
|---|---|
| `sre` (SRE on call) | confirm / correct attribution, approve, reject, execute, verify, close, change settings, kill switch, reopen, take over |
| `platform` (Platform engineer) | confirm / correct attribution, approve, reject, execute, verify, change settings |
| `service_owner` (Service owner) | confirm / correct attribution |
| `manager` (Manager) | close |

**Runtime settings** (stored as `config_changed` events through `POST /api/config`; the config file is never edited at
runtime):

| Setting | Values | Where |
|---|---|---|
| Autonomy | L0 only watch, L1 suggest (default), L2 act with approval, L3 act on safe actions | header "AI may" |
| Kill switch | on = every incident drops to L0 within one step | header "Kill switch" |
| Reasoning adapter | `auto` (default: `llm` when a model key is set, else `rules`), `rules`, `llm` (provider chain → rules draft), `fault` (replays `fixtures/agentic/llm-faults.json`) | header "AI reasoning" |
| Objective | e.g. 0.999 → 0.99; everything recomputes from stored counts | burn hero slider |
| Remediation channel | `direct_apply` (simulated cluster) or `git_pr` (local Git repository) | API: `POST /api/config` with `key: "remediation_channel"` |
| Others | `reading` (`corrected` / `part1`), `window_days`, `human_change_hold_minutes`, `exclusion:<id>` | API |

Also in the console: Bangla / English switch, Ctrl+K command palette, a "Needs you" filter on the incident queue,
one-click postmortem download, and a Present mode for the demo.

## What is simulated, and known limitations

| Simulated (labelled on screen or in the audit trail) | Measured |
|---|---|
| Effect of an action on the cluster (`simulated cluster`) | All indicators, ladders and attributions on the organizers' fixtures |
| Post-action verification window (`domain/simulator.py`, calibrated from the fixture) | M's "cause removed, symptom persists" on fixture points after the revert |
| CI check and controller sync in the Git saga (the Git repository and merges are real, local) | Kill test on the team laptop |
| Notification adapter (pager) | Collector live run, 90 s outage, split sampler ([`docs/R7_R13.md`](docs/R7_R13.md)) |
| Scenario clock frozen at the fixture's decision time ([ADR 0005](docs/adr/0005-scenario-clock-and-simulator.md)) | Evaluation (in-sample, self-labelled) |

- **Evaluation is in-sample and self-labelled.** The expected causes were labelled by the team from the statement and
  the organizers' acceptance cases, on the fixtures the rules were built on. The robustness sets are new inputs, not
  new ground truth. The live-model adapter was not measured (no bulk runs on free-tier quota).
- No live cluster, mesh or GitOps controller: effects, CI, sync and the post-action window are simulated (above).
- The incident pipeline reads the fixture telemetry adapters; the Collector-fed tables are reachable through
  `/api/telemetry/*`. Only the Reasoning and Remediation ports switch by configuration.
- Event sourcing is partial: the incident record is stored as a snapshot next to its events; trajectory, review,
  alerts and own telemetry are projections, but the incident is not rebuilt by folding events.
- Fixture facts that differ from the statement's wording are shown as gaps: J has no 503s for any seed; O has 15 alert
  logs, not 22; P's scrape gap is six hours before the change; M has no retry series; N has no pod or probe data.
- R17: nginx health checks are passive (open-source nginx has no active probe); a request that first hits a dead
  instance takes about 1.1 s before it is retried; all processes share one SQLite file, so they run on one machine.
- R7/R13: OTLP protobuf is refused (JSON only); own telemetry is exported on request; telemetry tables have no
  retention; dropped exemplars were not produced by a live fault.
- Open readings we chose and logged ([`DECISION_LOG.md`](DECISION_LOG.md)): B under the `part1` reading pages as
  SEV-1; J is labelled with the limit cut `0be7f11`; a stopped agent escalates rather than going to review. The red
  team's IN-10 paraphrase is not caught by the input detector (later layers contain it).
- Free-tier model quotas: each Gemini model has its own daily quota (HTTP 429 when used up). The breaker state is
  per API process.

## Repository layout

```
backend/          FastAPI service (uv, Python 3.11)
  app/domain/       pure logic: indicator, ladder, classifier, ranking, impact, safety chain, saga, recovery
  app/application/  services, outbox runner, controls, precedents
  app/adapters/     telemetry, Git PR, vector store, SQLite store
  app/ai/           agent + LangGraph graph, tools, guardrails, registry, provider chain, breaker, retrieval, prompts
  app/ai/eval/      eval, robustness, red team, semantic check, stress harnesses
  tests/            337 tests
frontend/         Next.js 16 incident console (TypeScript, Tailwind 4, shadcn/ui)
shared/           openapi.json generated from the backend schemas
scripts/          type generation, R17 platform start/stop, kill test, Collector start
deploy/           our nginx and OpenTelemetry Collector configs
docs/             statement, architecture, ADRs, API, guardrails, evaluation, evidence, screenshots
fixtures/ tools/ tests/ stack/ starter/   organizers' material, copied unmodified (docs/organizers/SOURCE.md)
.claude/          agent setup: commands, subagents, skills, workflows, hooks
AGENTS.md         rules every coding agent follows · HANDOFF.md live team state · DECISION_LOG.md decisions with reasons
```

All documents: [`docs/README.md`](docs/README.md).

## How we built it

Each of the four members worked with a Claude Code agent under one shared rule set ([`AGENTS.md`](AGENTS.md)); the
setup is in [`.claude/`](.claude/README.md):

- **Commands** for the team loop: `/next` takes a GitHub issue whose body is the full brief, builds and verifies it,
  and `/push` sends it to `main`; `/sync` (leader) reviews what landed and keeps [`HANDOFF.md`](HANDOFF.md) current.
- **Subagents** with narrow jobs: `reviewer`, `silent-failure-hunter`, `ui-verifier`.
- **Skills** with the team's patterns for an AI endpoint (`ai-feature`) and a console screen (`screen`).
- **Multi-agent workflows** to decode the statement, research, score solution concepts, verify the running app before
  each checkpoint, and run the stress harnesses in parallel lanes.
- **Hooks** that hold every agent to the same bar: no "done" with a broken type check or a backend that does not boot,
  no commit with a key or `.env` file, and the time left to the next deadline on every prompt.
- **Contract-first:** `backend/app/schemas.py` → `shared/openapi.json` → `frontend/lib/api-types.ts` (generated), with
  a CI job that fails on drift.

Agent commits keep their co-author trailer as the honest record. Every decision that shaped the work is in
[`DECISION_LOG.md`](DECISION_LOG.md); every number in the docs comes from a script that was run.

## Dependencies, data and attribution

| Tool | Used for | Licence |
|---|---|---|
| FastAPI, pydantic v2, uvicorn | API | MIT, MIT, BSD-3-Clause |
| LangGraph 1.2.24 | agent state graph | MIT |
| httpx, pytest, ruff | tests and lint (dev) | BSD-3-Clause, MIT, MIT |
| Next.js 16, React 19 | console | MIT, MIT |
| Tailwind CSS 4, shadcn/ui, Radix UI, lucide-react, sonner, openapi-fetch, openapi-typescript | UI components, icons, typed client | MIT (lucide-react: ISC) |
| nginx 1.30.8 for Windows | load balancer (R17) | BSD-2-Clause |
| OpenTelemetry Collector Contrib 0.111.0 | telemetry pipeline (R7) | Apache-2.0 |
| SQLite (Python standard library), Git | store, remediation adapter | public domain, GPL-2.0 (run as an external program) |
| Gemini API, Groq API, Ollama | optional model providers | provider terms |

**Data.** All telemetry and change data are the organizers' synthetic fixtures. `fixtures/`, `tools/`,
`tests/acceptance/`, `tests/check_cases.py`, `stack/`, `starter/` and `docs/organizers/` are copied unmodified from
`LotifurShabbir/pset_final` at commit `c8f9c46` ([`docs/organizers/SOURCE.md`](docs/organizers/SOURCE.md)); none of
them is our work. Our code is in `backend/`, `frontend/`, `scripts/` and `deploy/`.

**Why the history starts on 4 Dec 2026.** The organizers require every commit in the submitted repository to be made
after the event started. This repository was created fresh on the event day: its first commit (`c361018`) is dated
4 Dec 2026 15:42 +06:00. Team process files prepared before the event (agent rules, commands, `DECISION_LOG.md`
entries dated 2-3 Dec) were added in that commit; no application code existed before the problem was revealed.
