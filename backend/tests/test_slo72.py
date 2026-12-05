"""R8 on the organizers' 72 h counters: four tiers, the scrape gap, M-1007, the payout guard, Timeslices, latency.

Expected numbers come from docs/research/fixtures-72h-counters.md (an independent script on the shipped seed)."""

import json
from pathlib import Path

import pytest

from app import config
from app.domain import slo, slo72

ADVANCED = Path(__file__).resolve().parents[2] / "fixtures" / "advanced"
SERVICE = "payments-api"
OBJECTIVE = 0.999
LATENCY_THRESHOLD_MS = 300
LATENCY_OBJECTIVE = 0.985
SLICE_THRESHOLD = 0.01
TIERS = config.tiers(config.defaults())


def load(relative: str) -> dict:
    return json.loads((ADVANCED / relative).read_text(encoding="utf-8"))


def run(doc: dict, objective: float = OBJECTIVE, budgeting: str = "Occurrences") -> dict:
    return slo72.evaluate(
        doc,
        SERVICE,
        objective,
        TIERS,
        LATENCY_THRESHOLD_MS,
        LATENCY_OBJECTIVE,
        budgeting,
        SLICE_THRESHOLD,
    )


def tier_row(rows: list[dict], number: int) -> dict:
    for row in rows:
        if row["tier"] == number:
            return row
    raise AssertionError(f"tier {number} missing")


def burn_by_window(result: dict) -> dict:
    burns = {}
    for record in result["burns"]:
        burns[record["window"]] = record["burn"]
    return burns



@pytest.fixture(scope="module")
def doc_i() -> dict:
    return load("scenario-I.json")


@pytest.fixture(scope="module")
def result_i(doc_i) -> dict:
    return run(doc_i)


@pytest.fixture(scope="module")
def doc_lq() -> dict:
    return load("variants/latency-queueing.json")


# ---- the availability SLI: which series, and how many bad requests ----


def test_the_tiers_come_from_configuration():
    assert [(t.long_minutes, t.short_minutes, t.factor) for t in TIERS] == [
        (60, 5, 14.4),
        (360, 30, 6.0),
        (1440, 120, 3.0),
        (4320, 360, 1.0),
    ]


def test_scenario_i_counts_13504_bad_of_14252486_requests(result_i):
    assert result_i["sli"]["bad"] == 13_504
    assert result_i["sli"]["total"] == 14_252_486
    assert result_i["evaluated_minute"] == 4319


def test_failed_ledger_calls_count_once_and_breakdowns_are_not_added(result_i):
    used = result_i["series_used"]
    for series in used:
        assert "pod" not in series["labels"]
        assert "route" not in series["labels"]
        is_ledger_destination = (
            series["labels"].get("reporter") == "destination"
            and series["labels"].get("destination_service") == "ledger-service"
        )
        assert not is_ledger_destination
    uo_calls = [s for s in used if s["labels"].get("response_flags") == "UO"]
    assert len(uo_calls) == 1
    assert uo_calls[0]["role"] == "bad"
    assert uo_calls[0]["increase"] == 9_200


# ---- burns and the four tiers ----


def test_burns_at_the_last_minute_at_99_9_percent(result_i):
    burns = burn_by_window(result_i)
    assert burns["5m"] == pytest.approx(90.053, abs=0.001)
    assert burns["30m"] == pytest.approx(89.845, abs=0.001)
    assert burns["1h"] == pytest.approx(42.855, abs=0.001)
    assert burns["2h"] == pytest.approx(19.724, abs=0.001)
    assert burns["6h"] == pytest.approx(5.426, abs=0.001)
    assert burns["1d"] == pytest.approx(2.239, abs=0.001)
    assert burns["3d"] == pytest.approx(0.947, abs=0.001)


def test_short_window_reacts_at_the_onset_minute(doc_i):
    sli = slo72.build_availability_sli(doc_i, SERVICE)
    assert slo72.burn_at(sli, 4289, 5, OBJECTIVE) == pytest.approx(0.329, abs=0.001)
    assert slo72.burn_at(sli, 4290, 5, OBJECTIVE) == pytest.approx(17.748, abs=0.001)
    assert slo72.burn_at(sli, 4300, 60, OBJECTIVE) == pytest.approx(15.420, abs=0.001)


def test_tier_1_first_fires_at_4300_and_tiers_2_to_4_never(result_i):
    tier_1 = tier_row(result_i["tiers"], 1)
    assert tier_1["first_fired_minute"] == 4300
    assert tier_1["first_fired_at"] == "2026-12-03T01:45:00+06:00"
    assert tier_1["firing_now"] is True
    for number in (2, 3, 4):
        row = tier_row(result_i["tiers"], number)
        assert row["first_fired_minute"] is None
        assert row["firing_now"] is False


