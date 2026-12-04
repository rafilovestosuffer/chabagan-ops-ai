# Backend coding style (Python, `backend/app/`)

Every backend file follows this style, whoever writes it (human, Claude, Codex, agy).
Reference example: the orchestrator draft (`application/orchestrator.py` style). The goal: any teammate can open
any file, see the flow in 30 seconds and explain a function to a judge in 2 minutes.

## 1. Folders and import direction

```
backend/app/
  main.py          FastAPI routes only: parse request -> call application -> return schema
  schemas.py       pydantic models (the API contract)
  config.py        effective config + autonomy level
  application/     orchestrators: run a whole flow, own the DB transaction, write audit events
  domain/          pure rules and math (slo, attribution, impact, safety, lifecycle): no DB, no HTTP, no AI
  adapters/        outside world: store (SQLite), fixtures (files), selfmetrics
  ai/              everything that calls or guards a model
```

- Imports go one way: `main -> application -> domain | adapters | ai`. `domain` imports only `domain`.
  Never import `application` from `domain`, `adapters` or `ai`.
- One file = one responsibility. A file that passes ~500 lines is split by section (see 3).

## 2. File header

Every module starts with a docstring: title, its path in brackets, then the flow it implements as numbered steps,
each tagged with the requirement it serves.

```python
"""Incident Pipeline Orchestrator (backend/app/application/orchestrator.py)

Full Flow:
  STEP 1: Load Scenario Fixture & Apply Judge Edits (Scenario Lab)
  STEP 2: Observe (R1) — Compute live SLI, exclusions, burn rate & error budget
  STEP 3: Attribute (R2) — Correlate metrics, logs, traces & config revisions
"""

from __future__ import annotations

import copy
import json

from app import config as config_mod
from app.adapters import fixtures, store
from app.domain import attribution as attribution_mod
from app.domain import impact, lifecycle, safety, slo
```

- `from __future__ import annotations` always.
- Import order: standard library, blank line, `app.*`. Import modules, not single names
  (`from app.domain import impact`, then `impact.severity(...)`), so every call says where it lives.
- If a module name clashes with a local variable, alias it with `_mod` (`attribution as attribution_mod`).

## 3. Sections inside a file

Group functions under banner comments, in this order (top to bottom = low level to high level):

```python
# --------------------------------------------------------------------
# CONSTANTS & API ERROR CONTRACT
# --------------------------------------------------------------------
```

1. CONSTANTS & ERRORS (`SYSTEM = "platform"`, `ApiError`)
2. SHARED HELPERS (used by several steps)
3. One section per feature / step (e.g. SCENARIO LAB EDITING HELPERS, SEVERITY, PLANNING ...)
4. MAIN ENTRYPOINTS last (`run_scenario`, `view`): the functions `main.py` calls.

Two blank lines between functions and between sections.

## 4. Functions

- Name = verb + noun, saying exactly what it does: `load_`, `build_`, `apply_`, `compute_`, `assign_`, `evaluate_`,
  `find_`, `extract_`, `collect_`, `format_`, `record_`, `transition_`, `execute_`.
- One job per function, usually under 30 lines. If you need a comment to explain a block, make it a function instead.
- One-line docstring on every function, starting with a verb: `"""Return the list of record IDs from an evidence list."""`.
  Add a second paragraph only for a non-obvious reason (see `ApiError`).
- Full type hints with built-in generics: `list[dict]`, `dict | None`, `tuple[dict, list, dict]`.
- Functions that write to the DB take `conn` as the first argument.
- Two kinds of functions, and the name shows which:
  - pure: return a value, change nothing (`build_guard_env`, `format_plan_summary`, `find_alternative_actions`);
  - effect: change `inc` in place and/or write events, return `None` (`assign_severity`, `record_ai_guardrail_events`).

## 5. Inside a function

- Plain loops with a typed accumulator, not comprehensions or `map/filter/lambda`:

  ```python
  ids: list[str] = []
  for item in evidence_list:
      ids.append(item["id"])
  return ids
  ```
- Text summaries: collect `parts: list[str]`, then `"; ".join(parts)`.
- Branches: guard clauses with early `return`, not long `elif` chains (see `evaluate_plan`).
- Optional data: `(inc.get("ai") or {}).get("llm")`, `att.get("finding") or {}`. Required data: `inc["id"]` (fail loudly).
- Copy fixtures with `copy.deepcopy` before editing them; never mutate loaded fixture data.
- Name intermediate values (`previous`, `verdict`, `alt_note`) instead of nesting expressions.
- No `print`, no dead code, no commented-out code, no clever one-liners.

## 6. Main entrypoint = a numbered recipe

The entrypoint reads top to bottom like the docstring's flow, with `# STEP N:` comments that match it, and calls one
helper per step:

```python
def run_scenario(scenario_id: str, reading: str | None, edits: dict | None, actor: str) -> dict:
    """Run the full Observe -> Attribute -> AI -> Decide pipeline on a scenario fixture."""
    cfg = config_mod.effective()

    # STEP 1: Load scenario fixture & apply optional Scenario Lab edits
    data, rows, bundle = load_scenario_bundle(cfg, scenario_id, resolved_reading)
    ...
    with store.transaction() as conn:
        # STEP 4: Correlate & Run AI Reasoning + Guardrails
        ...
        store.save_incident(conn, inc)
    return view(inc["id"])
```

- All DB writes for one request happen inside one `with store.transaction() as conn:` block.
- The entrypoint returns the same view the GET endpoint returns (`view(inc["id"])`).

## 7. State changes and audit trail

- Incident status changes only through `transition_incident(conn, inc, target, actor, role, note, data)`,
  which checks the lifecycle table and writes the event. Never set `inc["status"]` anywhere else.
- Every decision writes an event: `store.add_event(conn, inc["id"], "<event_type>", actor, role, note, payload, inc["scenario_now"])`.
  - `event_type`: snake_case past tense (`plan_proposed`, `action_refused`, `severity_changed`).
  - `actor`: `SYSTEM`, `"auto-agent"`, `"guardrail"` or the human's name; `role` is `None` for machines.
  - `note`: one readable sentence a judge understands (`"A -> B: reason"`); `payload`: the machine data (IDs, values).

## 8. Errors

- Raise `ApiError(status, CODE, message, detail)`: HTTP status, `SCREAMING_SNAKE` code, plain message,
  and a `detail` hint telling the caller what to do (`"see GET /api/scenarios"`).
- Convert low-level exceptions at the boundary and hide the chain: `raise ApiError(...) from None`.
- Never swallow an exception silently; a refusal is an event plus an `ApiError`, not an empty result.

## 9. Formatting

- Black-style, lines up to about 100 characters, double quotes. f-strings that index dicts use single quotes outside:
  `f'{action["id"]} via {action["channel"]}'`. Split long messages into adjacent f-strings.
- Calls that do not fit on one line: one argument per line, trailing comma.
- Check before every push: `cd backend; uv run ruff check app; uv run pytest -q`.

## 10. Checklist before you push backend code

- [ ] File header with path and STEP flow; sections in the order of 3.
- [ ] Every function: verb_noun name, one-line docstring, type hints, one job.
- [ ] No `domain` import of `application`/`adapters`; DB writes only in `application` inside a transaction.
- [ ] Every status change via `transition_incident`; every decision has an event.
- [ ] Loops not comprehensions; guard clauses; no dead code.
- [ ] `ruff` and `pytest` pass.
