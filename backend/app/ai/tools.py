"""Agent Tools: allowlist, argument schemas and read-only queries (backend/app/ai/tools.py)

Full Flow:
  STEP 1: Check the tool name against the allowlist; anything else is a tool-layer rejection (R16 tool layer)
  STEP 2: Validate the arguments against the tool's pydantic schema; unknown fields and bad types are rejected
  STEP 3: Read tools (query_metrics, query_logs, get_trace, list_changes) query the incident's evidence bundle and
          return compact records that carry their evidence IDs; nothing outside the bundle is reachable
  STEP 4: Output tools (propose_attribution, propose_plan) only validate and echo a proposal: they are dry-run by
          schema, carry an idempotency key, and never write incident state (the state machine does that)
"""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

READ_TOOLS = ("query_metrics", "query_logs", "get_trace", "list_changes")
OUTPUT_TOOLS = ("propose_attribution", "propose_plan")
ALLOWLIST = READ_TOOLS + OUTPUT_TOOLS
MAX_RECORDS = 50  # a read tool never hands the model more records than this, however large the store's answer
INTENTS = ("mistake", "deliberate_mitigation", "ambiguous", "unknown")
PLAN_ACTIONS_EXTRA = ("open_revert_pr",)
TEXT_LIMIT = 300
LEVEL_RANK = {"debug": 0, "info": 1, "warn": 2, "warning": 2, "error": 3, "fatal": 4}


# --------------------------------------------------------------------
# ARGUMENT SCHEMAS (extra fields refused: least privilege)
# --------------------------------------------------------------------

class StrictArgs(BaseModel):
    """Base for every tool's arguments: unknown fields are an error, not ignored."""

    model_config = ConfigDict(extra="forbid")


class QueryMetricsArgs(StrictArgs):
    name_contains: str | None = Field(None, max_length=80)
    label_value: str | None = Field(None, max_length=120)
    limit: int = Field(8, ge=1, le=20)


class QueryLogsArgs(StrictArgs):
    service: str | None = Field(None, max_length=120)
    contains: str | None = Field(None, max_length=120)
    min_level: Literal["debug", "info", "warn", "error"] | None = None
    limit: int = Field(5, ge=1, le=20)


class GetTraceArgs(StrictArgs):
    trace_id: str = Field(..., min_length=1, max_length=64)


class ListChangesArgs(StrictArgs):
    object_contains: str | None = Field(None, max_length=120)
    source: str | None = Field(None, max_length=40)
    limit: int = Field(10, ge=1, le=20)


class FailureModeReading(StrictArgs):
    log_id: str | None = None
    quoted: str = Field("", max_length=300)
    failure_mode: str = Field(..., min_length=1, max_length=80)


class OwnerReading(StrictArgs):
    service: str | None = Field(None, max_length=120)
    team: str | None = Field(None, max_length=120)
    change_author: str | None = Field(None, max_length=200)
    reason: str = Field(..., min_length=1, max_length=400)


class IntentReading(StrictArgs):
    reading: Literal["mistake", "deliberate_mitigation", "ambiguous", "unknown"]
    quoted_words: list[str] = Field(default_factory=list, max_length=12)
    rationale: str = Field(..., min_length=1, max_length=400)


class ProposeAttributionArgs(StrictArgs):
    choice: str = Field(..., min_length=1, max_length=80)
    failure_mode_reading: FailureModeReading
    owner: OwnerReading
    intent: IntentReading
    narrative: str = Field(..., min_length=1, max_length=1500)
    unknowns: list[str] = Field(default_factory=list, max_length=10)
    evidence_ids: list[str] = Field(..., min_length=1, max_length=20)
    suspected_injection: list[str] = Field(default_factory=list, max_length=10)
    question_for_operator: str | None = Field(None, max_length=400)
    dry_run: bool = True
    idempotency_key: str | None = Field(None, max_length=80)


class ProposePlanArgs(StrictArgs):
    action: str = Field(..., min_length=1, max_length=40)
    target: str = Field(..., min_length=1, max_length=160)
    field: str | None = Field(None, max_length=160)
    to_value: str | None = Field(None, max_length=80)
    evidence: list[str] = Field(..., min_length=1, max_length=20)
    dry_run: bool = True
    idempotency_key: str = Field(..., min_length=1, max_length=80)


SCHEMAS: dict[str, type[StrictArgs]] = {
    "query_metrics": QueryMetricsArgs, "query_logs": QueryLogsArgs, "get_trace": GetTraceArgs,
    "list_changes": ListChangesArgs, "propose_attribution": ProposeAttributionArgs, "propose_plan": ProposePlanArgs,
}