def test_changing_the_objective_to_99_percent_fires_no_tier(doc_i):
    result = run(doc_i, objective=0.99)
    for row in result["tiers"]:
        assert row["first_fired_minute"] is None
    assert burn_by_window(result)["5m"] == pytest.approx(9.005, abs=0.001)


def test_tiers_are_arguments_not_constants(doc_i):
    sli = slo72.build_availability_sli(doc_i, SERVICE)
    strict_tier = slo.Tier(1, 60, 5, 100.0, "page")
    assert slo72.first_firing_minute(sli, strict_tier, OBJECTIVE) is None
    assert slo72.first_firing_minute(sli, TIERS[0], OBJECTIVE) == 4300


# ---- the scrape gap ----


def test_no_data_alert_is_one_alert_for_minutes_3920_to_3921(result_i):
    assert len(result_i["no_data_alerts"]) == 1
    alert = result_i["no_data_alerts"][0]
    assert (alert["start_minute"], alert["end_minute"]) == (3920, 3921)
    assert alert["start"] == "2026-12-02T19:25:00+06:00"
    assert alert["end"] == "2026-12-02T19:26:00+06:00"
    assert alert["data_back_at"] == "2026-12-02T19:27:00+06:00"


def test_burn_is_not_evaluated_on_stale_values_during_the_gap(doc_i):
    sli = slo72.build_availability_sli(doc_i, SERVICE)
    assert slo72.burn_at(sli, 3920, 60, OBJECTIVE) is None
    assert slo72.burn_at(sli, 3921, 60, OBJECTIVE) is None
    after_gap = slo72.build_burn_record(sli, 3922, 5, OBJECTIVE)
    assert after_gap["spans_gap"] is True
    assert after_gap["burn"] < 1


def test_nothing_fires_around_the_gap(doc_i):
    sli = slo72.build_availability_sli(doc_i, SERVICE)
    for tier in TIERS:
        for minute in range(3900, 3950):
            assert slo72.check_tier_at(sli, minute, tier, OBJECTIVE) in ("quiet", "no_data")


# ---- merchant M-1007 inside a healthy aggregate ----


def test_merchant_m1007_fails_100_percent_inside_a_healthy_aggregate(result_i):
    assert len(result_i["merchants"]) == 1
    merchant = result_i["merchants"][0]
    assert merchant["merchant"] == "M-1007"
    assert (merchant["good"], merchant["bad"]) == (13_816, 469)
    fired = [tier_row(merchant["tiers"], n)["first_fired_minute"] for n in (1, 2, 3, 4)]
    assert fired == [4200, 4202, 4203, 4203]
    aggregate = merchant["aggregate_at_first_fire"]
    assert aggregate["minute"] == 4200
    assert aggregate["aggregate_tier_state"] == "quiet"
    assert aggregate["aggregate_long_burn"] < 1


def test_merchant_last_two_hours_are_all_failures(doc_i):
    merchant = slo72.build_merchant_slis(doc_i)[0]
    bad, total = slo72.window_counts(merchant, 4319, 120)
    assert (bad, total) == (469, 469)


# ---- low-traffic guard on /v1/payments/payout ----


def test_low_traffic_guard_suppresses_the_payout_route_on_all_tiers(result_i):
    payout = result_i["routes"][0]
    assert payout["route"] == "/v1/payments/payout"
    assert (payout["good"], payout["bad"]) == (669, 1)
    assert payout["first_fired_minute"] is None
    minimums = []
    for row in payout["tiers"]:
        assert row["first_fired_minute"] is None
        assert row["first_suppressed_minute"] == 4270
        minimums.append(row["min_requests"])
    assert minimums == [70, 167, 334, 1000]
    assert tier_row(payout["tiers"], 1)["suppressed_reason"].startswith("12 requests in 1h, 1 failed")


# ---- Occurrences versus Timeslices ----


def test_occurrences_and_timeslices_give_opposite_verdicts(result_i):
    occurrences = result_i["budgeting"]["occurrences"]
    timeslices = result_i["budgeting"]["timeslices"]
    assert occurrences["burn"] == pytest.approx(0.947, abs=0.001)
    assert (timeslices["good"], timeslices["valid"]) == (4_287, 4_317)
    assert timeslices["burn"] == pytest.approx(6.949, abs=0.001)
    assert result_i["budgeting"]["chosen"]["method"] == "Occurrences"


def test_budgeting_method_is_chosen_by_name(doc_i):
    sli = slo72.build_availability_sli(doc_i, SERVICE)
    chosen = slo72.choose_budgeting_method("Timeslices", SLICE_THRESHOLD)
    assert chosen.measure(sli, OBJECTIVE, 4319)["good"] == 4_287
    with pytest.raises(ValueError):
        slo72.choose_budgeting_method("Calendar", SLICE_THRESHOLD)


