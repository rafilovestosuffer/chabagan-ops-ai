"""Circuit Breaker per Model Provider (backend/app/ai/breaker.py)

Full Flow:
  STEP 1: Before a provider is called, ask allow_call(): closed -> call; open -> skip until the cool-down ends;
          after the cool-down the breaker is half-open and lets one trial call through (§19 Circuit Breaker)
  STEP 2: record_success() closes the breaker; record_failure() counts consecutive failures and opens it at the
          threshold (default 2 failures -> open 60 s), or re-opens it when the half-open trial fails
  STEP 3: list_breakers() is the read-only view a dashboard can call (state, failures, seconds until retry)
  STEP 4: rest_model() puts one model on a short rest after a quota error or a timeout; the chain skips it until
          model_rest() says the rest is over, so the next incident goes straight to a model that answers

State lives in this process only: each API instance protects its own outbound calls.
"""

from __future__ import annotations

import threading
import time

# --------------------------------------------------------------------
# CONSTANTS & STATE
# --------------------------------------------------------------------

CLOSED = "closed"
OPEN = "open"
HALF_OPEN = "half_open"

_LOCK = threading.Lock()
_BREAKERS: dict[str, dict] = {}
_RESTING: dict[str, tuple[float, str]] = {}  # model -> (rest ends at, error that caused it)


def read_clock() -> float:
    """Return the monotonic clock in seconds (a function so tests can move time forward)."""
    return time.monotonic()


# --------------------------------------------------------------------
# SHARED HELPERS
# --------------------------------------------------------------------

def find_breaker(provider: str) -> dict:
    """Return the breaker record of one provider, creating a closed one on first use (call with the lock held)."""
    if provider not in _BREAKERS:
        _BREAKERS[provider] = {"provider": provider, "state": CLOSED, "failures": 0, "opened_at": None,
                               "open_seconds": 0.0, "last_error": None}
    return _BREAKERS[provider]


# --------------------------------------------------------------------
# MAIN ENTRYPOINTS
# --------------------------------------------------------------------

def allow_call(provider: str) -> bool:
    """Return True when the provider may be called now; an open breaker turns half-open after its cool-down."""
    with _LOCK:
        b = find_breaker(provider)
        if b["state"] != OPEN:
            return True
        if read_clock() - b["opened_at"] < b["open_seconds"]:
            return False
        b["state"] = HALF_OPEN
        return True


def record_success(provider: str) -> None:
    """Close the breaker after a successful call."""
    with _LOCK:
        b = find_breaker(provider)
        b.update(state=CLOSED, failures=0, opened_at=None, last_error=None)


def record_failure(provider: str, error: str, threshold: int, open_seconds: float) -> None:
    """Count one failed call; open the breaker at the threshold or when the half-open trial call failed."""
    with _LOCK:
        b = find_breaker(provider)
        b["failures"] += 1
        b["last_error"] = error
        if b["state"] == HALF_OPEN or b["failures"] >= threshold:
            b.update(state=OPEN, opened_at=read_clock(), open_seconds=float(open_seconds))


def list_breakers() -> list[dict]:
    """Return every provider's breaker state for the dashboard: state, consecutive failures, seconds until retry."""
    now = read_clock()
    rows: list[dict] = []
    with _LOCK:
        for b in _BREAKERS.values():
            retry_in = None
            if b["state"] == OPEN:
                retry_in = max(0.0, round(b["open_seconds"] - (now - b["opened_at"]), 1))
            rows.append({"provider": b["provider"], "state": b["state"], "consecutive_failures": b["failures"],
                         "retry_in_seconds": retry_in, "last_error": b["last_error"]})
    return rows


def rest_model(model: str, seconds: float, error: str) -> None:
    """Skip one model for a few seconds after a quota error or a timeout (it would fail the same way again)."""
    with _LOCK:
        _RESTING[model] = (read_clock() + seconds, error)


def model_rest(model: str) -> str | None:
    """Return the error that put the model on rest while the rest lasts, else None."""
    with _LOCK:
        until, error = _RESTING.get(model, (0.0, ""))
        return error if read_clock() < until else None


def reset_breakers() -> None:
    """Forget every breaker and model rest (tests, and a fresh demo start)."""
    with _LOCK:
        _BREAKERS.clear()
        _RESTING.clear()
