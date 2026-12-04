"""Rename-proofing: the code must find causes from the data, so no commit SHA, change id or pod name from the
fixtures may appear in the app's source or prompts. A judge who renames them in a fixture gets the same analysis."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "backend" / "app"


def fixture_identifiers() -> set[str]:
    """Commit SHAs, change ids and pod names found anywhere in the organizers' fixtures."""
    found: set[str] = set()
    for path in (ROOT / "fixtures").rglob("*.json"):
        text = path.read_text(encoding="utf-8")
        found |= set(re.findall(r'"(?:revision|sha|commit|change_event|commit_sha)"\s*:\s*"([0-9a-f]{7,40})"', text))
        found |= set(re.findall(r"\b[a-z0-9-]+-[0-9a-f]{8,10}-[a-z0-9]{5}\b", text))  # kubernetes pod names
    return {f for f in found if len(f) >= 7}


def test_no_fixture_identifier_is_hard_coded():
    ids = fixture_identifiers()
    assert ids, "the pattern found no identifiers in the fixtures; the test would prove nothing"
    hits = []
    for path in list(APP.rglob("*.py")) + list(APP.rglob("*.md")) + list(APP.rglob("*.txt")):
        if "eval" in path.parts:
            continue  # the hand-labelled eval answers name the expected changes on purpose
        text = path.read_text(encoding="utf-8")
        hits += [f"{path.relative_to(ROOT)}: {i}" for i in ids if i in text]
    assert hits == [], "fixture identifiers in code:\n" + "\n".join(sorted(hits))
