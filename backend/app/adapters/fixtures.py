"""Fixture adapter (telemetry ports for Part I): reads the organizers' compact scenario files and expands the
columnar request observations (Appendix A.2). Any file with the same shape works, including a regenerated seed."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def fixture_dir(relative: str) -> Path:
    return REPO / relative


def list_scenarios(relative: str) -> list[dict]:
    index = json.loads((fixture_dir(relative) / "index.json").read_text(encoding="utf-8"))
    return [{"id": s["id"], "title": s["title"], "file": s["file"]} for s in index["scenarios"]]


def load(relative: str, scenario_id: str) -> dict:
    """Return the scenario with request_observations expanded to named-field rows (ids REQ-00001...)."""
    known = {s["id"]: s["file"] for s in list_scenarios(relative)}
    if scenario_id not in known:
        raise KeyError(scenario_id)
    data = json.loads((fixture_dir(relative) / known[scenario_id]).read_text(encoding="utf-8"))
    observations = data.pop("request_observations", None)
    observations = observations if isinstance(observations, dict) else {}
    cols = observations.get("columns") if isinstance(observations.get("columns"), list) else []
    raw_rows = observations.get("rows") if isinstance(observations.get("rows"), list) else []
    # A row that is not a list cannot be read against the columns; it is skipped (the intake reports short counts).
    data["request_rows"] = [dict(zip(cols, r), id=f"REQ-{n:05d}") for n, r in enumerate(raw_rows, start=1)
                            if isinstance(r, list)]
    return data


def load_llm_faults() -> list[dict]:
    path = REPO / "fixtures" / "agentic" / "llm-faults.json"
    return json.loads(path.read_text(encoding="utf-8"))["outputs"]


@lru_cache(maxsize=4)
def catalogue(relative: str) -> dict:
    """Service directory and edge path, read from the first scenario in the index. Every scenario file carries the
    same directory, so no scenario is singled out by name."""
    first = list_scenarios(relative)[0]["id"]
    context = load(relative, first)["context"]
    return {"services": context["services"], "edge_path": context["edge_path"]}