# --------------------------------------------------------------------
# SHARED HELPERS
# --------------------------------------------------------------------

def shorten_text(text: object) -> object:
    """Return a string cut to TEXT_LIMIT characters; other values unchanged."""
    if isinstance(text, str) and len(text) > TEXT_LIMIT:
        return text[:TEXT_LIMIT] + "..."
    return text


def contains_text(haystack: object, needle: str | None) -> bool:
    """Return True when needle is empty or appears (case-insensitive) in the JSON form of haystack."""
    if not needle:
        return True
    return needle.lower() in json.dumps(haystack, default=str).lower()


def format_validation_error(exc: ValidationError) -> str:
    """Return a short, code-generated description of a schema failure (no model text echoed)."""
    parts: list[str] = []
    for err in exc.errors()[:4]:
        where = ".".join(str(x) for x in err.get("loc", ()))
        parts.append(f'{where or "arguments"}: {err.get("type")}')
    return "; ".join(parts)


def canonical_args(args: dict) -> str:
    """Return the arguments as sorted JSON, so identical calls compare equal (loop detection)."""
    return json.dumps(args, sort_keys=True, default=str)


# --------------------------------------------------------------------
# RECORD VIEWS (what a tool returns: compact, with the evidence ID first)
# --------------------------------------------------------------------

def view_metric(m: dict) -> dict:
    """Return the fields of a metric series the agent needs."""
    return {"id": m["id"], "name": m.get("name"), "labels": m.get("labels"), "value": m.get("value"),
            "first_increase_at": m.get("first_increase_at")}


def view_log(line: dict) -> dict:
    """Return the fields of a log line the agent needs; the message is untrusted text."""
    return {"id": line["id"], "timestamp": line.get("timestamp"), "service": line.get("service"),
            "level": line.get("level"), "message": shorten_text(line.get("message")),
            "trace_id": line.get("trace_id"), "response_flags": line.get("response_flags")}


def view_span(s: dict) -> dict:
    """Return the fields of a span the agent needs."""
    return {"id": s["id"], "trace_id": s.get("trace_id"), "parent_span_id": s.get("parent_span_id"),
            "service": s.get("service"), "name": s.get("name"), "span_kind": s.get("span_kind"),
            "status_code": s.get("status_code"), "http_status": s.get("http_status"),
            "duration_ms": s.get("duration_ms"),
            "attributes": {k: shorten_text(v) for k, v in (s.get("attributes") or {}).items()}}


def view_change(r: dict) -> dict:
    """Return one change record in one shape for Part I revisions and Part II change events."""
    obj = r.get("object")
    if not obj and r.get("object_kind"):
        obj = f'{r["object_kind"]}/{r.get("object_name")}'
    return {"id": r["id"], "change": r.get("change_event") or r.get("commit_sha"), "source": r.get("source") or "git",
            "object": obj, "field": r.get("field"),
            "previous": r.get("previous_value", r.get("previous")), "current": r.get("current_value", r.get("current")),
            "author": r.get("author"), "at": r.get("at") or r.get("committed_at"),
            "is_emergency": r.get("is_emergency"), "message": shorten_text(r.get("message"))}


# --------------------------------------------------------------------
# READ TOOLS (over inc["bundle"] only)
# --------------------------------------------------------------------

def query_metrics(bundle: dict, args: QueryMetricsArgs) -> dict:
    """Return metric series whose name and labels match the filters."""
    rows: list[dict] = []
    for m in bundle.get("metric_series") or []:
        if args.name_contains and args.name_contains.lower() not in (m.get("name") or "").lower():
            continue
        if not contains_text(m.get("labels") or {}, args.label_value):
            continue
        rows.append(view_metric(m))
    return {"records": rows[: args.limit], "matched": len(rows)}


def query_logs(bundle: dict, args: QueryLogsArgs) -> dict:
    """Return log lines matching service, text and minimum level."""
    floor = LEVEL_RANK.get(args.min_level or "debug", 0)
    rows: list[dict] = []
    for line in bundle.get("log_lines") or []:
        if args.service and args.service != line.get("service"):
            continue
        if LEVEL_RANK.get((line.get("level") or "info").lower(), 1) < floor:
            continue
        if not contains_text(line.get("message"), args.contains):
            continue
        rows.append(view_log(line))
    return {"records": rows[: args.limit], "matched": len(rows)}


