"""Similar Past Incidents (backend/app/application/precedents.py)

Full Flow:
  STEP 1: Build the precedent corpus: closed incidents a human has handled (RESOLVED, or ESCALATED after a human
          confirmed or corrected the cause), never one that carried a prompt-injection flag (OWASP ASI06: no poisoned
          memory), never the incident itself
  STEP 2: Describe each incident in words from structured fields only: failure mode, cause kind, object KIND and the
          changed field paths with their direction, outcome, and the operator's own decisions. No service or object
          name and no raw log or commit text goes into the description (names are the statement's similarity trap)
  STEP 3: Filter by structure (same failure mode, or same object kind and a shared changed field), then rank the rest
          by the meaning of their cause descriptions (retrieval.py, cosine of gemini-embedding-2 vectors); incidents
          with the same cause are one row, shown by the one a human corrected
  STEP 4: Offer, never apply: when a precedent's operator corrected the change's intent, the card offers that reading
          for a human to accept (POST /attribution, decision 'correct'); the precedent's object is always named, and a
          different object is labelled as such

R14 "reuse operator corrections". The precedent is shown as context, never cited as evidence and never used by the
safety chain unless a human accepts the suggestion, which is then recorded as that human's correction.
"""

from __future__ import annotations

from app import config as config_mod
from app.adapters import store
from app.ai import retrieval
from app.application.service import ApiError

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

HUMAN_DECISIONS = ("human_confirmed", "human_corrected", "correction_reused")
TOP_K = 3


# --------------------------------------------------------------------
# SHARED HELPERS
# --------------------------------------------------------------------

def read_finding(inc: dict) -> dict:
    """Return the attribution finding of an incident (empty dict when there is none)."""
    return (inc.get("attribution") or {}).get("finding") or {}


def read_object_kind(inc: dict) -> str | None:
    """Return the kind of the changed object ('DestinationRule' from 'DestinationRule/ledger-service'), never its name."""
    obj = read_finding(inc).get("object")
    if not obj:
        return None
    return str(obj).split("/")[0]


def read_field_changes(inc: dict) -> list[dict]:
    """Return [{field, direction}] for the changed fields (lowered, raised or changed)."""
    changes: list[dict] = []
    for f in read_finding(inc).get("fields") or []:
        before, after = f.get("previous_value"), f.get("current_value")
        direction = "changed"
        try:
            direction = "lowered" if float(after) < float(before) else "raised"
        except (TypeError, ValueError):
            pass
        changes.append({"field": f.get("field"), "direction": direction})
    return changes


def read_failure_mode(inc: dict) -> str | None:
    """Return the failure mode the classifier named ('-' and empty count as none)."""
    mode = (inc.get("attribution") or {}).get("failure_mode")
    return None if mode in (None, "", "-", "unknown") else str(mode)


# --------------------------------------------------------------------
# STEP 1: CORPUS
# --------------------------------------------------------------------

def is_precedent(inc: dict) -> bool:
    """Return True for a closed incident a human has handled and whose data carried no injection flag."""
    if (inc.get("ai") or {}).get("injection_flags"):
        return False
    if inc.get("status") == "RESOLVED":
        return True
    decided = (inc.get("attribution_decision") or {}).get("state") in HUMAN_DECISIONS
    return inc.get("status") == "ESCALATED" and decided


def collect_precedents(exclude_id: str) -> list[dict]:
    """Return every incident that may serve as a precedent, except the one being looked at."""
    found: list[dict] = []
    for inc in store.list_incidents():
        if inc["id"] != exclude_id and is_precedent(inc):
            found.append(inc)
    return found


# --------------------------------------------------------------------
# STEP 2: DESCRIBE IN WORDS (structured fields only)
# --------------------------------------------------------------------

def describe_cause(inc: dict) -> str:
    """Return the cause part of a description: failure mode, cause kind, object kind and changed fields."""
    parts = [f'failure mode {read_failure_mode(inc) or "none named"}',
             f'cause kind {read_finding(inc).get("kind") or (inc.get("attribution") or {}).get("status") or "unknown"}']
    kind = read_object_kind(inc)
    if kind:
        fields = ", ".join(f'{c["field"]} {c["direction"]}' for c in read_field_changes(inc))
        parts.append(f"change to a {kind}: {fields}")
    return "; ".join(parts)


def describe_human_decisions(inc: dict) -> str:
    """Return what operators decided: the intent reading they set and their rationales."""
    parts: list[str] = []
    for c in inc.get("corrections") or []:
        reading = (c.get("intent_reading") or {}).get("after")
        if reading:
            parts.append(f'operator corrected the intent to {reading}: {c.get("rationale") or ""}')
    decision = inc.get("attribution_decision") or {}
    if decision.get("state") == "human_confirmed":
        parts.append(f'operator confirmed the cause: {decision.get("rationale") or ""}')
    return "; ".join(parts)


