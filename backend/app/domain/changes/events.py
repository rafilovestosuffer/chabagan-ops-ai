"""Change events from the four sources (backend/app/domain/changes/events.py): who made a change (author, merger,
bot, service account) and what it touched, so every event can be judged by mechanism (R10).

Flow:
  STEP 1: Classify each principal by the pattern of its name (human, bot, service account, unknown)
  STEP 2: Group change records into one entry per event (a commit can change several fields)
  STEP 3: Find the services an event names (object name, flag namespace, image name, route name)
  STEP 4: Describe identity (author vs merger vs bot, unsigned, squash) and the emergency change record
  STEP 5: Date delivery (the sync that applied a commit) and undo (a GitOps reconcile over a live change)
  STEP 6: Recover a value an event did not record, and find later changes on the same object
"""

from __future__ import annotations

import re

from app.domain.changes import common

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

# The four change sources R10 names; a source with no events is still listed as searched with 0 records.
SOURCES = ("git", "gitops", "k8s_audit", "feature_flag")
# Objects the mesh enforces; a change to one of these cannot make a destination answer 5xx itself.
MESH_KINDS = {"DestinationRule", "VirtualService", "EnvoyFilter", "Sidecar", "PeerAuthentication", "Gateway"}
# Mesh objects named after a route between two services rather than after one service.
ROUTE_KINDS = {"VirtualService"}
# GitOps results that mean the controller put the Git state back over a live change (Flux, Argo CD self-heal).
UNDO_RESULTS = ("drift", "self-heal", "self_heal")
# Free text from an event (audit user agent, skip reason) is quoted only up to this length: it is data.
QUOTE_LIMIT = 40
# Suffixes dropped to get a service's stem, so 'ledger-limits' and 'ledger.strict-idempotency' reach ledger-service.
SERVICE_SUFFIXES = ("-service", "-svc", "-api", "-server")
UNKNOWN_WORDS = {"", "unknown", "none", "null", "n/a"}


# --------------------------------------------------------------------
# PRINCIPALS (author, merger, bot, service account)
# --------------------------------------------------------------------


def is_unknown_value(value: object) -> bool:
    """Return True for a missing value or a placeholder such as 'unknown' (rewritten history in P)."""
    if value is None:
        return True
    return str(value).strip().lower() in UNKNOWN_WORDS


def split_name_tokens(name: str) -> list[str]:
    """Return the lower-case words of an identity's local part ('ci-bot@x' -> ['ci', 'bot'])."""
    local = name.lower().split("@")[0]
    tokens: list[str] = []
    for token in re.split(r"[-_.\[\]\s+]+", local):
        if token:
            tokens.append(token)
    return tokens


def is_machine_identifier(name: str) -> bool:
    """Return True for a lower-case hyphenated id with no '@' (a console or controller, such as 'auto-sync')."""
    if "@" in name or " " in name or name != name.lower():
        return False
    return "-" in name or ":" in name


def classify_principal(name: str | None) -> str:
    """Return human | bot | service_account | unknown for an author, merger or actor, from the name's pattern."""
    if is_unknown_value(name) or str(name).lower().startswith("unknown"):
        return "unknown"
    text = str(name).strip()
    if text.lower().startswith("system:serviceaccount:"):
        return "service_account"
    if "[bot]" in text.lower() or "bot" in split_name_tokens(text):
        return "bot"
    if "@" in text:
        return "human"
    if is_machine_identifier(text):
        return "service_account"
    # A team name (all capitals) or a bare word does not say which person or system acted.
    return "unknown"


# --------------------------------------------------------------------
# GROUPING (one entry per change event)
# --------------------------------------------------------------------


def read_group_order(group: dict) -> tuple[float, str]:
    """Return the sort key of a change event: time, then id."""
    return (common.instant(group.get("at")), group["change_event"])


