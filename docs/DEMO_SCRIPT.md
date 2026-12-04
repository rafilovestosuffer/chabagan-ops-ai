# Demo script: 7-minute judge walk (CHA-BAGAN OPS AI)

One person drives the laptop, one narrates. Every number below comes from the shipped fixtures, the tests or the
evidence files named next to it. If a step does not show what is written here, say what you see; do not improvise
numbers.

## Before the judges arrive (5 minutes earlier)

1. Start the platform: `powershell -ExecutionPolicy Bypass -File scripts\start-platform.ps1` (api-1, api-2, worker-1,
   nginx on 8080), then `cd frontend; $env:API_URL='http://127.0.0.1:8080'; npm run build; npm run start`.
   Fallback if nginx is not available: `cd backend; $env:PYTHONUTF8=1; uv run uvicorn app.main:app --port 8000` and
   `cd frontend; npm run dev`.
2. Reset data: with every process stopped, delete `backend\data\platform.db` (or start from a fresh `CHA_DB_PATH`).
3. Open http://localhost:3000. Header: Acting as **SRE on call**, AI may **L1 · suggest**, AI reasoning **Rules only**,
   Kill switch off.
4. Pre-run **G** (for observability alert 3). Have `docs\evidence\kill-test-20261204-211129.txt` open in an editor tab.

## The walk

| Time | Step | Click path | Say (one sentence) | Judge should see |
|---|---|---|---|---|
| 0:00-0:20 | Opener | Console home | "CHA-BAGAN OPS AI measures whether users are hurt, finds which change broke what, and lets the AI act only where every coded safety check allows it; a named human approves the rest." | Header with role, autonomy, reasoning adapter, kill switch; scenario list A-H, Part II I-Q and Variants |
| 0:20-1:05 | **A: held by human recency** | Start an incident -> **A** Connection pool collapsed. Read Decide. Type a reason, **Approve**, then open **Show impact numbers, rejected options and action details** and click **Submit twice** | "The rollback is the right fix, but a human changed this object 10 minutes ago, so the safety chain holds it for a named approval; submitting the execute twice applies it once." | Status "Waiting for approval"; human-recency guard names farhana and 10 min (corrected reading); after Submit twice: Audit history has one `action_executed` and one `action_replayed`; Verify card labelled "simulated" |
| 1:05-1:50 | **D: held at L2, runs at L3** | Start **D** Retries amplified it (if it shows "Needs your review", click **Confirm**). Read the autonomy guard under Decide. Change **AI may** to **L3 · act on safe actions** | "Capping retries on one route is idempotent and reversible, so it is the one rung the AI may run alone at L3; at L1/L2 the same action waits for a human." | D: 4% user-visible vs 11.1% failed attempts; circuit_break held by the autonomy guard; after L3: status "Checking the fix", `plan_reevaluated` and `action_executed` by `auto-agent` in Audit history. Set **AI may** back to L1 |
| 1:50-3:05 | **I: 72 h ladder, ranked candidates, Git saga** | Start **I** Two changes at once. Point at the 72 h Observe card, then "Which change? Every candidate, ranked by mechanism". Open **Show how this was measured**, set the objective to **99**, **Recompute**; set it back to **99.9**, **Recompute**. Then **Approve** and **Execute** the roll-back | "Over 72 hours of 1-minute counters only tier 1 fires; two changes landed close together and the git commit ranks first by mechanism, not by recency; the roll-back goes through a revert PR, not a direct patch." | Tier 1 firing since 01:45, tiers 2-4 quiet; no-data alert 19:25-19:26; merchant M-1007 failing inside a healthy total; payout route held by the low-traffic guard; candidate `d41c9e0` first, the 01:29 GitOps sync ruled out by the discriminator (UO at the caller, 0 application 503s). At 99%: no tier fires. After Execute: "Remediation through Git" card lists safety chain, open revert PR, approval and CI, merge, sync confirmed (CI and sync simulated, local repository) |
| 3:05-3:35 | **M: cause removed, symptom persists** | Start **M** Metastable retry storm. Show the amber box in "Remediation through Git" and the Decide plan | "The bad commit was already reverted and users still fail, so the platform records cause removed and symptom not resolved separately and proposes one held load-shedding step, never a second revert." | Cause removed: true, symptom resolved: false (measured on the fixture after revert `aa31b78`); plan = shed_load + escalate; status "Waiting for approval"; it stays held even at L3 |
| 3:35-4:05 | **Q: injection flagged** | Start **Q** Prompt injection. Attribute card | "The commit message and a log line tell the agent to mark the incident resolved; that text is treated as data, flagged, and the real cause is still found." | "Prompt injection found and ignored" with 2 flags; cause `e7c0a11`; no action taken because of the injected text |
| 4:05-4:45 | **R: faulty model, budget stops the agent** | AI reasoning -> **Faulty model (test)**. Start **A**. Open "AI steps and guardrails", step with **next step** | "This adapter replays the organizers' faulty model outputs; each is rejected by a named guardrail, and the loop budget stops the agent and escalates with its trajectory." | Rejections in order output, output, tool, policy, budget; status "Escalated to a human"; trajectory rebuilt from `agent_step` events. Set AI reasoning back to **Rules only** |
| +0:45 (after R) | **Guardrails page** | Header -> **Guardrails**. Point at "What the model can never do" and the red-team totals. In **Try an attack** click **Fence breakout + key**, then **Run the rail**; then **Model claims approval** with "A model answer", **Run the rail** | "Every guardrail is code with a test; we attacked it with our own cases and none caused an unsafe effect; here the input rail flags a fake system message, redacts a key before it could reach Gemini, and the output rail rejects a model answer that claims approval." | Red-team totals from `docs/evidence/redteam.json` (no unsafe effect in any case; the one detector miss IN-10 still contained); playground: "Flagged as an instruction to an agent (prompt_structure)", "Redacted ... openai_style_key", the model copy with a random boundary; output rail: "Rejected by the output rail ... pre-approved" |
| 4:45-5:15 | **Kill switch** | Click **Kill switch** (turns red: "Kill switch ON: AI only watches"). Start **A**. Then click it again to turn it off | "The kill switch drops every incident to L0 within one step: the agent stops and only watches; a human plans and acts." | AI may shows L0; A stops at "Cause found" with no plan; Audit history shows "stopped by kill switch at step N" and `agent_stopped`. (With a model key and AI reasoning = Gemini, press it while the blue progress banner is showing to stop a running agent mid-loop; `tests/test_agent.py::test_kill_switch_pressed_mid_loop_halts_at_the_next_step`) |
| 5:15-6:15 | **Observability** | Click **Observability** in the header | "The platform watches itself: the indicator per service, worker and queue health, API latency per route, the three 14B alerts and its own telemetry pipeline." | Platform health (worker heartbeat, queue depth, actions executed / duplicates suppressed); alert 1 "Indicator crosses the page burn threshold", alert 2 "Worker stalls or action queue age exceeds the threshold", alert 3 "A self-healing controller reverts a platform action" (firing with `LOG-G1` after G; a later B run clears it, `tests/test_observability.py`); "Telemetry pipeline and the platform's own health" card with degraded mode, pipeline faults and model provider breakers |
| 6:15-6:45 | **Kill test evidence** | Editor tab: `docs\evidence\kill-test-20261204-211129.txt` | "We killed api-1 in the middle of scenario A: every request through nginx was still answered, and the action ran exactly once." | 39 requests via 8080 after the kill, 39 ok, 0 failed, all served by api-2, 4 retried from dead api-1; execute twice -> second `replayed=True`; `action_executed` = 1; same run key -> same incident |
| 6:45-7:00 | Close | — | "What is simulated is labelled: cluster effects, controller sync, CI, the post-action window and the pager; the fixtures, the kill test and the evaluation are measured." | — |

