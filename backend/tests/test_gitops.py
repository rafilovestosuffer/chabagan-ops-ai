"""R11/R12 GitOps-native remediation: the three gitops variants (sync window, revert conflict, Flux), the saga with
compensations, the local-git PR adapter, scenario M (cause removed, symptom persists) and the guard changes."""

import json
from datetime import datetime
from functools import cache

from app import config
from app.adapters import advanced, git_pr
from app.domain import changes, gitops, recovery, safety, saga

CFG = config.defaults()


@cache
def _raw(name: str) -> str:
    return json.dumps(advanced.load(None, name))


def _case(name: str) -> tuple[dict, dict, dict]:
    doc = json.loads(_raw(name))
    bundle = advanced.to_bundle(doc)
    return doc, bundle, changes.analyse(bundle)["finding"]


def _env(bundle: dict, now: str | None = None, level: str = "L1", safety_cfg: dict | None = None) -> dict:
    return {"now": datetime.fromisoformat(now or bundle["context"]["decision_time"]), "context": bundle["context"],
            "safety": safety_cfg or CFG["safety"], "autonomy": CFG["autonomy"], "autonomy_level": level,
            "ai_intent": None, "gitops": CFG["gitops"]}


def _actions(finding: dict, bundle: dict) -> dict[str, dict]:
    plan = safety.build_plan({"finding": finding}, bundle["context"], "direct_apply")
    found: dict[str, dict] = {}
    for action in plan["actions"]:
        if action["action"] == "roll_back":
            found[action["channel"]] = action
    return found


def _approve(action: dict) -> dict:
    return {"action_hash": action["hash"], "decision": "approve", "actor": "rafi", "role": "sre", "rationale": "ok"}


class FakePort:
    """Records every side effect so a test can check order and that nothing ran twice."""

    def __init__(self, ci_ok: bool = True) -> None:
        self.calls: list[str] = []
        self.ci_ok = ci_ok

    def open_pr(self, revert, action):
        self.calls.append("open_pr")
        return {"ok": True, "pr": "revert/x", "reason": "opened"}

    def close_pr(self, pr):
        self.calls.append("close_pr")
        return {"ok": True, "reason": "closed"}

    def run_ci(self, pr, revert):
        self.calls.append("run_ci")
        return {"ok": self.ci_ok, "reason": "ci"}

    def merge(self, pr):
        self.calls.append("merge")
        return {"ok": True, "revision": "abc1234", "reason": "merged"}

    def revert_merge(self, revision):
        self.calls.append("revert_merge")
        return {"ok": True, "reason": "merge undone"}

    def confirm_sync(self, revision):
        self.calls.append("confirm_sync")
        return {"ok": True, "synced_revision": revision, "reason": "synced"}


def _saga_ctx(name: str, verify_result: dict) -> tuple[dict, dict]:
    _, bundle, finding = _case(name)
    action = _actions(finding, bundle)["git_pr"]
    env = _env(bundle)
    facts = gitops.assess(bundle, finding, env["now"], CFG["gitops"])
    ctx = {"action": action, "finding": finding, "env": env, "approvals": [], "revert": facts["revert"],
           "gitops": facts, "verify": lambda ctx: verify_result}
    return ctx, bundle


# ---------- the three gitops variants ----------

def test_sync_window_recognised_with_its_end_time():
    _, bundle, finding = _case("gitops-sync-window")
    env = _env(bundle)
    facts = gitops.assess(bundle, finding, env["now"], CFG["gitops"])
    window = facts["sync_window"]
    assert window["blocks_sync"] and window["kind"] == "deny" and window["ends_clock"] == "04:00"
    assert window["manual_sync"] is False
    assert window["evidence"] and window["evidence"][0]["reason"] == "deny window active"
    assert facts["out_of_band"]["regress_by"].startswith("2026-12-03T04:00")
    actions = _actions(finding, bundle)
    # self-heal is true, but the window pauses it: refusing would be a false positive
    for channel in ("direct_apply", "git_pr"):
        assert safety.guard_self_heal(actions[channel], finding, env)[0] == "ALLOW"
        decision, reason = safety.guard_sync_window(actions[channel], finding, env)
        assert decision == "REQUIRE_APPROVAL" and "deny window ends 04:00" in reason
        verdict = safety.run_chain(actions[channel], finding, env, [])
        assert verdict["verdict"] == "needs_approval"
    assert "would not sync before then" in safety.guard_sync_window(actions["git_pr"], finding, env)[1]


