# ADR 0001: Hexagonal core with ports and adapters, and how the boundary is tested

Status: accepted (4 Dec 2026). Statement section 19 makes this style mandatory.

## Context

The statement requires a domain core (SLO arithmetic, exclusions, attribution, safety chain, guardrails, lifecycle, audit
model) that imports no framework, database driver, HTTP client, LLM SDK, telemetry client, Git or Kubernetes library.
It names ten ports (MetricsQuery, LogQuery, TraceQuery, ChangeEvent, Remediation, Reasoning, Notification, AuditStore,
Clock driven; IncidentCommand driving), asks for a second adapter that can be swapped in by configuration during
judging, and asks for an architecture test that fails the build if the core imports an adapter.

The team has four people and about 20 hours. The code had to stay small enough for each member to explain.

## Decision

Four layers under `backend/app/` (rules in `backend/CODING_STYLE.md`):

| Layer | Folder | May import |
|---|---|---|
| Domain core | `domain/` (`slo.py`, `slo72.py`, `counters.py`, `classify.py`, `attribution.py`, `changes/`, `impact.py`, `safety.py`, `lifecycle.py`, `gitops.py`, `saga.py`, `recovery.py`, `review.py`, `simulator.py`, `pipeline_faults.py`) | the Python standard library and other `app.domain` modules only |
| Application | `application/` (`service.py`, `advanced.py`, `controls.py`, `runner.py`, `observability.py`, `telemetry.py`) | domain, adapters, `ai/` |
| Adapters | `adapters/` (`fixtures.py`, `advanced.py`, `store.py`, `telemetry_store.py`, `git_pr.py`, `own_telemetry.py`, `selfmetrics.py`) and `ai/` (`reasoning.py`, `agent.py`, `tools.py`, `breaker.py`) | anything |
| Driving adapter | `main.py`, `routers/health.py`, `routers/otlp.py` (FastAPI) | application |

Domain functions take plain dicts and lists and return dicts with a `reason` string. All I/O (SQLite, HTTP to model
providers, `git` subprocess calls, HTTP to the Collector) happens in adapters. The interfaces and the map from each
port to its current adapters live in `backend/app/ports.py`; `docs/ARCHITECTURE.md` lists that map and says where a
port is a module boundary rather than a separate adapter class.

Two ports can be switched at runtime by configuration only (`POST /api/config`, stored as a `config_changed` event):

- Reasoning: `reasoning_adapter` = `rules` | `llm` | `fault` (also the "AI reasoning" selector in the console header).
- Remediation: `remediation_channel` = `direct_apply` (simulated cluster) | `git_pr` (local Git repository). Part II
  findings whose cause is a Git commit always use `git_pr` (`service._channel`).

## How the boundary is tested

- `backend/tests/test_architecture.py::test_domain_imports_only_stdlib_and_domain` parses every file under
  `app/domain/` with `ast` and fails if any import is outside the standard library and `app.domain`.
- `test_every_required_port_has_an_adapter_that_provides_it` checks that all ten required ports are listed in
  `app/ports.py`, that each has a Protocol there, and that every listed adapter module exists and has the named
  functions.
- `test_telemetry_ports_have_a_fixture_and_a_live_adapter` checks that MetricsQuery, LogQuery and TraceQuery each list a
  fixture adapter and a live adapter.
- Domain modules have unit tests that read like the statement (input rows, expected numbers): `test_slo72.py`,
  `test_counters.py`, `test_guards.py`, `test_gitops.py`, `test_variants.py`, `test_advanced_attribution.py`.

## Consequences

- The domain can be tested without a database or network; the test suite runs against the domain or through FastAPI's
  `TestClient` on a throw-away SQLite file (`tests/conftest.py`), with no live service or model.
- The architecture test checks imports, not behaviour. It does not prove that an adapter honours its port's contract;
  there are no per-port contract tests that run the fixture and live adapters against the same assertions.
- Some driven ports are functions inside the application layer rather than separate adapter modules: the simulated
  cluster (`service._execute_effect`) and the notification adapter (`service.send_notification`). They are labelled
  "simulated" on screen and in the audit trail.
- The incident pipeline reads telemetry from the fixture adapters. The live telemetry adapter
  (`adapters/telemetry_store.py`, filled by the OpenTelemetry Collector) is reached through `/api/telemetry/*`; there is
  no runtime setting that makes the incident pipeline read from it instead.

## Alternatives rejected

- Layered MVC with the database model as the domain: the statement forbids drivers in the core.
- A dependency-injection framework: one more thing to explain; plain module imports and a port table were enough.
- One Python package per adapter with entry points: too much structure for a 20-hour build.
