# Integration: GitOps-native remediation (R11) and verify after revert (R12)

For the lead, who wires these into `backend/app/application/service.py` / `application/advanced.py`.
Nothing in `service.py` or `main.py` was changed by this lane. Domain modules are pure; the only side effects are in
`adapters/git_pr.py`.

## What changed without any wiring

- `domain/safety.py`
  - `guard_self_heal`: the owner comes from `gitops.find_owner`. Flux (no `self_heal` key, has `interval`) is now an
    owner that undoes direct changes, so `direct_apply` is REFUSED for gitops-flux-slow with the reason "...regresses
    silently within 10 minutes (the 30 s self-heal of Argo CD does not apply to Flux)... use the git_pr channel".
    When a deny sync window blocks the owning Argo CD app now, it ALLOWs ("cannot self-heal now ... the sync_window
    guard decides"). Part I G is unchanged: REFUSE (`test_g_self_heal_refuses_direct_apply_and_escalates` passes).
  - `guard_sync_window`: no longer a no-op. While a window blocks the controller it returns
    `safety.sync_window_decision` (default `REQUIRE_APPROVAL`, `REFUSE` if set in `platform.toml`) with
    "deny window ends 04:00; a Git revert would not sync before then (manual sync is disabled ...)" for `git_pr`, and
    "deny window ends 04:00; the direct fix holds until then, but at 04:00 argocd app infra-mesh restores the Git
    value unless the Git revert has merged first" for `direct_apply`. Guard order and return contract unchanged.
  - `guard_emergency` names the change record: `commit message "EMERGENCY-1142: ..." (change record CHG-2207) ...`.
  - `build_plan` offers the `git_pr` roll-back for any owner that reverts out of band (Flux included), not only
    `self_heal: true`.
- `config/platform.toml`: `[safety] sync_window_decision`, new `[gitops]` and `[recovery]` tables,
  `[autonomy.per_action] shed_load = "L2"`.
- `.gitignore`: `backend/data/gitops-repo/`.

## One-line change to make in `service._env`

Add the gitops settings so the guards use the configured values (they fall back to identical defaults today):

```python
"gitops": cfg["gitops"],
```

## Functions to call, by lifecycle step

### PLANNING (after `safety.build_plan`) — show the GitOps facts on the plan card

```python
from app.domain import gitops
facts = gitops.assess(inc["bundle"], finding, env["now"], cfg["gitops"])
inc["gitops"] = facts
```

`bundle` must still hold `config_revisions` and `context` (it does: only `counters` are dropped). Return shape:

| key | content |
|---|---|
| `owner` | `owned, type ("argocd"/"flux"/None), controller, app, path, reverts_out_of_band, revert_within_seconds, backoff_seconds, interval_seconds, silent, label, reason` |
| `sync_window` | `covered, kind, active, blocks_sync, starts_at, ends_at, ends_clock ("04:00"), manual_sync, window, reason, evidence [{id, at, reason}]` (the `sync-skipped` events) |
| `out_of_band` | `will_regress, regress_by (ISO), within_seconds, silent, reason` |
| `flap` | `flapping, regressions [{fix_id, fixed_at, by, restore_id, restored_at, minutes}], reason` |
| `revert` | `mode ("plain_revert"/"field_patch"/"conflict"), commit, repository, path, object, set {field: value}, keep [{field, value, commit, message, change_record, is_emergency}], reason` |
| `verify_hold_seconds` | controller undo time + margin (Flux 10m -> 660 s): use it as the R12 hold |

What each variant outputs (from `tests/test_gitops.py`):

- gitops-sync-window: `sync_window.blocks_sync=True, ends_clock="04:00", manual_sync=False`, evidence = the 01:55
  `sync-skipped` / "deny window active" event; self_heal ALLOW, sync_window REQUIRE_APPROVAL on both actions;
  `out_of_band.regress_by = 04:00`.
- gitops-revert-conflict: `revert.mode="field_patch"`, `set={tcp.maxConnections: "200"}`,
  `keep=[http1MaxPendingRequests="10" from f3e8d21, change record CHG-2207, is_emergency]`; direct_apply REFUSED by
  self_heal, git_pr needs approval.
- gitops-flux-slow: `owner.type="flux", interval_seconds=600, silent=True`; `out_of_band.within_seconds=600`, reason
  "within 10 minutes"; `flap.regressions=[01:45 audit patch -> 01:54 flux "drift corrected", 9 min]`;
  `verify_hold_seconds=660`.

### AWAITING_APPROVAL -> EXECUTING -> VERIFYING — run the Git action as a saga

Use this for an action whose `channel == "git_pr"` instead of `_execute_effect`:

```python
from app.adapters import git_pr
from app.domain import gitops, saga

port = git_pr.LocalGitRemediation(git_pr.DATA_DIR / inc["id"])          # "simulated: local repository"
port.seed(finding, gitops.list_git_records(inc["bundle"]["config_revisions"], finding))   # idempotent
ctx = {"action": action, "finding": finding, "env": _env(inc, cfg), "approvals": inc["approvals"],
       "revert": inc["gitops"]["revert"], "gitops": inc["gitops"],
       "verify": lambda ctx: {...cause_removed, symptom_resolved, reason...},
       "done": inc.setdefault("saga_done", {}).setdefault(action["id"], {})}
record = saga.run_remediation(port, ctx)
inc["saga"] = record            # store it; write one event per record["steps"] entry and per compensation
```

- `ctx["done"]` must be stored on the incident: a resumed call replays finished steps (`status: "replayed"`) and
  never repeats a side effect. Do not store `ctx["port"]` or `ctx["verify"]` (not JSON).
- Return shape: `{status: completed|paused|compensated|compensation_failed, steps: [{step, idempotency_key, status
  (done|replayed|waiting|failed), reason, output}], compensations: [{step, ok, reason}], action, revert_mode}`.
- Step order: `safety_chain` -> `open_revert_pr` -> `approval_and_ci` -> `merge` -> `sync_confirmed` -> `verify`.
  `paused` at `approval_and_ci` = waiting for an approval bound to `action["hash"]` (the chain is re-run, so a kill
  switch turned on while waiting stops it); `paused` at `sync_confirmed` = deny window ("deny window ends 04:00").
  Call `run_remediation` again after `approve` and after the window ends (or set `ctx["manual_sync_approved"]=True`
  when the window allows manual sync and a human approved it).
- Lifecycle mapping: `paused` at approval -> AWAITING_APPROVAL; `merge` done -> EXECUTING; `sync_confirmed` done ->
  VERIFYING; `completed` with `verify` output `outcome="resolved"` -> RESOLVED; `outcome="held_follow_up"` (cause
  removed, symptom persists) -> PLANNING with the one held step below; `compensated` -> ESCALATED (no retry loop).
- `revert.mode == "conflict"` fails `open_revert_pr` before anything is written (a later commit changed the same
  field: a human chooses).

### VERIFYING for scenario M (and any finding with a later restoring commit)

`application/advanced._mark_already_reverted` already sets `finding.kind = "cause_removed_symptom_persists"`. In
`verify` (or right after attribution for M), call:

```python
from app.domain import recovery
result = recovery.verify_after_revert(advanced.load_doc(inc["fixture"]), inc["bundle"], finding,
                                      inc["service"], cfg["slo"]["objective"], cfg["recovery"]["hold_minutes"],
                                      cfg["remediation"]["default_channel"])
```

Return shape: `{applies, verdict ("recovered"/"cause_removed_symptom_persists"/"cause_present"/"hold_incomplete"),
cause_removed, symptom_resolved, revert {id, commit, at, synced_at, author, merged_by}, cause_reason, symptom_reason,
signals {cause: [...], new: [...]}, post_window {first_point, last_point, minutes, from, to, bad, total, error_ratio,
burn, label: "measured on fixture"}, second_revert {proposed: False, why}, next_step (action or None), reason}`.

M on the shipped seed: revert aa31b78 at 01:50 (point 4305), post window 4305-4319 (15 min), cause signals UO /
cx_overflow / rq_pending_overflow flat -> `cause_removed=True`; availability 10.05% errors, burn 100.5x ->
`symptom_resolved=False`; new signals = 503 "-" at both reporters for ledger-service. `next_step` is ONE action
`ACT-SHED-1`, `action="shed_load"`, target `payments-api -> ledger-service`, `shed_fraction` = the measured
post-revert error ratio, `held=True`; `safety.run_chain` on it returns `needs_approval` (autonomy: shed_load is L2) even
at L3. Add it to `inc["plan"]["actions"]` and run the chain as for any action; never propose a second revert.

## Known limits

- `git_pr.confirm_sync` is simulated (no cluster); it only checks the revision is on `main`.
- Sync-window times use `zoneinfo` when tz data exists; on Windows (no `tzdata`) the incident clock's +06:00 is used,
  which equals Asia/Dhaka.
- Flap detection reads controller events only (audit patch -> "drift corrected" / self-heal sync); Part I G has no
  such events, so G shows the prediction, not an observed flap.
- The fixtures carry no retry series, so M's "metastable retry storm" is inferred from the hand-over between error
  classes in the same minute; the shed fraction is the measured error ratio, not a tuned value.