def test_sync_window_decision_comes_from_config_and_window_closes_at_four():
    _, bundle, finding = _case("gitops-sync-window")
    action = _actions(finding, bundle)["git_pr"]
    strict = _env(bundle, safety_cfg=CFG["safety"] | {"sync_window_decision": "REFUSE"})
    assert safety.guard_sync_window(action, finding, strict)[0] == "REFUSE"
    after = _env(bundle, now="2026-12-03T04:30:00+06:00")
    assert safety.guard_sync_window(action, finding, after)[0] == "ALLOW"
    direct = _actions(finding, bundle)["direct_apply"]
    assert safety.guard_self_heal(direct, finding, after)[0] == "REFUSE"


def test_revert_conflict_produces_a_field_patch_that_keeps_the_emergency_commit():
    _, bundle, finding = _case("gitops-revert-conflict")
    revert = gitops.plan_git_revert(bundle["config_revisions"], finding)
    assert revert["mode"] == "field_patch"
    assert revert["set"] == {"trafficPolicy.connectionPool.tcp.maxConnections": "200"}
    kept = revert["keep"][0]
    assert kept["field"] == "trafficPolicy.connectionPool.http.http1MaxPendingRequests" and kept["value"] == "10"
    assert kept["is_emergency"] and kept["change_record"] == "CHG-2207"
    assert "CHG-2207" in revert["reason"] and "EMERGENCY-" in revert["reason"]
    actions = _actions(finding, bundle)
    env = _env(bundle)
    assert safety.guard_self_heal(actions["direct_apply"], finding, env)[0] == "REFUSE"
    assert safety.run_chain(actions["git_pr"], finding, env, [])["verdict"] == "needs_approval"


def test_flux_slow_predicts_the_silent_regression_within_the_interval():
    _, bundle, finding = _case("gitops-flux-slow")
    env = _env(bundle)
    facts = gitops.assess(bundle, finding, env["now"], CFG["gitops"])
    owner, prediction = facts["owner"], facts["out_of_band"]
    assert owner["type"] == "flux" and owner["reverts_out_of_band"] and owner["interval_seconds"] == 600
    assert prediction["will_regress"] and prediction["silent"] and prediction["within_seconds"] == 600
    assert "within 10 minutes" in prediction["reason"]
    regression = facts["flap"]["regressions"][0]
    assert regression["fixed_at"].endswith("01:45:00+06:00") and regression["restored_at"].endswith("01:54:00+06:00")
    assert regression["minutes"] <= owner["interval_seconds"] / 60
    assert facts["verify_hold_seconds"] > owner["interval_seconds"]
    actions = _actions(finding, bundle)
    assert "git_pr" in actions  # Flux has no self_heal key; it is still an owner, so Git is offered
    decision, reason = safety.guard_self_heal(actions["direct_apply"], finding, env)
    assert decision == "REFUSE" and "flux" in reason and "git_pr" in reason


# ---------- saga ----------

def test_saga_compensates_in_reverse():
    undone: list[str] = []

    def step(name: str, ok: bool = True) -> saga.Step:
        def compensate(ctx, output):
            undone.append(name)
            return {"ok": True, "reason": f"undid {name}"}
        return saga.Step(name, name, saga.always_ready, lambda ctx: {"ok": ok, "reason": name}, compensate)

    record = saga.run_saga([step("a"), step("b"), step("c"), step("d", ok=False), step("e")], {})
    assert record["status"] == "compensated"
    assert undone == ["c", "b", "a"]
    assert [c["step"] for c in record["compensations"]] == ["c", "b", "a"]
    assert [s["status"] for s in record["steps"]] == ["done", "done", "done", "failed"]


def test_remediation_saga_waits_for_approval_and_resumes_without_repeating_steps():
    ctx, _ = _saga_ctx("gitops-revert-conflict", {"cause_removed": True, "symptom_resolved": True, "reason": "ok"})
    port = FakePort()
    first = saga.run_remediation(port, ctx)
    assert first["status"] == "paused" and first["steps"][-1]["step"] == "approval_and_ci"
    ctx["approvals"] = [_approve(ctx["action"])]
    second = saga.run_remediation(port, ctx)
    assert second["status"] == "completed" and second["revert_mode"] == "field_patch"
    assert port.calls == ["open_pr", "run_ci", "merge", "confirm_sync"]
    assert second["steps"][1]["status"] == "replayed"


