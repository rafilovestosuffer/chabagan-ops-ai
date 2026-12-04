# CHA-BAGAN OPS AI — an incident commander for a service mesh that knows when not to act

> Built at **AI Builders Hackathon 2026** (Powered by Phitron, MU CSE Fest, Metropolitan University Sylhet, 4–5 Dec 2026). Statement: [`docs/PROBLEM.pdf`](docs/PROBLEM.pdf) (text: [`docs/PROBLEM.md`](docs/PROBLEM.md)).

> **Judges start here**
> - Runs locally (see *Run it*). Judged version: tag `cp1` / `cp2` / `freeze`.
> - Why we built it this way: [DECISION_LOG.md](DECISION_LOG.md) · current state: [HANDOFF.md](HANDOFF.md) · tests: `backend/tests/test_scenarios.py`

## The problem
Kolapata Pay's payments-api returns 503s at 14.2%. The pods are healthy; the broken thing is one field in one DestinationRule, changed minutes ago by a human. A dashboard number is not the user-visible error rate, the failing service is usually not the broken thing, and a fix that fights the GitOps controller is worse than no fix. *In a tea garden the sardar runs the work and the owner decides*: the platform operates inside guardrails and a human owns every irreversible decision.

## What it does: Observe → Attribute → Decide → Remediate → Verify
1. **Observe (R1):** replays a fixture, computes the user-visible SLI at `gateway-edge` with three configurable exclusions (canary route, mesh rate-limit rejections, retried attempts), shows each rule's count and the SLI without it, the 30-day budget, and the four-tier burn ladder (long AND short window). The objective is editable and everything recomputes from stored counts. A second, independent metric path gives the same number.
2. **Attribute (R2):** classifies every failing span and proxy log line by Envoy response flag (UO overflow, UH no healthy upstream, RL rate limited, URX retries, UC crash, genuine 503) and names the control-plane object, every field the commit changed, old and new values, and the commit, with metric, log and trace evidence, ruled-out alternatives and stated gaps. Without enough evidence it says "correlated with: review requested" or declines.
3. **Decide (R3, R4):** blast radius along the call path, internal vs user-visible error rate and retry amplification, severity from the ladder and the blast radius. A recovery-ladder plan where each action carries idempotency class, reversibility, blast radius and channel, gated by a safety chain: prior value valid → human recency (30 min) → emergency pattern → AI intent reading (can only add a hold) → self-heal controller → sync window → idempotency → blast radius → autonomy level → approval.
4. **Remediate (R5):** executes only allowed or human-approved actions (simulated cluster), idempotent per key: a second submission is answered with the original outcome and recorded as `action_replayed`.
5. **Verify and close (R6):** "cause removed" and "symptom resolved" are separate verdicts on a simulated post-action window. A failed recovery escalates instead of looping. Only a human closes, and the closure records the error budget consumed.

## Requirements coverage (updated at each checkpoint)
| ID | Status | Where |
|---|---|---|
| R1 indicator, exclusions, ladder, config | done | Observe card; `backend/app/domain/slo.py` |
| R2 attribution with evidence / decline | done (rules) + live LLM intent reading (Gemini, fallback chain) | Attribute card; `domain/attribution.py`, `ai/reasoning.py` |
| R3 blast radius, retries, severity | done | Decide card; `domain/impact.py` |
| R4 ladder plan + safety chain | done | Decide card; `domain/safety.py` |
| R5 idempotent execution + audit | done (simulated cluster) | Execute / Submit twice; `application/service.py` |
| R6 verify, escalate, close with budget | done (simulated recovery) | Verify card |
| R7–R17 (Part II) | in progress | see HANDOFF.md |

## How the AI is used
| Step | Who decides | Notes |
|---|---|---|
| SLI, ladder, failure-mode classification, "attributed" vs "correlated", safety chain | code (rules) | guardrails are code outside the model |
| Reading a change's intent (mistake / deliberate mitigation / ambiguous), the operator narrative with unknowns | LLM (Gemini, OpenAI-compatible endpoint) | output must parse, cite only existing evidence ids, and can only add a hold; observed mistakes: [docs/AI_LIMITATIONS.md](docs/AI_LIMITATIONS.md) |
| Reasoning adapter switch | operator | `llm` · `rules` · `fault` (replays `fixtures/agentic/llm-faults.json`; each output is rejected by the named guardrail and the loop budget stops the agent) |
Untrusted text (commit messages, logs, span attributes) is marked as data; instructions inside it are flagged as prompt injection and never followed.

## Run it
```powershell
cd backend; uv sync; $env:PYTHONUTF8=1; uv run uvicorn app.main:app --port 8000
```
```powershell
cd frontend; npm install; npm run dev
```
Open http://localhost:3000, choose a scenario in the Scenario Lab. Optional: put `LLM_API_KEY=<key>` (and `LLM_MODELS`, a comma-separated fallback list) in `backend/.env` for the LLM adapter; without a key the platform shows "AI unavailable" and keeps the rules reading. Reset demo data: stop the backend and delete `backend/data/platform.db`. Tests: `cd backend; uv run pytest -q`.

Demo roles (role switcher in the header): `sre` (confirm, approve, execute, verify, close, settings), `platform` (approve, execute), `service_owner` (confirm or correct an attribution), `manager` (close). Roles are defined in `backend/config/platform.toml`.

## Data and attribution
All data is the organizers' synthetic fixtures (`fixtures/`, `tools/`, `tests/acceptance/`, `stack/`, `starter/`, `docs/organizers/`), copied unmodified from `LotifurShabbir/pset_final` (see `docs/organizers/SOURCE.md`). Libraries: FastAPI, pydantic, httpx, Next.js, React, Tailwind, shadcn/ui, lucide.

## Known limitations (honest list)
- Remediation and recovery are simulated (statement §3 allows a local stand-in); verification uses a simulator that is a pure function of the live config values, labelled "simulated" on screen.
- The Part I fixtures hold 5 minutes, so long windows need a stated assumption about the time before them (reading `corrected`: clean prior hour; `part1`: sustained).
- The scenario clock is frozen at the fixture's decision time.
