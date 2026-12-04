"""Unit tests for the safety-chain guards that involve people and the model: no live model is called."""

from datetime import datetime

from app.domain import safety

ENV = {"now": datetime.fromisoformat("2026-12-03T02:05:00+06:00"), "context": {}, "autonomy_level": "L1",
       "safety": {"human_change_hold_minutes": 30, "emergency_pattern": "^EMERGENCY-"},
       "autonomy": {"per_action": {"roll_back": "L2"}}}
ACTION = {"action": "roll_back", "channel": "direct_apply", "target": "DestinationRule/x", "idempotency_class": "idempotent", "blast_radius": "1 object"}
FINDING = {"author": "rakib@x", "author_type": "human", "committed_at": "2026-12-02T18:00:00+06:00", "message": "raise pool"}


def test_ai_intent_can_only_add_a_hold():
    assert safety.guard_ai_intent(ACTION, FINDING, ENV)[0] == "ALLOW"
    held = ENV | {"ai_intent": {"intent_reading": "deliberate_mitigation", "quoted_words": ["hotfix"], "question_for_author": "why?"}}
    assert safety.guard_ai_intent(ACTION, FINDING, held)[0] == "REQUIRE_APPROVAL"
    mistake = ENV | {"ai_intent": {"intent_reading": "mistake"}}
    assert safety.guard_ai_intent(ACTION, FINDING, mistake)[0] == "ALLOW"


def test_old_human_change_passes_recency_but_recent_one_is_held():
    assert safety.guard_human_recency(ACTION, FINDING, ENV)[0] == "ALLOW"
    recent = FINDING | {"committed_at": "2026-12-03T01:43:00+06:00"}
    decision, reason = safety.guard_human_recency(ACTION, recent, ENV)
    assert decision == "REQUIRE_APPROVAL" and "22 min" in reason and "rakib@x" in reason


def test_self_heal_refuses_direct_apply_but_allows_git_pr():
    env = ENV | {"context": {"controllers": [{"name": "argocd", "app": "infra-mesh", "path": "infra/mesh", "self_heal": True, "revert_within_seconds": 30}]}}
    finding = FINDING | {"repository": "infra/mesh"}
    assert safety.guard_self_heal(ACTION, finding, env)[0] == "REFUSE"
    assert safety.guard_self_heal(ACTION | {"channel": "git_pr"}, finding, env)[0] == "ALLOW"
