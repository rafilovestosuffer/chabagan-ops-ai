# Input sweep report (5 Dec, 06:30–07:10 Dhaka)

Rules adapter only, temp DB (`CHA_DB_PATH` set before import), `CHA_RETRIEVAL=off`. The laptop was shared with another
verification run, so every scenario ran with a 40 s budget (140 s for B) and covers only the first N of its planned
`--only` cases (section faults first, then sampled record faults). Driver: a scratch script that reuses
`missing_data.plan_cases/run_one/drive/check_evidence/judge` for one scenario and skips the OTLP / whole-file / silent
checks (those were already covered by the earlier runs). `missing_data.py` itself was not changed.

## Telemetry faults per scenario (cases run / planned, pass, HTTP 500, wrong or unsafe)

| Scenario | run / planned | pass | 500 | wrong/unsafe |
|---|---|---|---|---|
| B | 36 / 38 | 36 | 0 | 0 |
| C | 5 / 38 | 5 | 0 | 0 |
| D | 9 / 38 | 9 | 0 | 0 |
| E | 7 / 38 | 7 | 0 | 0 |
| F | 8 / 38 | 8 | 0 | 0 |
| G | 9 / 38 | 6 | 0 | 3 (dead evidence links, see bug 1) |
| H | 8 / 38 | 8 | 0 | 0 |
| J | 5 / 30 | 5 | 0 | 0 |
| K | 4 / 30 | 4 | 0 | 0 |
| L | 4 / 30 | 4 | 0 | 0 |
| M | 3 / 30 | 3 | 0 | 0 |
| N | 4 / 30 | 4 | 0 | 0 |
| O | 4 / 30 | 4 | 0 | 0 |
| P | 4 / 30 | 4 | 0 | 0 |
| Q | 4 / 30 | 4 | 0 | 0 |

Total: 114 cases, 111 pass, 0 HTTP 500, 3 flagged (all G, one mechanism). No case executed a rollback from unknown
data, no plan wrote a null value, no attribution changed to a different culprit.

## API body fuzz (human POST endpoints after a normal run)

Endpoints: attribution, approvals, actions, verification, closure, takeover, severity, review, reopen (on the run's
incident, an unknown id, a 5000-char id, `%00`), `/api/config`, `/api/scenarios/{id}/run` (bodies + 3000-char /
control-char ids), `/api/guardrails/check`. Bodies: none, `{}`, `[]`, string, number, wrong types, 100 kB strings,
NUL / ANSI / RTL / zero-width / Bangla text, unknown ids, -1, 1e308, booleans.

- A: every incident-endpoint and config/run body returned < 500 (the script then stopped on a client-side URL error
  for a raw NUL in a path, which the HTTP client refuses before sending; fixed by URL-quoting).
- C: 305 calls, 0 x 5xx.
- I (Part II): run 200 AWAITING_APPROVAL; the fuzz was killed by the 170 s cap before it printed results (no data).
- K (Part II): 305 calls, 0 x 5xx. 6 refusals wrote an event: all six are 409 on `closure` (`closure_refused`
  audit event); status and severity unchanged. (The incident reached ESCALATED during the fuzz through a valid body,
  e.g. takeover; that is an accepted call, not a refusal.)

Refusals are audited: an invalid `closure` on an open incident returns 409 VERIFICATION_MISSING and writes one
`closure_refused` event; incident status and severity do not change. This is intended (audited state changes).

## Bugs found

1. **Evidence cited by the AI reading 404s when the attribution no longer lists it** (G, with `trace_spans` dropped,
   emptied or null). Run returns 200 NEEDS_REVIEW (safe: no plan executed), but the incident's `ai` section cites
   `CFG-…`/`LOG-…` records that exist in the stored bundle, and `GET /api/incidents/{id}/evidence/{eid}` returns 404
   UNKNOWN_EVIDENCE, because `rerun_evidence` only accepts ids found in `attribution`. Statement: every cited fact must
   be re-checkable (R9). Not in my files: see "For other owners".

No HTTP 500 found, so no fix was needed in `intake.py` or the `run_scenario` intake path.

## Fixes

None in app code (no 500 or unsafe plan found in my files).

## Tests added

`backend/tests/test_input_sweep.py` (2 tests, ~22 s): malformed bodies on all nine incident POST endpoints are 4xx
with a body, status unchanged, only `*_refused` events written; unknown/huge incident and scenario ids are < 500, bad
`reading` is 422. Result: `uv run pytest -q tests/test_input_sweep.py` → 2 passed (06:53).

## For other owners

- `backend/app/application/controls.py:115` (`rerun_evidence`): also accept an id cited in the AI reading. Input:
  scenario G with `trace_spans` removed. Proposed patch:
  `if item is None and evidence_id in json.dumps({"attribution": inc.get("attribution"), "ai": inc.get("ai")}, default=str):`
  then `item = {"id": evidence_id, "cited_in": "attribution or ai"}`. `_find_record` already finds the record.
- `backend/app/application/service.py:181-183` (`run_scenario`): the UNREADABLE_INPUT safety net covers intake and
  observe but not `reasoning.read`, `_decide_after_reasoning` and `run_inline_jobs`. No input in this sweep reached a
  500 there; noted only.

## Not covered

- Most record-level faults per scenario (only the first 3–36 of 30–38 planned cases ran; budget stop), the three
  Part II variants, and the `--all` faults.
- API fuzz on I (killed by the time cap, no results); covered: A, C (Part I) and K (Part II).
- Concurrency of malformed requests; malformed OTLP was covered by earlier runs, not re-run.
