"""Application Service Facade (backend/app/application/service.py)

Connects the three ordered application service modules into one unified entrypoint so every caller
(main.py, runner.py, controls.py, ports.py, tests) executes the lifecycle stages in strict order:

Full Flow:
  STAGE 1: incident_service  — Collect -> Observe -> Detect -> Reasoning -> Plan & Safety Chain -> View
  STAGE 2: approval_service  — Human attribution decisions, plan edits, approvals & runtime config re-evaluation
  STAGE 3: execution_service — Idempotent dispatch, outbox handlers, Git remediation saga, verify & close
"""

from __future__ import annotations

from app.application import approval_service, execution_service, incident_service

# --------------------------------------------------------------------
# ORDERED STAGE PIPELINE
# --------------------------------------------------------------------

STAGES = (incident_service, approval_service, execution_service)

# --------------------------------------------------------------------
# STAGE 1: INCIDENT SERVICE (Collect -> Observe -> Attribute -> Plan -> View)
# --------------------------------------------------------------------

ApiError = incident_service.ApiError
SYSTEM = incident_service.SYSTEM

_transition = incident_service._transition
_env = incident_service._env
_intent_reading = incident_service._intent_reading
_load = incident_service._load
_authorise = incident_service._authorise
_apply_edits = incident_service._apply_edits
_correction_signature = incident_service._correction_signature
_percent = incident_service._percent
_controller_evidence = incident_service._controller_evidence
_dispatch = incident_service._dispatch
run_inline_jobs = incident_service.run_inline_jobs

observe = incident_service.observe
metric_path = incident_service.metric_path
_new_request_incident = incident_service._new_request_incident
_window_minutes = incident_service._window_minutes
_request_timeline = incident_service._request_timeline
_record_detection = incident_service._record_detection
_decide_after_reasoning = incident_service._decide_after_reasoning
_reuse_correction = incident_service._reuse_correction
_record_agent_steps = incident_service._record_agent_steps
_agent_may_continue = incident_service._agent_may_continue
_set_severity = incident_service._set_severity
_plan = incident_service._plan
_explain_git_revert = incident_service._explain_git_revert
_note_flap_range = incident_service._note_flap_range
_channel = incident_service._channel
_recovery_plan = incident_service._recovery_plan
_evaluate = incident_service._evaluate

run_scenario = incident_service.run_scenario
view = incident_service.view

# --------------------------------------------------------------------
# STAGE 2: APPROVAL SERVICE (Confirm/Correct -> Approve/Edit -> Config)
# --------------------------------------------------------------------

INTENTS = approval_service.INTENTS

decide_attribution = approval_service.decide_attribution
_apply_correction = approval_service._apply_correction
_validate_edit = approval_service._validate_edit
_find_edit_problem = approval_service._find_edit_problem
approve = approval_service.approve
change_config = approval_service.change_config
_check_setting = approval_service._check_setting
_reevaluate_waiting = approval_service._reevaluate_waiting
_record_objective_change = approval_service._record_objective_change
_within_action_budget = approval_service._within_action_budget

# --------------------------------------------------------------------
# STAGE 3: EXECUTION SERVICE (Execute -> Outbox/Saga -> Verify -> Close)
# --------------------------------------------------------------------

execute = execution_service.execute
apply_queued_action = execution_service.apply_queued_action
_run_git_saga = execution_service._run_git_saga
record_set = execution_service.record_set
send_notification = execution_service.send_notification
expire_approval = execution_service.expire_approval
_execute_effect = execution_service._execute_effect
verify = execution_service.verify
close = execution_service.close
