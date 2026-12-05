"""Hard cases found by app/ai/eval/stress/hard_part2.py and slo72_oracle.py: times compared as instants (a 'Z' time
is the same moment as +06:00), a cause re-applied after its revert is live again, a revert of a revert does not cancel
the live change, a limit overwritten before the onset was not live, and missing or impossible counter samples are
unknown, never 0."""

import json
import os
import shutil
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("CHA_DB_PATH", str(Path(tempfile.mkdtemp()) / "test.db"))

from fastapi.testclient import TestClient

from app.adapters import advanced as advanced_fixtures
from app.adapters import fixtures, store
from app.application import advanced as advanced_app
from app.domain import counters
from app.domain.changes import common
from app.main import app

SRE = {"actor": "nusrat.sre", "role": "sre"}


# --------------------------------------------------------------------
# HELPERS
# --------------------------------------------------------------------

@pytest.fixture()
def fixture_copy(monkeypatch):
    """A writable copy of the fixtures folder that the adapters read from."""
    root = Path(tempfile.mkdtemp())
    shutil.copytree(fixtures.REPO / "fixtures", root / "fixtures")
    monkeypatch.setattr(fixtures, "REPO", root)
    monkeypatch.setattr(advanced_fixtures, "find_advanced_dir", lambda _root: root / "fixtures" / "advanced")
    advanced_app.load_doc.cache_clear()
    advanced_app._evaluate_cached.cache_clear()
    yield root / "fixtures" / "advanced"
    advanced_app.load_doc.cache_clear()
    advanced_app._evaluate_cached.cache_clear()


def edit(folder: Path, scenario: str, change) -> None:
    """Apply change(doc) to one Part II fixture."""
    path = folder / f"scenario-{scenario}.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    change(doc)
    path.write_text(json.dumps(doc), encoding="utf-8")


def event(doc: dict, **match) -> dict:
    """Return the change event whose keys equal match."""
    return next(e for e in doc["change_events"] if all(e.get(k) == v for k, v in match.items()))


def run(scenario: str) -> dict:
    """Run one scenario with the rules adapter on a fresh store; return the incident."""
    store.reset()
    c = TestClient(app)
    c.post("/api/config", json={**SRE, "key": "reasoning_adapter", "value": "rules"})
    r = c.post(f"/api/scenarios/{scenario}/run", json={"reading": "corrected"})
    assert r.status_code == 200, r.text
    return r.json()


def choice(inc: dict) -> str | None:
    """Return the change the AI committed to."""
    return (inc["ai"].get("proposal") or inc["ai"].get("draft") or {}).get("choice")


def actions(inc: dict) -> list[str]:
    """Return the planned action names."""
    return [a["action"] for a in (inc.get("plan") or {}).get("actions") or []]


# --------------------------------------------------------------------
# TIMES
# --------------------------------------------------------------------

def test_a_z_time_and_the_same_instant_in_plus_six_compare_equal():
    assert common.instant("2026-12-02T19:50:00Z") == common.instant("2026-12-03T01:50:00+06:00")
    assert common.instant("2026-12-02T19:51:00Z") > common.instant("2026-12-03T01:50:00+06:00")
    assert common.instant(None) < common.instant("2000-01-01T00:00:00+00:00")


def test_m_with_its_revert_written_in_utc_still_reads_cause_removed(fixture_copy):
    def to_zulu(doc):
        event(doc, sha="aa31b78")["at"] = "2026-12-02T19:50:00Z"
        event(doc, revision="aa31b78")["at"] = "2026-12-02T19:51:00Z"
    edit(fixture_copy, "M", to_zulu)
    inc = run("M")
    assert inc["attribution"]["finding"]["kind"] == "cause_removed_symptom_persists"
    assert "roll_back" not in actions(inc)


# --------------------------------------------------------------------
# REVERTS
# --------------------------------------------------------------------

def test_m_with_the_bad_value_applied_again_after_the_revert_is_not_cause_removed(fixture_copy):
    def reapply(doc):
        cause = dict(event(doc, sha="aa31b77"), sha="aa31b79", at="2026-12-03T01:58:00+06:00", message="re-apply limit")
        sync = dict(event(doc, revision="aa31b78"), revision="aa31b79", at="2026-12-03T01:59:00+06:00")
        doc["change_events"] += [cause, sync]
    edit(fixture_copy, "M", reapply)
    inc = run("M")
    assert inc["attribution"]["finding"]["kind"] != "cause_removed_symptom_persists"
    assert choice(inc) in ("aa31b77", "aa31b79")


def test_a_revert_of_a_revert_does_not_cancel_the_live_change(fixture_copy):
    def revert_of_revert(doc):
        culprit = event(doc, sha="d41c9e0")
        first = dict(culprit, sha="1111aaa", at="2026-12-03T00:30:00+06:00", message="limit queue (try 1)")
        back = dict(culprit, sha="2222bbb", at="2026-12-03T00:45:00+06:00", previous=culprit["current"],
                    current=culprit["previous"], message="revert 1111aaa")
        culprit["at"] = "2026-12-03T01:33:00+06:00"
        doc["change_events"] += [first, back]
    edit(fixture_copy, "I", revert_of_revert)
    assert choice(run("I")) == "d41c9e0"


def test_a_limit_overwritten_before_the_onset_is_not_the_cause(fixture_copy):
    def two_cuts(doc):
        culprit = event(doc, sha="d41c9e0")
        earlier = dict(culprit, sha="0e0e0e1", at="2026-12-03T00:50:00+06:00", previous="1024", current="512",
                       message="halve ledger queue")
        culprit["previous"] = "512"
        doc["change_events"].append(earlier)
    edit(fixture_copy, "I", two_cuts)
    assert choice(run("I")) == "d41c9e0"


# --------------------------------------------------------------------
# COUNTERS (R8)
# --------------------------------------------------------------------

def test_a_negative_sample_is_a_missed_scrape_not_a_reset():
    totals, gaps = counters.running_total([0, 10, 20, -5, 40])
    assert gaps == {3}
    assert totals[-1] == 40


def test_a_short_series_ends_in_a_gap():
    totals, gaps = counters.totals_of([{"values": [0, 1, 2]}], 5)
    assert len(totals) == 5
    assert gaps == {3, 4}


def test_a_window_that_starts_inside_a_gap_counts_only_its_own_minutes():
    values = [i * 100 for i in range(10)] + [None] * 10 + [2000 + i * 100 for i in range(10)]
    totals, gaps = counters.running_total(values)
    # window of 5 minutes ending at minute 22 starts at 17, inside the gap: only 20..22 are known
    assert counters.increase(totals, 22, 5, gaps) == 200


# --------------------------------------------------------------------
# STATEMENT ROW N (latency fires, availability does not)
# --------------------------------------------------------------------

def test_n_says_the_latency_sli_fires_and_availability_does_not():
    inc = run("N")
    summary = inc["observe"]["sli_summary"]
    assert "latency SLI fires" in summary
    assert "availability does not fire" in summary
    assert "/v1/payments/charge" in summary


def test_m_with_no_samples_after_the_revert_escalates_without_a_second_revert(fixture_copy):
    def blank_after_revert(doc):
        for series in doc["counters"]:
            series["values"] = series["values"][:4306] + [None] * (len(series["values"]) - 4306)
    edit(fixture_copy, "M", blank_after_revert)
    inc = run("M")
    assert inc["recovery"]["verdict"] == "no_data"
    assert inc["recovery"]["symptom_resolved"] is None
    assert "roll_back" not in actions(inc)