def group_changes(revisions: list[dict], window: dict) -> list[dict]:
    """Return one entry per change event (a commit may change several fields), in time order."""
    groups: dict[str, dict] = {}
    repos: dict[str, str | None] = {}
    for record in revisions:
        key = record["change_event"]
        # The same short SHA in another repository is another commit: keep it apart (sha@repo).
        repos.setdefault(key, record.get("repository"))
        if record.get("repository") != repos[key]:
            key = f"{key}@{record.get('repository')}"
            record = dict(record, change_event=key)
        if key not in groups:
            groups[key] = dict(record, ids=[], fields=[], minute=common.minute_of(window, record["at"]))
        group = groups[key]
        if is_duplicate_record(group, record):
            continue  # the same event delivered twice (same source, id, field, values and time) counts once
        group["ids"].append(record["id"])
        group["fields"].append({"field": record["field"], "previous_value": record["previous"],
                                "current_value": record["current"], "record_id": record["id"]})
    result: list[dict] = []
    for group in groups.values():
        group["targets"] = extract_targets(group)
        result.append(group)
    result.sort(key=read_group_order)
    return result


def is_duplicate_record(group: dict, record: dict) -> bool:
    """Return True when the event already holds this field change at the same time (a duplicated delivery)."""
    if record.get("at") != group.get("at"):
        return False
    for entry in group["fields"]:
        same = (entry["field"], entry["previous_value"], entry["current_value"])
        if same == (record["field"], record["previous"], record["current"]):
            return True
    return False


def find_group(groups: list[dict], change_event: str) -> dict:
    """Return the change event entry with this id."""
    for group in groups:
        if group["change_event"] == change_event:
            return group
    raise KeyError(change_event)


def collect_commits(groups: list[dict]) -> set[str]:
    """Return the git commit ids, so a GitOps sync of one is judged with the commit, not on its own."""
    commits: set[str] = set()
    for group in groups:
        if group["source"] == "git":
            commits.add(group["change_event"])
    return commits


def strip_record_ids(fields: list[dict]) -> list[dict]:
    """Return the Part I field list shape {field, previous_value, current_value}."""
    plain: list[dict] = []
    for entry in fields:
        plain.append({"field": entry["field"], "previous_value": entry["previous_value"],
                      "current_value": entry["current_value"]})
    return plain


# --------------------------------------------------------------------
# TARGETS (which services a change names)
# --------------------------------------------------------------------


def extract_targets(group: dict) -> list[str]:
    """Return the names a change touches: object name, a flag's namespace, a deployed image's name."""
    targets: list[str] = []
    obj = group.get("object")
    if obj and "/" in obj:
        name = obj.split("/", 1)[1]
        targets.append(name)
        if obj.startswith("FeatureFlag/") and "." in name:
            targets.append(name.split(".")[0])
    image = (group.get("detail") or {}).get("image")
    if image:
        targets.append(str(image).split(":")[0].split("/")[-1])
    return targets


def read_kind(group: dict) -> str | None:
    """Return the object kind of a change ('DestinationRule' from 'DestinationRule/x')."""
    obj = group.get("object")
    if obj and "/" in obj:
        return obj.split("/", 1)[0]
    return None


def service_stem(service: str) -> str:
    """Return a service name without its generic suffix ('ledger-service' -> 'ledger')."""
    for suffix in SERVICE_SUFFIXES:
        if service.endswith(suffix) and len(service) > len(suffix):
            return service[: -len(suffix)]
    return service


def names_service(target: str, service: str, exact: bool) -> bool:
    """Return True when a change target names a service: exactly for mesh objects, by stem for app config."""
    if target == service:
        return True
    if exact:
        return False
    stem = service_stem(service)
    return target == stem or target.startswith((stem + "-", stem + "."))


def names_route(target: str, service: str) -> bool:
    """Return True when a route object's name lists the service as one word ('payments-to-ledger' names both)."""
    words = re.split(r"[-.]", target)
    return service in words or service_stem(service) in words


