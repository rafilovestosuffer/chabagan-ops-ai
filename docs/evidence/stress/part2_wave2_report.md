# Part II wave 2 report (5 Dec)

Harness: `cd backend; PYTHONUTF8=1 CHA_RETRIEVAL=off uv run python -m app.ai.eval.stress.part2_mutations` (P2_ONLY=prefixes for a subset).
New cases (23): R8 tiers 1-4, exact tier-1 factor, onset first/last 5 min, zero-traffic hour, reset+gap; O 5/22, 21/22, alerts over 10 min, two upstream causes, upstream not alerting, loudest is root; same object other namespace, same SHA two repos, unknown author, rewritten non-cause; R12 clears after hold, different symptom; revert-conflict text.
Before: wave-2 subset 15/20 pass. After: full run 74 cases, 67 pass, 0 wrong, 7 HTTP 404 "UNKNOWN_INCIDENT" on scattered cases; rerun of those 7 alone: 7/7 pass (transient, likely concurrent edits to service code by another lane: unconfirmed). The 2 O alert-direction cases (upstream not alerting, loudest is root) were added after that run: O subset 6/6 pass.
Eval: 27/27. Tests (8 files): 83 passed + test_slo72 bucket test updated to the item-C contract (26/26). ruff clean.
Absent sha (routed): already handled: I/M/J with the sha key dropped get the "no commit id" gap and status correlated (not attributed).

Fixes:
- ranking.rule_out_elsewhere: change naming another namespace than the failing workloads (from `*.ns.svc.cluster.local` labels) ruled out (was blamed).
- events.group_changes: same short SHA in another repo kept apart (`sha@repo`); revert no longer writes the other repo's field.
- recovery.decide_next_step: no shed_load when no dependency of the reverted edge fails after the revert (new symptom -> new incident).
- E gitops.plan_git_revert: field_patch reason (inc["gitops"]["revert"]["reason"]) says a plain revert would also undo the later EMERGENCY- commit. The action rationale "restore every field ..." is built in safety.build_plan: not mine.
- A slo72.check_tier_at uses slo.reaches for both windows.
- B advanced._describe_latency_sli: highest latency tier firing, else "burn X over 5m above the factor; 1h at Y, not paired yet"; never "does not fire" while a short window is at its factor.
- C slo72.build_latency_sli: nearest lower bucket bound, named with the available bounds (`latency.sli_name`); None only with no buckets.
- D slo72.compute_budget_consumed: traffic and errors to the same minute.
- G gitops.find_sync_window: all windows; active deny overrides allow; allow windows with none active block. Tests added in test_gitops.py.
- H gitops.describe_flux: `suspend: true` -> no revert, Git revert waits for resume. Test added.
- I self-heal seconds text names its source (controller entry / statement default); Flux text no longer cites "30 s".
- Harness fixes: tier-2 expects [2,4] (baseline 500s lift 3-day burn); tier-4 brown-out over 72 h; R12-different-symptom flattens from the revert minute.

For other owners:
- safety.build_plan (Part I agent): action rationale for a field_patch revert should reuse gitops revert["reason"] (the emergency sentence).
- F (G self-heal flap range): gitops.assess has no counters (service.py drops them); service._plan should pass the current error ratio and baseline so predict_out_of_band can say "flaps between X% and Y%". Not done.

Not covered: N third route / threshold just under-over / all pods slow; R11 saga failure paths (CI fail, PR rejected, window mid-saga, controller missing); timeslices vs occurrences; generator with changed constants. O two causes check is weak (names c9e10a2 confidently; kyc commit only appears in text).
