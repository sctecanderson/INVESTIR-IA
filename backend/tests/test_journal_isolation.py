"""Diário 8.2 (commit 1): isolamento arquitetural — sem IA, rede, banco, corretora, ordens, motor, guardas ou Risk Engine."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "app"
JOURNAL = APP / "journal"
ALLOWED_TOP = {"__future__", "collections", "dataclasses", "datetime", "decimal", "typing", "zoneinfo", "app"}


def _imports(path: Path) -> list[str]:
    out: list[str] = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            out += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.append(node.module)
    return out


def _identifiers(path: Path) -> set[str]:
    ids: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Name):
            ids.add(node.id)
        elif isinstance(node, ast.Attribute):
            ids.add(node.attr)
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            ids.add(node.name)
        elif isinstance(node, ast.arg):
            ids.add(node.arg)
    ids.update(_imports(path))
    return ids


def test_journal_uses_only_stdlib_and_itself() -> None:
    files = list(JOURNAL.rglob("*.py"))
    assert len(files) >= 8
    for f in files:
        for mod in _imports(f):
            top = mod.split(".")[0]
            assert top in ALLOWED_TOP, f"{f.name} importa {mod}"
            if top == "app":
                assert mod == "app.journal" or mod.startswith("app.journal."), f"{f.name} importa {mod}"
            else:
                assert top in sys.stdlib_module_names or top == "__future__"


def test_journal_never_imports_ai_risk_engine_guards_db_api_or_network() -> None:
    forbidden = ("app.ai", "app.risk", "app.quant", "app.guards", "app.db", "app.services", "app.api", "app.config",
                 "app.backtest", "app.data_providers", "sqlalchemy", "fastapi", "anthropic", "openai", "httpx")
    assert [(f.name, m) for f in JOURNAL.rglob("*.py") for m in _imports(f) if m.startswith(forbidden)] == []


def test_journal_has_no_order_broker_network_or_write_surface() -> None:
    words = ("order", "broker", "corretora", "requests", "httpx", "urllib", "socket", "anthropic", "openai", "commit",
             "execute", "session", "connect", "send")
    for f in JOURNAL.rglob("*.py"):
        for ident in _identifiers(f):
            low = ident.lower()
            assert not any(w in low for w in words), f"{f.name}: {ident}"


@pytest.mark.parametrize("pkg", ["ai", "quant", "guards", "backtest", "domain", "data_providers", "risk"])
def test_other_layers_never_import_the_journal(pkg: str) -> None:
    for f in (APP / pkg).rglob("*.py"):
        assert [m for m in _imports(f) if m.startswith("app.journal")] == [], f.name


def test_only_the_service_bridge_imports_journal_and_risk_together() -> None:
    both = [str(f.relative_to(APP)) for f in APP.rglob("*.py")
            if any(m.startswith("app.journal") for m in _imports(f)) and any(m.startswith("app.risk") for m in _imports(f))]
    assert both == ["services/journal_risk.py"]
    src = (APP / "services" / "journal_risk.py").read_text()
    for word in ("session", "commit", "INSERT", "UPDATE ", "DELETE ", "app.ai", "anthropic", "httpx", "socket"):
        assert word not in src, word


def test_risk_engine_files_do_not_know_the_journal() -> None:
    for f in (APP / "risk").rglob("*.py"):
        assert "journal" not in f.read_text().lower(), f.name


def test_ai_input_does_not_carry_journal_data() -> None:
    from app.ai.schemas import AnalysisInput

    assert set(AnalysisInput.model_fields) == {"signal", "market", "data", "unavailable"}