def find_touched(group: dict, services: set[str] | list[str]) -> list[str]:
    """Return the services a change names (exact name for mesh objects, stem for application config)."""
    kind = read_kind(group)
    exact = kind in MESH_KINDS
    touched: list[str] = []
    for service in sorted(services):
        for target in group["targets"]:
            # A VirtualService is named after the route it serves, so it names both ends of the edge.
            named = names_service(target, service, exact) or (kind in ROUTE_KINDS and names_route(target, service))
            if named and service not in touched:
                touched.append(service)
    return touched


# --------------------------------------------------------------------
# CONTENT (no-ops and missing content)
# --------------------------------------------------------------------


def is_no_op(group: dict) -> bool:
    """Return True when every field kept its value (authorship variant: a 'whitespace' commit)."""
    for entry in group["fields"]:
        if entry["previous_value"] is None or entry["previous_value"] != entry["current_value"]:
            return False
    return bool(group["fields"])


def describe_unknown_content(group: dict) -> list[str]:
    """Return which identity and content fields of a change are missing or 'unknown'."""
    missing: list[str] = []
    for key in ("change_event", "author", "merged_by"):
        if group.get("source") == "git" and is_unknown_value(group.get(key)):
            missing.append("sha" if key == "change_event" else key)
    if group.get("object") is None:
        missing.append(f"object (path '{group.get('path')}')")
    for entry in group["fields"]:
        for key in ("field", "previous_value", "current_value"):
            if entry[key] is None and key not in missing:
                missing.append(key)
    return missing


# --------------------------------------------------------------------
# IDENTITY (author, merger, bot, signature, service account)
# --------------------------------------------------------------------

PRINCIPAL_WORDS = {"human": "a person", "bot": "a bot", "service_account": "a service account",
                   "unknown": "an unknown identity"}


def describe_git_identity(group: dict) -> list[str]:
    """Return what is notable about a commit's identities: bot or unknown author, other merger, squash, unsigned."""
    parts: list[str] = []
    author = group.get("author")
    merged_by = group.get("merged_by")
    author_type = group.get("principal_type")
    if author_type != "human":
        parts.append(f"author {author} is {PRINCIPAL_WORDS.get(author_type, 'an unknown identity')}")
    if merged_by and merged_by != author:
        merger_words = PRINCIPAL_WORDS.get(group.get("merger_type"), "an unknown identity")
        parts.append(f"merged by {merged_by} ({merger_words}), not by its author")
    if group.get("squash"):
        parts.append("squash merge")
    if group.get("signed") is False:
        parts.append("unsigned commit")
    return parts


def describe_live_identity(group: dict) -> list[str]:
    """Return who made a live change (audit user, flag actor) and the tool the audit log names."""
    actor_words = PRINCIPAL_WORDS.get(group.get("principal_type"), "an unknown identity")
    parts = [f"made live by {group.get('author')} ({actor_words})"]
    agent = (group.get("detail") or {}).get("user_agent")
    if agent:
        parts.append(f"with {str(agent)[:QUOTE_LIMIT]}")
    return parts


def describe_identity(group: dict) -> str:
    """Return one plain phrase that keeps author, merger, bot and service account apart ('' when unremarkable)."""
    if group["source"] == "git":
        parts = describe_git_identity(group)
    elif group["source"] in ("k8s_audit", "feature_flag") and group.get("author"):
        parts = describe_live_identity(group)
    else:
        parts = []
    return ", ".join(parts)


def describe_emergency(group: dict) -> str:
    """Return 'emergency change tied to change record X' for an emergency change, '' otherwise."""
    if not group.get("is_emergency"):
        return ""
    if group.get("change_record"):
        return f"emergency change tied to change record {group['change_record']}"
    return "emergency change with no change record in the data"


# --------------------------------------------------------------------
# DELIVERY AND UNDO (when a change reached the cluster, and whether GitOps put Git back over it)
# --------------------------------------------------------------------


def read_result(group: dict) -> str:
    """Return the lower-case result and initiator of a GitOps event ('drift corrected', 'skipped self-heal')."""
    detail = group.get("detail") or {}
    return f"{detail.get('result') or ''} {detail.get('initiated_by') or ''}".lower()


