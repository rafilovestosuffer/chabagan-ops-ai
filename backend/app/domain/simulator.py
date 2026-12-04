"""Simulated cluster: the error ratio on the edge path as a pure function of the live configuration values.
Calibrated from the fixture (bad values -> the observed ratio; values at or above the healthy limit -> baseline).
It takes no scenario name, so a judge who restores a different value gets a different, honest result. Labelled 'simulated'."""

from __future__ import annotations


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def error_ratio(live: dict, bad: dict, good: dict, observed_ratio: float, baseline: float) -> tuple[float, str]:
    """live/bad/good map field -> value. Each limit field interpolates between its bad and good value:
    at or above good -> baseline, at the bad value -> the observed ratio, 0 -> total outage."""
    if not bad:
        return observed_ratio, "no configuration lever: the failure is not changed by this action"
    worst = baseline
    notes = []
    for field, bad_value in bad.items():
        cur, b, g = _num(live.get(field)), _num(bad_value), _num(good.get(field))
        if cur is None or b is None or g is None:
            continue
        if g <= b:
            continue  # not a capacity limit (e.g. a retry count, where the lower value is the healthy one)
        if cur <= 0:
            return 1.0, f"{field.split('.')[-1]}={cur:g}: the proxy cannot open any connection (full outage)"
        if cur >= g:
            share = 0.0
        elif cur <= b:
            share = 1.0
        else:
            share = (g - cur) / (g - b)
        r = baseline + (observed_ratio - baseline) * share
        notes.append(f"{field.split('.')[-1]}={cur:g} (bad {b:g}, healthy {g:g})")
        worst = max(worst, r)
    return worst, "; ".join(notes) or "no limit field changed"


def post_window(error_ratio_value: float, total: int) -> dict:
    """A simulated 5-minute window after the action at the same request rate."""
    errors = round(total * error_ratio_value)
    return {"errors": errors, "total": total, "error_ratio": errors / total if total else 0.0}
