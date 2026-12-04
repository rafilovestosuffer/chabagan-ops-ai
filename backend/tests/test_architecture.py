"""Architecture test (statement section 19: "an architecture test fails the build if the core imports an adapter").
The domain core may import only the Python standard library and other app.domain modules; every adapter that
backend/app/ports.py lists must exist and provide the functions named there."""

import ast
import importlib
import sys
from pathlib import Path

from app import ports

DOMAIN = Path(__file__).resolve().parents[1] / "app" / "domain"
STDLIB = set(sys.stdlib_module_names) | {"__future__"}


def imported_roots(path: Path) -> list[str]:
    """Every module a file imports, as the dotted name it starts with."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.append(node.module)
    return names


def test_domain_imports_only_stdlib_and_domain():
    offenders = []
    for path in sorted(DOMAIN.rglob("*.py")):
        for name in imported_roots(path):
            allowed = name.split(".")[0] in STDLIB or name == "app.domain" or name.startswith("app.domain.")
            if not allowed:
                offenders.append(f"{path.relative_to(DOMAIN.parent)} imports {name}")
    assert offenders == [], "the domain core must not import adapters or frameworks:\n" + "\n".join(offenders)


def test_every_required_port_has_an_adapter_that_provides_it():
    required = {"MetricsQuery", "LogQuery", "TraceQuery", "ChangeEvent", "Remediation", "Reasoning",
                "Notification", "AuditStore", "Clock", "IncidentCommand"}
    assert required <= set(ports.ADAPTERS)
    for port, adapters in ports.ADAPTERS.items():
        assert hasattr(ports, port), f"{port} has no Protocol in app/ports.py"
        for adapter in adapters:
            module = importlib.import_module(adapter["module"])
            missing = [f for f in adapter["provides"] if not hasattr(module, f)]
            assert not missing, f'{port}: {adapter["module"]} lacks {missing}'


def test_telemetry_ports_have_a_fixture_and_a_live_adapter():
    for port in ("MetricsQuery", "LogQuery", "TraceQuery"):
        kinds = " ".join(a["kind"] for a in ports.ADAPTERS[port])
        assert "fixture" in kinds and "live" in kinds
