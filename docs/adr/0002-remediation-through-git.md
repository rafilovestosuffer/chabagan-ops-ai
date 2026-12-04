# ADR 0002: Remediation through Git without fighting the GitOps controller

Status: accepted (4 Dec 2026, commits `1fa350a`, `55c7fa2`). Statement R11, Figure 10, errata 9 and 11.

## Context

The configuration that broke payments-api lives in a Git repository that a GitOps controller watches. A direct fix to
the cluster is an out-of-band change:

- Argo CD with `self_heal` puts the Git value back within about 30 s, with a growing backoff, so the error rate flaps
  (scenario G, erratum 9).
- A Flux-style controller has no self-heal flag; it re-applies Git on its interval, so a direct fix regresses silently
  after up to 10 minutes (variant `gitops-flux-slow`, erratum 11: "30 s holds for Argo CD, not Flux").
- A deny sync window can stop the controller from syncing anything, including our revert (variant
  `gitops-sync-window`, window ends 04:00).
- A plain `git revert` of the bad commit can also undo a later `EMERGENCY-` commit on the same object (variant
  `gitops-revert-conflict`).

## Decision

1. Find the owner before planning. `domain/gitops.py::assess` returns the owner (Argo CD app with self-heal and backoff,
   or Flux with its interval), the sync window state and its end time, an out-of-band prediction ("regresses within
   10 minutes", `silent: true` for Flux), flap history read from controller events, and the revert plan. The result is
   stored on the incident (`inc["gitops"]`) and shown in the console card "Remediation through Git".
2. Guards in the safety chain (`domain/safety.py`, order set in `backend/config/platform.toml [safety] guards`):
   - `self_heal`: REFUSES `direct_apply` when an owner will undo it (Argo self-heal or Flux interval), with the reason
     and "use the git_pr channel". When a deny window currently blocks the owning Argo CD app it ALLOWS, because the
     controller cannot self-heal now, and leaves the decision to the next guard.
   - `sync_window`: while a deny window blocks the owner, returns `[safety] sync_window_decision` (default
     `REQUIRE_APPROVAL`, or `REFUSE`) with the window's end ("deny window ends 04:00").
   - `emergency`: holds a change whose message matches `^EMERGENCY-` and names its change record.
3. Remediation through Git runs as a Saga (`domain/saga.py`, ADR pattern Command + Saga): safety chain -> open revert PR
   -> human approval + CI -> merge -> sync confirmed -> verify. Each step has an idempotency key, a precondition
   (READY / WAIT / FAIL), an execute and a compensate. On failure the completed steps are compensated in reverse
   (merge is undone by a new revert commit, then the PR branch is deleted). Finished steps are stored in
   `inc["saga_done"]`, so a resumed saga replays them (`status: replayed`) and never repeats a side effect.
4. Field-level patch: when a later commit changed the same object, `gitops.assess` returns `revert.mode = field_patch`
   with `set` (fields to restore) and `keep` (fields from later commits, with their change record). The PR restores
   only the broken field. If a later commit changed the same field, the mode is `conflict` and the saga fails before
   anything is written: a human chooses.
5. A paused saga does not loop. If the deny window blocks the sync, the saga pauses at `sync_confirmed`, the incident
   goes to ESCALATED with "Git revert merged; saga paused at sync: deny window ends 04:00", and a human decides
   (`service._run_git_saga`).
6. Verification waits longer than the controller's undo time: `verify_hold_seconds` = controller interval + margin
   (`[gitops] verify_hold_margin_seconds = 60`; Flux 600 s -> 660 s).
7. The Git side runs on a real local repository (`adapters/git_pr.py`, labelled "simulated: local repository"): one
   repository per incident under `backend/data/gitops-repo/`, seeded with the object YAML and one commit per recorded
   change; `git merge --no-ff` on approval. CI and controller sync are simulated (CI checks that the YAML parses,
   restored fields have the old value and kept fields are untouched; sync checks that the revision is on `main`).

Evidence: `backend/tests/test_gitops.py` (sync window with its end time, field patch keeping the emergency commit,
Flux silent regression, `test_saga_compensates_in_reverse`, resume without repeating steps, failed verify undoes the
merge then closes the PR, sync held until the window ends, local git merge and compensation, guard behaviour) and
`backend/tests/test_part2_lifecycle.py` (scenario I resolves through the saga; revert conflict is a field patch that
passes CI; sync window pauses the saga and hands it to a human). Integration notes: `docs/integration/gitops.md`.

## Consequences

- Every Git remediation needs a named human approval (L1/L2); the platform never merges on its own.
- There is no cluster and no controller: sync confirmation and CI are simulated, and the post-action window used by
  Verify is simulated (see ADR 0005). The Git operations themselves are real `git` commands on a local repository.
- Sync-window times use `zoneinfo` when tz data exists; on Windows without `tzdata` the incident clock's +06:00 offset
  is used, which equals Asia/Dhaka.
- Flap detection reads controller events only; Part I scenario G has none, so G shows the prediction, not an observed
  flap.

## Alternatives rejected

- Patch the cluster directly and disable self-heal: fights the controller and changes a control that another team owns.
- Plain `git revert` always: wrong for `gitops-revert-conflict` (would undo the emergency fix).
- Retry the sync until the window opens: a retry loop that the statement forbids; a human owns the wait.
- GitPython or a hosted Git provider API: an extra dependency or a network service; `subprocess` with `git` is enough
  for a local stand-in.