def test_remediation_saga_failed_verify_undoes_merge_then_closes_pr():
    ctx, _ = _saga_ctx("gitops-revert-conflict", {"cause_removed": False, "symptom_resolved": False, "reason": "no"})
    ctx["approvals"] = [_approve(ctx["action"])]
    port = FakePort()
    record = saga.run_remediation(port, ctx)
    assert record["status"] == "compensated"
    assert port.calls[-2:] == ["revert_merge", "close_pr"]


def test_remediation_saga_holds_the_sync_until_the_deny_window_ends():
    ctx, _ = _saga_ctx("gitops-sync-window", {"cause_removed": True, "symptom_resolved": True, "reason": "ok"})
    ctx["approvals"] = [_approve(ctx["action"])]
    record = saga.run_remediation(FakePort(), ctx)
    assert record["status"] == "paused"
    assert record["steps"][-1]["step"] == "sync_confirmed" and "04:00" in record["steps"][-1]["reason"]


# ---------- local-git adapter ----------

def test_local_git_pr_merges_a_field_level_revert_and_keeps_the_emergency_change(tmp_path):
    ctx, bundle = _saga_ctx("gitops-revert-conflict", {"cause_removed": True, "symptom_resolved": True, "reason": "ok"})
    port = git_pr.LocalGitRemediation(tmp_path / "repo")
    records = gitops.list_git_records(bundle["config_revisions"], ctx["finding"])
    seed = port.seed(ctx["finding"], records)
    assert set(seed["commits"]) == {"a41f9c2", "f3e8d21"}
    path = ctx["revert"]["path"]
    before = port.read_tree(path)["spec"]
    assert git_pr.read_field(before, "trafficPolicy.connectionPool.tcp.maxConnections") == "20"
    ctx["approvals"] = [_approve(ctx["action"])]
    record = saga.run_remediation(port, ctx)
    assert record["status"] == "completed", record
    after = port.read_tree(path)["spec"]
    assert git_pr.read_field(after, "trafficPolicy.connectionPool.tcp.maxConnections") == "200"
    assert git_pr.read_field(after, "trafficPolicy.connectionPool.http.http1MaxPendingRequests") == "10"
    assert "EMERGENCY-1142" in port.git("log", "--format=%s")
    assert port.seed(ctx["finding"], records) == seed  # seeding again does not rewrite the repository


def test_local_git_compensation_undoes_the_merge(tmp_path):
    ctx, bundle = _saga_ctx("gitops-revert-conflict", {"cause_removed": False, "symptom_resolved": False, "reason": "no"})
    port = git_pr.LocalGitRemediation(tmp_path / "repo")
    port.seed(ctx["finding"], gitops.list_git_records(bundle["config_revisions"], ctx["finding"]))
    ctx["approvals"] = [_approve(ctx["action"])]
    record = saga.run_remediation(port, ctx)
    assert record["status"] == "compensated"
    spec = port.read_tree(ctx["revert"]["path"])["spec"]
    assert git_pr.read_field(spec, "trafficPolicy.connectionPool.tcp.maxConnections") == "20"
    assert not port.branch_exists(record["steps"][1]["output"]["pr"])


# ---------- scenario M (R12) ----------

def test_m_cause_removed_symptom_persists_and_one_held_load_shedding_step():
    doc, bundle, finding = _case("M")
    result = recovery.verify_after_revert(doc, bundle, finding, "payments-api", 0.999, CFG["recovery"]["hold_minutes"])
    assert result["cause_removed"] is True and result["symptom_resolved"] is False
    assert result["verdict"] == "cause_removed_symptom_persists"
    assert result["post_window"]["first_point"] == 4305 and result["post_window"]["last_point"] == 4319
    assert 0.09 < result["post_window"]["error_ratio"] < 0.11
    assert result["second_revert"]["proposed"] is False
    step = result["next_step"]
    assert step["action"] == "shed_load" and step["target"] == "payments-api -> ledger-service" and step["held"]
    verdict = safety.run_chain(step, finding, _env(bundle, level="L3"), [])
    assert verdict["verdict"] == "needs_approval"
    autonomy = next(d for d in verdict["decisions"] if d["guard"] == "autonomy")
    assert autonomy["decision"] == "REQUIRE_APPROVAL" and "L2" in autonomy["reason"]


def test_recovery_does_not_apply_without_a_revert():
    doc, bundle, finding = _case("I")
    assert recovery.verify_after_revert(doc, bundle, finding, "payments-api", 0.999, 10)["applies"] is False


# ---------- guard units ----------