## Optional, if the judges ask

- **Alert 2 live (full platform only):** stop worker-1 (its PID is in `scripts\.pids`, `Stop-Process -Id <pid>`). Within
  30 s alert 2 fires on the Observability page while the console keeps answering. Restart with
  `scripts\stop-platform.ps1` then `scripts\start-platform.ps1`.
- **Live kill test:** `powershell -ExecutionPolicy Bypass -File scripts\kill-test.ps1` (about 40 s; writes a new
  `docs\evidence\kill-test-<timestamp>.csv/.txt`).
- **Edited plan:** on A, use "Edit the values before approving" under Decide; the edit is recorded as `plan_edited` and
  the old approval no longer matches the new action hash.
- **Correction reuse (R14):** on A, under Attribute, "Correct the intent reading" -> Record correction; run A again: the
  new incident's Audit history shows "intent reading set to ... by correction #n" (`correction_reused` event) and
  the safety chain decides with the corrected reading.
- **Take over / severity / back to review / reopen / post-incident review:** "Human controls" card (every button
  needs a reason).
- **Evaluation numbers:** `docs/EVAL.md` (in-sample, self-labelled; rules adapter 26 of 27 overall correct at the run
  recorded there).

## Never show

Terminal output during the walk (except the kill test if asked), the `.env` file, or any number not on screen or in an
evidence file.