def test_30_day_budget_share_states_its_assumption(result_i):
    budget = result_i["budget"]
    assert budget["consumed_fraction"] == pytest.approx(0.094748, abs=0.000001)
    assert "10 x" in budget["assumption"]


# ---- scenario J: no burn at all ----


def test_scenario_j_fires_no_tier():
    result = run(load("scenario-J.json"))
    for row in result["tiers"]:
        assert row["first_fired_minute"] is None
    timeslices = result["budgeting"]["timeslices"]
    assert (timeslices["good"], timeslices["valid"]) == (4_317, 4_317)


# ---- latency: queueing before the first 503 ----


def test_latency_degrades_before_the_first_503_in_latency_queueing(doc_lq):
    latency = run(doc_lq)["latency"]
    assert latency["first_overflow_by_counter"]["envoy_cluster_upstream_cx_overflow"] == 4280
    assert latency["first_dependency_5xx_minute"] == 4290
    assert latency["degradation_onset_minute"] < latency["first_dependency_5xx_minute"]
    assert latency["latency_before_first_5xx"] is True
    assert tier_row(latency["tiers"], 1)["first_fired_minute"] == 4309


def test_scenario_i_latency_does_not_move(result_i):
    latency = result_i["latency"]
    assert latency["degradation_onset_minute"] is None
    for row in latency["tiers"]:
        assert row["first_fired_minute"] is None


def test_scenario_n_latency_moves_while_availability_does_not():
    result = run(load("scenario-N.json"))
    for row in result["tiers"]:
        assert row["first_fired_minute"] is None
    assert result["latency"]["degradation_onset_minute"] is not None
    assert result["latency"]["first_dependency_5xx_minute"] is None


def test_latency_ratio_needs_at_least_5_minutes_and_stays_in_0_to_1(doc_i):
    sli = slo72.build_latency_sli(doc_i, SERVICE, LATENCY_THRESHOLD_MS)
    assert slo72.burn_at(sli, 4000, 1, LATENCY_OBJECTIVE) is None
    for minute in range(10, 4320, 7):
        bad, total = slo72.window_counts(sli, minute, 5)
        assert 0 <= bad <= total


def test_latency_threshold_without_a_bucket_is_reported_not_guessed(doc_i):
    # Coordinator decision 5 Dec (item C): use the nearest lower bucket bound and say so, never None.
    latency = slo72.evaluate_latency(doc_i, SERVICE, 250, LATENCY_OBJECTIVE, TIERS)
    assert latency["available"] is True
    assert "under 100 ms" in latency["sli_name"] and "configured 250 ms" in latency["sli_name"]
    assert "100, 300, 1000" in latency["sli_name"]


# ---- exports and timestamps ----


def test_openslo_export_carries_the_budgeting_method():
    occurrences = slo72.openslo(SERVICE, OBJECTIVE, "Occurrences", SLICE_THRESHOLD, 30)
    assert occurrences["apiVersion"] == "openslo/v1"
    assert occurrences["spec"]["budgetingMethod"] == "Occurrences"
    assert occurrences["spec"]["objectives"][0]["target"] == OBJECTIVE
    timeslices = slo72.openslo(SERVICE, OBJECTIVE, "timeslices", SLICE_THRESHOLD, 30)
    assert timeslices["spec"]["budgetingMethod"] == "Timeslices"
    assert timeslices["spec"]["objectives"][0]["timeSliceTarget"] == pytest.approx(0.99)
    assert timeslices["spec"]["objectives"][0]["timeSliceWindow"] == "1m"


def test_prometheus_rules_hold_every_window_every_tier_and_a_no_data_alert():
    rules = slo72.prometheus_rules(SERVICE, OBJECTIVE, TIERS)
    recordings, alerts = rules["groups"]
    windows = [rule["labels"]["sloth_window"] for rule in recordings["rules"]]
    assert windows == ["5m", "30m", "1h", "2h", "6h", "1d", "3d"]
    names = [rule["alert"] for rule in alerts["rules"]]
    assert names[-1] == "payments-api-availability-no-data"
    assert len(names) == 5
    tier_1 = alerts["rules"][0]["expr"]
    assert "ratio_rate1h" in tier_1 and "ratio_rate5m" in tier_1
    assert "14.4" in tier_1 and ">= 70" in tier_1


def test_minute_index_maps_to_fixture_time(doc_i):
    assert slo72.minute_to_iso(doc_i, 0) == "2026-11-30T02:05:00+06:00"
    assert slo72.minute_to_iso(doc_i, 4319) == "2026-12-03T02:04:00+06:00"
