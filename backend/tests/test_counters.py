"""Counter primitives on the organizers' scenario I file: resets, missed scrapes and label selection."""

import json
from pathlib import Path

from app.domain import counters

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "advanced" / "scenario-I.json"


def _doc() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_reset_is_counted_as_new_growth_not_a_drop():
    values = [100, 110, 120, 5, 15]
    totals, gaps = counters.running_total(values)
    assert totals == [0, 10, 20, 25, 35]
    assert gaps == set()


def test_missed_scrape_keeps_the_total_flat_and_the_next_sample_carries_it():
    totals, gaps = counters.running_total([10, None, None, 40])
    assert totals == [0, 0, 0, 30]
    assert gaps == {1, 2}


def test_pod_series_with_a_reset_gives_a_positive_increase():
    doc = _doc()
    pod_series = [s for s in counters.select(doc["counters"], "istio_requests_total") if "pod" in s["labels"]]
    assert len(pod_series) == 1
    totals, _ = counters.running_total(pod_series[0]["values"])
    naive_one_hour = pod_series[0]["values"][3450] - pod_series[0]["values"][3390]
    assert naive_one_hour < 0
    assert counters.increase(totals, 3450, 60) > 0
    assert totals[-1] == 2_375_276


def test_select_by_labels_not_position():
    doc = _doc()
    uo = counters.select(doc["counters"], "istio_requests_total", {"reporter": "source", "response_flags": "UO"})
    assert len(uo) == 1
    totals, gaps = counters.running_total(uo[0]["values"])
    assert totals[-1] == 9_200
    assert counters.first_increase(totals) == 4290
    assert gaps == {3920, 3921}
    aggregate = counters.select(doc["counters"], "istio_requests_total",
                                {"reporter": "destination", "response_code": "200"}, without=("pod", "route"))
    assert len(aggregate) == 1
