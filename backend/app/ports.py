"""Ports (backend/app/ports.py) — the interfaces the domain core needs from the outside world (statement section 19).

Full Flow:
  STEP 1: Each driven port is a Protocol: what the application asks for, never how an adapter does it
  STEP 2: ADAPTERS maps each port to the adapters that implement it today and the configuration key that selects one
  STEP 3: tests/test_architecture.py checks that every listed adapter module exists and provides the port's functions,
          and that the domain imports nothing outside the standard library and app.domain
"""

from __future__ import annotations

from typing import Protocol


class MetricsQuery(Protocol):
    def query_metric(self, name: str, labels: dict, window: tuple[str, str]) -> list[dict]: ...


class LogQuery(Protocol):
    def query_logs(self, service: str | None, window: tuple[str, str]) -> list[dict]: ...


class TraceQuery(Protocol):
    def query_spans(self, trace_id: str | None, service: str | None, window: tuple[str, str]) -> list[dict]: ...


class ChangeEvent(Protocol):
    def list_changes(self, bundle: dict) -> list[dict]: ...


class Remediation(Protocol):
    def open_pr(self, revert: dict, action: dict) -> dict: ...
    def merge(self, pr: str) -> dict: ...


class Reasoning(Protocol):
    def read(self, incident: dict, cfg: dict) -> dict: ...


class Notification(Protocol):
    def send_notification(self, conn, job: dict) -> dict: ...


class AuditStore(Protocol):
    def add_event(self, conn, entity_id: str, event_type: str, actor: str, role: str | None, note: str,
                  data: dict | None = None, scenario_ts: str | None = None) -> None: ...
    def history(self, entity_id: str) -> list[dict]: ...


class Clock(Protocol):
    def now_utc(self) -> str: ...


class IncidentCommand(Protocol):
    """Driving port: the API routes and the console call these; nothing else changes incident state."""

    def run_scenario(self, scenario_id: str, reading: str | None, edits: dict | None, actor: str) -> dict: ...
    def decide_attribution(self, incident_id: str, decision: str, actor: str, role: str, rationale: str, correction: dict | None) -> dict: ...
    def approve(self, incident_id: str, action_id: str, decision: str, actor: str, role: str, rationale: str, edited_args: dict | None) -> dict: ...
    def execute(self, incident_id: str, action_id: str, idempotency_key: str, actor: str, role: str) -> tuple[int, dict]: ...
    def verify(self, incident_id: str, actor: str, role: str) -> dict: ...
    def close(self, incident_id: str, actor: str, role: str, note: str) -> dict: ...


# Port -> (adapter module, functions it provides, how it is selected). Telemetry ports have a fixture adapter (the
# replayed incident bundle) and a live adapter (the SQLite tables the OpenTelemetry Collector writes into).
ADAPTERS: dict[str, list[dict]] = {
    "MetricsQuery": [
        {"module": "app.ai.tools", "provides": ["query_metrics"], "kind": "fixture (incident bundle)"},
        {"module": "app.adapters.telemetry_store", "provides": ["query_metric"], "kind": "live (Collector -> SQLite)"},
    ],
    "LogQuery": [
        {"module": "app.ai.tools", "provides": ["query_logs"], "kind": "fixture (incident bundle)"},
        {"module": "app.adapters.telemetry_store", "provides": ["query_logs"], "kind": "live (Collector -> SQLite)"},
    ],
    "TraceQuery": [
        {"module": "app.ai.tools", "provides": ["get_trace"], "kind": "fixture (incident bundle)"},
        {"module": "app.adapters.telemetry_store", "provides": ["query_spans"], "kind": "live (Collector -> SQLite)"},
    ],
    "ChangeEvent": [
        {"module": "app.adapters.advanced", "provides": ["to_bundle"], "kind": "fixture: git, gitops, k8s audit, feature flags"},
        {"module": "app.ai.tools", "provides": ["list_changes"], "kind": "agent tool over the same records"},
    ],
    "Remediation": [
        {"module": "app.application.service", "provides": ["_execute_effect"], "kind": "simulated cluster (channel direct_apply)"},
        {"module": "app.adapters.git_pr", "provides": ["LocalGitRemediation"], "kind": "Git pull request (channel git_pr, local repository)"},
    ],
    "Reasoning": [
        {"module": "app.ai.reasoning", "provides": ["read", "run_fault_adapter"], "kind": "llm | rules | fault (setting reasoning_adapter)"},
    ],
    "Notification": [
        {"module": "app.application.service", "provides": ["send_notification"], "kind": "simulated pager, through the outbox"},
    ],
    "AuditStore": [
        {"module": "app.adapters.store", "provides": ["add_event", "history", "transaction"], "kind": "SQLite, WAL, shared by every instance"},
    ],
    "Clock": [
        {"module": "app.adapters.store", "provides": ["now_utc"], "kind": "wall clock; scenario time comes from the fixture"},
    ],
    "IncidentCommand": [
        {"module": "app.application.service", "provides": ["run_scenario", "decide_attribution", "approve", "execute", "verify", "close"],
         "kind": "driving port, called by app.main routes"},
    ],
}