def is_undo_sync(group: dict) -> bool:
    """Return True for a GitOps event that put the Git state back over a live change (drift correction)."""
    text = read_result(group)
    if group["source"] != "gitops" or "skip" in text or "fail" in text:
        return False
    for word in UNDO_RESULTS:
        if word in text:
            return True
    return False


def is_applying_sync(group: dict) -> bool:
    """Return True for a GitOps event that applied a revision for the first time (not skipped, failed or undo)."""
    text = read_result(group)
    if group["source"] != "gitops" or "skip" in text or "fail" in text:
        return False
    return not is_undo_sync(group)


def map_commits(groups: list[dict]) -> dict[str, dict]:
    """Return git commit id -> its change event entry."""
    commits: dict[str, dict] = {}
    for group in groups:
        if group["source"] == "git":
            commits[group["change_event"]] = group
    return commits


def find_delivery(group: dict, groups: list[dict]) -> dict | None:
    """Return the first GitOps sync that applied this commit or a later commit of the same repository.

    A sync applies the repository head, so a commit with no sync of its own reaches the cluster with the next one."""
    if group["source"] != "git":
        return None
    commits = map_commits(groups)
    for other in groups:
        if not is_applying_sync(other) or common.instant(other.get("at")) < common.instant(group.get("at")):
            continue
        applied = commits.get((other.get("detail") or {}).get("revision"))
        if applied is None:
            continue
        same_repo = applied.get("repository") == group.get("repository")
        if applied is group or (same_repo and common.instant(applied.get("at")) >= common.instant(group.get("at"))):
            return other
    return None


def describe_delivery(group: dict, groups: list[dict], onset: int | None) -> str:
    """Return 'committed 01:25 with no sync of its own; it reached the cluster with the 01:34 sync of def5678'.

    Delivery by a later commit's sync is claimed only when the failure began after that sync: a failure that began
    earlier proves an unrecorded sync applied the commit first (M: the later sync is the revert)."""
    sync = find_delivery(group, groups)
    if sync is None or sync.get("at") == group.get("at"):
        return ""
    committed = common.format_time_of_day(group.get("at"))
    synced = common.format_time_of_day(sync.get("at"))
    revision = (sync.get("detail") or {}).get("revision")
    if revision == group["change_event"]:
        return f"committed {committed}, synced {synced}"
    if onset is None or sync["minute"] is None or sync["minute"] > onset:
        return ""
    return f"committed {committed} with no sync of its own; it reached the cluster with the {synced} sync of {revision}"


def find_undoing_sync(group: dict, groups: list[dict]) -> dict | None:
    """Return the later GitOps event that put a commit back over this live change on the same object, or None."""
    if group["source"] not in ("k8s_audit", "feature_flag"):
        return None
    commits = map_commits(groups)
    for other in groups:
        if common.instant(other.get("at")) <= common.instant(group.get("at")) or not is_undo_sync(other):
            continue
        applied = commits.get((other.get("detail") or {}).get("revision"))
        if applied and applied.get("object") == group.get("object"):
            return other
    return None


def describe_undo(group: dict, groups: list[dict]) -> str:
    """Return 'undone at 01:54: flux put abc1234 back (drift corrected)' for a live change GitOps reverted."""
    sync = find_undoing_sync(group, groups)
    if sync is None:
        return ""
    detail = sync.get("detail") or {}
    return (f"undone at {common.format_time_of_day(sync.get('at'))}: {detail.get('controller') or 'GitOps'} put "
            f"{detail.get('revision')} back ({detail.get('result')})")


# --------------------------------------------------------------------
# VALUES AND LATER CHANGES ON THE SAME OBJECT
# --------------------------------------------------------------------