ACTION = {"action": "roll_back", "channel": "direct_apply", "target": "DestinationRule/x", "idempotency_class": "idempotent",
          "blast_radius": "1 object"}
NOW = datetime.fromisoformat("2026-12-03T02:05:00+06:00")


def _unit_env(controllers: list[dict], windows: list[dict] | None = None) -> dict:
    return {"now": NOW, "context": {"controllers": controllers, "sync_windows": windows or []}, "safety": CFG["safety"]}


def test_self_heal_guard_treats_flux_as_an_owner_and_argo_without_self_heal_as_harmless():
    finding = {"repository": "infra/mesh", "object": "DestinationRule/x"}
    flux = _unit_env([{"name": "flux", "kind": "Kustomization", "path": "infra/mesh", "interval": "10m", "prune": True}])
    assert safety.guard_self_heal(ACTION, finding, flux)[0] == "REFUSE"
    assert safety.guard_self_heal(ACTION | {"channel": "git_pr"}, finding, flux)[0] == "ALLOW"
    calm = _unit_env([{"name": "argocd", "app": "infra-mesh", "path": "infra/mesh", "self_heal": False}])
    assert safety.guard_self_heal(ACTION, finding, calm)[0] == "ALLOW"
    other_repo = _unit_env([{"name": "argocd", "app": "apps", "path": "apps/", "self_heal": True}])
    assert safety.guard_self_heal(ACTION, finding, other_repo)[0] == "ALLOW"


def test_sync_window_guard_ignores_windows_of_other_apps():
    finding = {"repository": "infra/mesh"}
    env = _unit_env([{"name": "argocd", "app": "infra-mesh", "path": "infra/mesh", "self_heal": True}],
                    [{"controller": "argocd", "kind": "deny", "schedule": "0 1 * * *", "duration": "3h", "applications": ["billing"]}])
    assert safety.guard_sync_window(ACTION, finding, env)[0] == "ALLOW"
    assert safety.guard_self_heal(ACTION, finding, env)[0] == "REFUSE"


def test_emergency_guard_names_the_change_record():
    finding = {"message": "EMERGENCY-1142: cap ledger queue", "change_record": "CHG-2207"}
    decision, reason = safety.guard_emergency(ACTION, finding, _unit_env([]))
    assert decision == "REQUIRE_APPROVAL" and "CHG-2207" in reason


def test_gitops_defaults_match_platform_toml():
    assert CFG["gitops"] == gitops.DEFAULTS
    assert CFG["safety"]["sync_window_decision"] == "REQUIRE_APPROVAL"


def _argo_owner() -> dict:
    """An Argo CD owner of infra/mesh, as find_owner returns it."""
    context = {"controllers": [{"name": "argocd", "app": "infra-mesh", "path": "infra/mesh", "self_heal": True}]}
    return gitops.find_owner(context, {"repository": "infra/mesh"})


def test_active_deny_window_overrides_an_active_allow_window():
    owner = _argo_owner()
    allow = {"kind": "allow", "applications": ["infra-mesh"], "active_at_end": True, "manual_sync": True}
    deny = {"kind": "deny", "applications": ["infra-mesh"], "active_at_end": True, "manual_sync": False}
    result = gitops.find_sync_window({"sync_windows": [allow, deny]}, owner, None)
    assert result["blocks_sync"] is True and result["kind"] == "deny" and result["windows_checked"] == 2


def test_allow_windows_none_active_block_sync_and_inactive_deny_does_not():
    owner = _argo_owner()
    allow = {"kind": "allow", "applications": ["infra-mesh"], "active_at_end": False}
    deny = {"kind": "deny", "applications": ["infra-mesh"], "active_at_end": False}
    assert gitops.find_sync_window({"sync_windows": [deny, allow]}, owner, None)["blocks_sync"] is True
    assert gitops.find_sync_window({"sync_windows": [deny]}, owner, None)["blocks_sync"] is False


def test_suspended_flux_kustomization_reverts_nothing_and_says_so():
    flux = {"name": "flux", "kind": "Kustomization", "path": "infra/mesh", "interval": "10m", "suspend": True}
    owner = gitops.find_owner({"controllers": [flux]}, {"repository": "infra/mesh"})
    assert owner["reverts_out_of_band"] is False and "suspend" in owner["reason"]
    running = gitops.find_owner({"controllers": [dict(flux, suspend=False)]}, {"repository": "infra/mesh"})
    assert running["reverts_out_of_band"] is True
