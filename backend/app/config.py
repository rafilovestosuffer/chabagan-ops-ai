"""Effective configuration = start-up defaults from config/platform.toml + runtime settings stored in the database
(each runtime change is a config_changed event). Nothing here is hard-coded per scenario."""

from __future__ import annotations

import copy
import os
import tomllib
from pathlib import Path

from app.adapters import store
from app.domain.slo import Exclusion, Tier

DEFAULTS_PATH = Path(__file__).resolve().parents[1] / "config" / "platform.toml"
REPO_ROOT = Path(__file__).resolve().parents[2]

# runtime-changeable keys and how they map into the config tree
RUNTIME_KEYS = {
    "objective": ("slo", "objective"),
    "window_days": ("slo", "window_days"),
    "reading": ("reading", "default"),
    "autonomy_level": ("autonomy", "default"),
    "kill_switch": ("autonomy", "kill_switch"),
    "remediation_channel": ("remediation", "default_channel"),
    "reasoning_adapter": ("agent", "reasoning_adapter"),
    "human_change_hold_minutes": ("safety", "human_change_hold_minutes"),
}


def defaults() -> dict:
    with DEFAULTS_PATH.open("rb") as fh:
        return tomllib.load(fh)


def effective() -> dict:
    cfg = copy.deepcopy(defaults())
    settings = store.get_settings()
    for key, value in settings.items():
        if key in RUNTIME_KEYS:
            section, field = RUNTIME_KEYS[key]
            cfg[section][field] = value
        elif key.startswith("exclusion:"):
            for e in cfg["exclusions"]:
                if e["id"] == key.split(":", 1)[1]:
                    e["enabled"] = bool(value)
    return cfg


def exclusions(cfg: dict) -> list[Exclusion]:
    return [Exclusion(e["id"], e["field"], e["enabled"], e["description"]) for e in cfg["exclusions"]]


def tiers(cfg: dict, reading: str | None = None) -> list[Tier]:
    """The four fixed tiers. A reading may declare which tiers page; the others record a ticket decision."""
    pages = cfg["reading"].get(reading or "", {}).get("page_tiers")
    return [Tier(t["tier"], t["long_minutes"], t["short_minutes"], t["factor"],
                 ("page" if t["tier"] in pages else "ticket") if pages else t["action"]) for t in cfg["ladder"]]


def autonomy_level(cfg: dict) -> str:
    return "L0" if cfg["autonomy"]["kill_switch"] else cfg["autonomy"]["default"]


def processing_mode() -> str:
    """inline: the API request runs its own outbox jobs (one process, tests). worker: `python -m app.worker` runs
    them (R17). The environment wins so the start script can switch both API instances without editing the file."""
    return os.environ.get("CHA_PROCESSING") or defaults()["runtime"]["processing"]