def find_previous_value(group: dict, field: str, groups: list[dict]) -> tuple[str, str] | None:
    """Return (value, change id) the latest earlier change set on this object and field.

    An audit 'patch' records only the new value; the value it replaced is the one the last change set."""
    found: tuple[str, str] | None = None
    for other in groups:
        if other is group or other.get("object") != group.get("object"):
            continue
        if common.instant(other.get("at")) >= common.instant(group.get("at")):
            continue
        for entry in other["fields"]:
            if entry["field"] == field and entry["current_value"] is not None:
                found = (entry["current_value"], other["change_event"])
    return found


def collect_field_names(group: dict) -> set[str]:
    """Return the field paths a change event set."""
    names: set[str] = set()
    for entry in group["fields"]:
        if entry["field"]:
            names.add(entry["field"])
    return names


def find_later_changes(group: dict, groups: list[dict]) -> list[dict]:
    """Return later changes that set other fields of the same object: a whole-file revert would undo them too."""
    own = collect_field_names(group)
    later: list[dict] = []
    for other in groups:
        if other is group or other["source"] == "gitops" or other.get("object") != group.get("object"):
            continue
        if common.instant(other.get("at")) <= common.instant(group.get("at")):
            continue
        fields: list[dict] = []
        for entry in other["fields"]:
            if entry["field"] and entry["field"] not in own:
                fields.append(entry)
        if fields:
            later.append({"change_event": other["change_event"], "source": other["source"], "at": other.get("at"),
                          "is_emergency": bool(other.get("is_emergency")), "change_record": other.get("change_record"),
                          "fields": strip_record_ids(fields)})
    return later


# --------------------------------------------------------------------
# A CHANGE AND ITS OWN UNDO (a flag flipped on and back off, a value set and set back)
# --------------------------------------------------------------------


def restores(later: dict, earlier: dict) -> bool:
    """Return True when later sets every field earlier changed on the same object back to its previous value."""
    if later is earlier or later["source"] == "gitops" or later.get("object") != earlier.get("object"):
        return False
    if common.instant(later.get("at")) <= common.instant(earlier.get("at")):
        return False
    # A flag event has no field name: its one value is the flag state, keyed here as None.
    back = {entry["field"]: entry["current_value"] for entry in later["fields"]}
    fields = [entry for entry in earlier["fields"] if entry["previous_value"] is not None]
    if not fields:
        return False
    return all(entry["field"] in back and back[entry["field"]] == entry["previous_value"] for entry in fields)


def pair_undos(group: dict, groups: list[dict]) -> list[tuple[dict, dict]]:
    """Return (change, its undo) pairs on this change's object, matched in time order.

    Each change can be paired once: a revert cancels the change it reverts, so a later change that sets the same
    value again (a revert of a revert) stands on its own and stays live."""
    same = [g for g in groups if g.get("object") == group.get("object") and g["source"] != "gitops"]
    same.sort(key=read_group_order)
    open_changes: list[dict] = []
    pairs: list[tuple[dict, dict]] = []
    for change in same:
        match = find_open_undone(change, open_changes)
        if match is None:
            open_changes.append(change)
        else:
            open_changes.remove(match)
            pairs.append((match, change))
    return pairs


def find_open_undone(change: dict, open_changes: list[dict]) -> dict | None:
    """Return the newest unpaired change that `change` restores, looking past changes to other fields only."""
    names = collect_field_names(change)
    for earlier in reversed(open_changes):
        if restores(change, earlier):
            return earlier
        if names & collect_field_names(earlier) or not names:
            return None
    return None


def find_undo_pair(group: dict, groups: list[dict], onset: int | None) -> tuple[str, dict] | None:
    """Return ('undone', later) or ('restores', earlier) when this change and another on the same object cancel out
    and both happened before the onset (or, with no onset, both are in the record); a change undone before the failure began cannot have caused it."""
    last = onset if onset is not None else max((g["minute"] for g in groups if g["minute"] is not None), default=0) + 1
    for earlier, later in pair_undos(group, groups):
        if group is not earlier and group is not later:
            continue
        minutes = [earlier["minute"], later["minute"]]
        if all(m is not None and m < last for m in minutes):
            return ("undone", later) if earlier is group else ("restores", earlier)
    return None
