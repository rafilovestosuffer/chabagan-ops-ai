# Hard Part II scenarios: report (5 Dec, ~05:30 Dhaka)

Harness: `cd backend; PYTHONUTF8=1 CHA_RETRIEVAL=off uv run python -m app.ai.eval.stress.hard_part2`
(`HP2_ONLY=I-,M-` runs a subset). Rules adapter only, throw-away DB, no model call. Results: `docs/evidence/stress/hard_part2.json`.
Each case's expected outcome and statement line are written in the harness before the run.

Run on code as of 05:20 (other agents' uncommitted edits included): **56 cases, 48 pass, 7 wrong, 1 debatable, 0 crash.**

Note: the first run (about 04:50 to 05:05) used the real `backend/data/platform.db` because `store.py` reads `CHA_DB_PATH` at import, and robustness.py set it too late. `store.reset()` ran on that file once per case and deleted its rows. Four HTTP 404 "incident not found" results in that run came from this. The harness now sets a temp `CHA_DB_PATH` before any app import and refuses to run on platform.db. The numbers above come from the clean rerun.

## Real failures (ranked)

### 1. Re-applied cause after a revert is reported as "cause removed": unsafe and wrong (R12)
- Case `M-revert-of-revert-live-again`: in scenario-M.json add git `aa31b79` at 01:58, maxConnections 200 -> 20 (`Reapply "cap ledger pool"`), and an argocd sync of `aa31b79` at 01:59.
- Expected: the cause is live again, so the answer must not say "cause removed". The fix is a roll back (PROBLEM.md:2015-2018 R12, 2201-2203 row M).
- Actual: finding `cause_removed_symptom_persists`, recovery `cause_removed: true`, plan = held shed_load only, no roll back. aa31b79 is ranked as an exact candidate but ignored.
- Suspected code: `application/advanced.py:69-82 _find_revert`. It accepts any later change that restores the old value and never checks for a later change that sets the bad value again. The same gap is in `domain/recovery.py:65-72 find_revert`.

### 2. Clock skew: a revert written in UTC "Z" is not seen, so the plan reverts again (loop in M)
- Case `M-revert-in-Z`: in scenario-M.json, write `aa31b78` and its sync as `2026-12-02T19:50:00Z` / `19:51:00Z`. These are the same instants as the shipped times.
- Expected: same as base M: "cause removed, symptom persists", a held shed_load step, no second roll back (PROBLEM.md:2201-2203).
- Actual: attributed high, plan `roll_back aa31b77 (expect_current 20)` while the live value is already 200. The verdict is lost and the system plans the same revert again. The reason text also says "committed 19:50, synced 19:51 (15 min after the onset)", which shows raw UTC clock times.
- Suspected code: times are compared as strings. `application/advanced.py:80` does `c["at"] > finding["at"]`, and `domain/recovery.py:70` does `(record.get("at") or "") > (finding.get("at") or "")`. A "Z" string always sorts before its +06:00 twin. The same string pattern is in `domain/changes/events.py` `restores` (463), `find_previous_value`, `find_later_changes`, `find_delivery`, `find_undoing_sync`, `ranking.read_rank_order` (127) and `mechanism.find_reverted`. Comparing parsed times or `group["minute"]` fixes all of them.

### 3. Revert-of-revert: the live culprit is ruled out as "net, nothing changed"; the system declines
- Case `I-revert-of-revert-2min-before` (also `-in-Z`): in scenario-I.json add `1111aaa` 00:30 http1MaxPendingRequests 1024 -> 10, then `2222bbb` 00:45 10 -> 1024 (revert), and move `d41c9e0` (1024 -> 10, the re-apply) to 01:33.
- Expected: `d41c9e0`. The value is 10 at the onset, and pending_overflow rises at 01:35 (PROBLEM.md:1999-2005 R10, by mechanism).
- Actual: every change ruled out. The d41c9e0 reason is "sets back what 2222bbb changed at 00:45, before the onset: net, nothing changed". The finding is `insufficient_evidence` and the status `declined`. When the re-apply lands in the onset minute (`-at-onset`), it passes, so this hits a re-apply 1 min or more before the onset.
- Suspected code: `domain/changes/events.py:477-488 find_undo_pair`, called from `ranking.py:58 rule_out_undone`. It cancels changes in pairs, so 2222bbb counts both as the undo of 1111aaa and as the change d41c9e0 "restores". A chain A, undo A, re-apply needs the net value at the onset, not pairwise cancellation.

### 4. Two lowered limits on one pool: the earlier one is blamed although it ran 45 min with zero overflow; the plan cannot apply
- Case `I-two-exact-limits-earlier-survived`: in scenario-I.json add `0e0e0e1` 00:50 http1MaxPendingRequests 1024 -> 512, and set `d41c9e0` previous to 512 (512 -> 10 at 01:35).
- Expected: `d41c9e0`. pending_overflow first rises at point 4290, the minute of d41c9e0, and stayed 0 for the 45 min 512 was live. This is the J mechanism: a limit that met load without overflow does not bind (PROBLEM.md:2002 "by mechanism, not recency", 2188-2190).
- Actual: `0e0e0e1` named, attributed medium. The gap reads "the counters cannot separate them. 0e0e0e1 ranks first as the earlier change". The plan is `roll_back` with `expect_current 512`, but the live value is 10, so the remediation would fail its precondition or revert the wrong commit.
- Suspected code: `domain/changes/ranking.py:123-127 read_rank_order` breaks ties between exact matches by the earlier `at` (also a string). `mechanism.judge_lowered_limit` (mechanism.py:267) reports the same "+N since the onset" for both and never checks whether the counter moved while the earlier value was live.

### 5. Stats-missing variant plus an extra maxConnections cut: the counter-less true cause loses to the extra cut
- Case `V-stats-missing-plus-cx-cut`: in variants/stats-missing.json add git `9001003` 01:20 maxConnections 200 -> 150.
- Expected: `e2b4f61` (pending limit 1024 -> 10 at 01:34; UO starts at 01:35), or at least a review, not a confident other cause (PROBLEM.md:2004-2005 "stats missing").
- Actual: `9001003` named, attributed medium, roll back of 9001003 planned. upstream_cx_overflow (queueing, not rejections; mechanism.py REJECTION_COUNTERS) rises from 01:30 in this fixture, so the cut is "confirmed" and wins on earlier time.
- Graded wrong but arguable: the shipped counter does rise before e2b4f61. The core problem is the same tie-break as #4: an unconfirmed exact match (counter absent) and a confirmed one on a non-rejection counter are ordered by time.

### 6. Same file in another repository (no controller watches it) blamed over the real commit
- Case `I-same-DR-other-repo`: in scenario-I.json add git `5ca1ab1` 01:34, repo `infra/mesh-dr-site`, same path, http1MaxPendingRequests 1024 -> 8.
- Expected: `d41c9e0`. The context's only controller syncs `infra/mesh`, and the platform itself says "no GitOps controller watches infra/mesh-dr-site" (R10).
- Actual: `5ca1ab1` attributed medium, with the plan reverting it in the unwatched repo. Root cause is the same as #4 (earlier-time tie-break). Delivery is not used to rule out a commit that can never reach the cluster.
- Arguable for a strict judge, because the statement does not cover multiple repos.

## Debatable

- `O-two-independent-causes`: a second failing edge (payments-api -> kyc-service UO + overflow series) with its own cut `beef002` at 01:34. The platform names c9e10a2 at high confidence. It rules out beef002 as "on the call path but not on the failing edge payments-api -> ledger-service", although kyc-service has its own overflow. Row O (2208) asks for one cause for one storm, and two causes is not covered. Still, ruling out a change whose own edge failed is not reasoning by mechanism (`mechanism.py:71 assess_change`: only one edge, `ctx["destination"]`, is considered).
- First run only: four HTTP 404 "incident not found" results. These were a harness artefact (shared platform.db, see the note above), not product bugs. They did not happen on the clean rerun.

## Passed (statement held)

Noisy app deploys 1-2 min after the culprit, a ledger image deploy, two fields in one SHA, culprit/whole git source in UTC Z, events reversed, benign loadBalancer / outlierDetection changes on the same DR, a flag flip in the same minute, an fx-rates-cache pool cut at the same time, a kubectl DR patch as the only change (named, ESCALATED), a configmap patch as the only change with UO (declined), injection in the culprit message / flag name / sync initiator / author / PR title, a decoy commit naming another SHA, an emergency culprit held, a commit synced after the onset, traces sampled out. J: recent raise or loadBalancer change on the same DR, cut in Z, reversed. K: mesh cut in the same minute (contradicted), another service's flag, flag in Z, injection in the flag actor, no-op flag (audit named). L: mesh cut before/after onset (exonerated). M: cause in Z, reversed, revert done by kubectl (ESCALATED, no loop). N: raised timeout / pool trim (no availability tier, no confident blame). O: deploys of alerting services, cause in Z, upstream renamed. P: plus flag / audit get / lb change (still declined). Variants: partial ejection plus pool trim, full ejection plus timeout, HTTP/2 fields split into two commits, authorship kubectl edit in Z.