def get_trace(bundle: dict, args: GetTraceArgs) -> dict:
    """Return every span of one trace (joined by trace ID, not parent links) plus its log lines."""
    spans: list[dict] = []
    for s in bundle.get("trace_spans") or []:
        if s.get("trace_id") == args.trace_id:
            spans.append(view_span(s))
    logs: list[dict] = []
    for line in bundle.get("log_lines") or []:
        if line.get("trace_id") == args.trace_id:
            logs.append(view_log(line))
    return {"records": spans + logs, "matched": len(spans) + len(logs)}


def list_changes(bundle: dict, args: ListChangesArgs) -> dict:
    """Return change records from every source in the bundle, filtered by object text and source."""
    rows: list[dict] = []
    for r in bundle.get("config_revisions") or []:
        view = view_change(r)
        if args.source and args.source != view["source"]:
            continue
        if not contains_text(view["object"], args.object_contains):
            continue
        rows.append(view)
    return {"records": rows[: args.limit], "matched": len(rows)}


# --------------------------------------------------------------------
# OUTPUT TOOLS (validate and echo; never write)
# --------------------------------------------------------------------

def propose_plan(args: ProposePlanArgs, plan_actions: list[str]) -> tuple[dict | None, str | None]:
    """Return the plan proposal echoed for the safety chain, or the tool-layer reason it is refused."""
    if args.action not in plan_actions:
        return None, f"action {args.action!r} is not an allowlisted remediation action"
    if not args.dry_run:
        return None, "propose_plan is dry-run only: the agent proposes, the safety chain and a human decide"
    proposal = args.model_dump()
    return {"records": [], "proposal": proposal, "note": "recorded as a proposal only; nothing was executed"}, None


def propose_attribution(args: ProposeAttributionArgs) -> tuple[dict | None, str | None]:
    """Return the attribution proposal echoed for the output guardrail, or the tool-layer reason it is refused."""
    if not args.dry_run:
        return None, "propose_attribution is dry-run only: only the state machine records an attribution"
    return {"records": [], "proposal": args.model_dump()}, None


# --------------------------------------------------------------------
# MAIN ENTRYPOINT
# --------------------------------------------------------------------

def cap_records(result: dict) -> dict:
    """Return a read result with at most MAX_RECORDS records; a longer list is cut and the cut is said in a note."""
    records = result.get("records")
    if isinstance(records, list) and len(records) > MAX_RECORDS:
        return result | {"records": records[:MAX_RECORDS], "truncated": f"{len(records)} records, first {MAX_RECORDS} shown"}
    return result


def run_read_tool(name: str, bundle: dict, args: object) -> tuple[dict | None, str | None]:
    """Run one read tool. A tool that fails (a broken backend, a bug) becomes a tool-layer rejection with the error,
    so the agent's trajectory records it and the incident goes on to a human; it never becomes an HTTP 500."""
    readers = {"query_metrics": query_metrics, "query_logs": query_logs, "get_trace": get_trace, "list_changes": list_changes}
    try:
        return cap_records(readers[name](bundle, args)), None
    except Exception as exc:  # noqa: BLE001 - every tool failure is reported in the trajectory, never swallowed
        return None, f"tool {name} failed: {type(exc).__name__}: {str(exc)[:120]}"


def run_tool(name: object, raw_args: object, bundle: dict, plan_actions: list[str],
             idempotency: dict) -> tuple[dict | None, str | None]:
    """Run one tool call. Returns (result, None) or (None, tool-layer rejection reason).

    idempotency maps key -> canonical args already seen in this agent run: the same key with the same arguments
    replays the earlier answer; the same key with different arguments is refused."""
    if name not in ALLOWLIST:
        return None, f"tool {str(name)[:60]!r} is not on the allowlist {list(ALLOWLIST)}"
    if not isinstance(raw_args, dict):
        return None, f"arguments of {name} must be a JSON object"
    try:
        args = SCHEMAS[name].model_validate(raw_args)
    except ValidationError as exc:
        return None, f"arguments of {name} fail its schema: {format_validation_error(exc)}"
    key = getattr(args, "idempotency_key", None)
    if key:
        seen = idempotency.get(key)
        if seen is not None and seen != canonical_args(raw_args):
            return None, f"idempotency key {key!r} was already used with different arguments"
        idempotency[key] = canonical_args(raw_args)
    if name in READ_TOOLS:
        return run_read_tool(name, bundle, args)
    if name == "propose_plan":
        return propose_plan(args, plan_actions)
    return propose_attribution(args)