def describe_precedent(inc: dict) -> str:
    """Return the words a precedent is searched by: its cause, its outcome and the human decisions."""
    text = f'{describe_cause(inc)}; outcome {inc.get("status")}'
    human = describe_human_decisions(inc)
    return f"{text}; {human}" if human else text


# --------------------------------------------------------------------
# STEP 3: FILTER BY STRUCTURE, RANK BY MEANING
# --------------------------------------------------------------------

def share_structure(current: dict, other: dict) -> bool:
    """Return True when two incidents share a failure mode, or an object kind and at least one changed field."""
    mode = read_failure_mode(current)
    if mode and mode == read_failure_mode(other):
        return True
    kind = read_object_kind(current)
    if not kind or kind != read_object_kind(other):
        return False
    fields = {c["field"] for c in read_field_changes(current)}
    for change in read_field_changes(other):
        if change["field"] in fields:
            return True
    return False


def read_suggestion(current: dict, other: dict) -> dict | None:
    """Return the intent reading an operator set on the precedent, when the current incident could take one."""
    if not read_finding(current).get("change_event"):
        return None
    for c in reversed(other.get("corrections") or []):
        reading = (c.get("intent_reading") or {}).get("after")
        if reading:
            applied = (current.get("attribution_decision") or {}).get("intent_correction") == reading
            return {"intent_reading": reading, "by": c.get("by"), "rationale": c.get("rationale"), "from_incident": other["id"],
                    "already_applied": applied}
    return None


def build_item(current: dict, other: dict, similarity: float) -> dict:
    """Return one precedent card row: what happened there, what humans decided, and how it relates to this incident."""
    other_object = read_finding(other).get("object")
    return {"incident": other["id"], "scenario": other.get("scenario"), "title": other.get("title"), "status": other.get("status"),
            "severity": other.get("severity"), "similarity": round(similarity, 4), "description": describe_precedent(other),
            "object": other_object, "same_object": bool(other_object) and other_object == read_finding(current).get("object"),
            "failure_mode": read_failure_mode(other), "suggestion": read_suggestion(current, other)}


def pick_representative(group: list[dict]) -> dict:
    """Return the incident that speaks for a group with the same cause: one a human corrected, else the newest."""
    for inc in group:
        if inc.get("corrections"):
            return inc
    return group[0]


def rank_precedents(current: dict, candidates: list[dict], cfg: dict) -> tuple[list[dict], dict]:
    """Return the TOP_K structurally similar precedents ranked by the meaning of their cause, and the embedding meta.
    Incidents with the same cause description are one precedent seen several times; the operators' notes are shown
    but not ranked on, so a precedent with a human decision is not pushed down by its extra words."""
    settings = retrieval.read_settings(cfg)
    groups: dict[str, list[dict]] = {}
    for other in candidates:
        groups.setdefault(describe_cause(other), []).append(other)
    causes = list(groups)
    vectors, meta = retrieval.embed_texts([describe_cause(current)] + causes, settings, "precedent")
    if vectors[0] is None:
        return [], meta
    ranked: list[tuple[float, str]] = []
    for cause, vector in zip(causes, vectors[1:]):
        if vector is not None:
            ranked.append((retrieval.cosine(vectors[0], vector), cause))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    items: list[dict] = []
    for similarity, cause in ranked[:TOP_K]:
        group = groups[cause]
        items.append(build_item(current, pick_representative(group), similarity) | {"repeats": len(group)})
    return items, meta


# --------------------------------------------------------------------
# MAIN ENTRYPOINT
# --------------------------------------------------------------------

def find_precedents(incident_id: str) -> dict:
    """Return the similar past incidents for one incident, with the search's status and how it filtered."""
    current = store.read_incident(incident_id)
    if current is None:
        raise ApiError(404, "UNKNOWN_INCIDENT", f"incident {incident_id} not found", "see GET /api/incidents")
    cfg = config_mod.effective()
    # STEP 1: closed, human-handled, injection-free incidents
    corpus = collect_precedents(incident_id)
    # STEP 3: structure first
    candidates: list[dict] = []
    for other in corpus:
        if share_structure(current, other):
            candidates.append(other)
    base = {"incident": incident_id, "query": describe_cause(current), "corpus_size": len(corpus),
            "structural_matches": len(candidates), "model": retrieval.read_settings(cfg).get("model"),
            "note": "precedent, not evidence: shown for context; nothing here changes the cause or the plan unless a human accepts a suggestion"}
    if not candidates:
        return base | {"status": "no structural match", "items": [], "error": None}
    items, meta = rank_precedents(current, candidates, cfg)
    return base | {"status": meta["status"], "items": items, "error": meta.get("error")}
