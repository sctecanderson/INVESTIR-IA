"""Risk Engine 8.1: isolamento arquitetural (estático) — sem IA, rede, banco, API, motor nem ordens."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "app"
RISK = APP / "risk"
# o pacote usa somente biblioteca padrão e ele mesmo
ALLOWED_TOP = {"__future__", "dataclasses", "datetime", "decimal", "typing", "zoneinfo", "app"}


def _imports(path: Path) -> list[str]:
    out: list[str] = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            out += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.append(node.module)
    return out


def test_risk_package_uses_only_stdlib_and_itself() -> None:
    files = list(RISK.rglob("*.py"))
    assert len(files) >= 6
    for f in files:
        for mod in _imports(f):
            top = mod.split(".")[0]
            assert top in ALLOWED_TOP, f"{f.name} importa {mod}"
            if top == "app":
                assert mod == "app.risk" or mod.startswith("app.risk."), f"{f.name} importa {mod}"
            assert top in sys.stdlib_module_names or top == "app"


def test_risk_never_imports_ai_network_db_api_or_engine() -> None:
    forbidden = ("app.ai", "app.quant", "app.guards", "app.db", "app.services", "app.api", "app.config",
                 "app.backtest", "app.data_providers", "sqlalchemy", "fastapi", "anthropic", "openai", "httpx")
    bad = [(f.name, m) for f in RISK.rglob("*.py") for m in _imports(f) if m.startswith(forbidden)]
    assert bad == []


def _identifiers(path: Path) -> set[str]:
    """Nomes realmente usados no código (variáveis, atributos, funções, classes, imports); ignora docstrings."""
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
    ids.update(m for m in _imports(path))
    return ids


def test_risk_has_no_order_network_or_write_surface() -> None:
    words = ("order_send", "place_order", "send_order", "submit_order", "broker", "requests", "httpx", "urllib",
             "socket", "anthropic", "openai", "commit", "execute", "session", "connect")
    allowed = {"executed"}  # única exceção: Decision.executed, constante False (testada em test_risk_gate.py)
    for f in RISK.rglob("*.py"):
        for ident in _identifiers(f) - allowed:
            low = ident.lower()
            assert not any(w in low for w in words), f"{f.name}: {ident}"


@pytest.mark.parametrize("pkg", ["ai", "quant", "guards", "backtest", "domain", "data_providers"])
def test_other_layers_do_not_depend_on_risk(pkg: str) -> None:
    # o motor, as guardas, a IA e os dados não conhecem (nem são controlados por) o Risk Engine
    for f in (APP / pkg).rglob("*.py"):
        assert [m for m in _imports(f) if m.startswith("app.risk")] == [], f.name


def test_risk_bridges_are_the_only_importers_and_are_read_only() -> None:
    users = sorted(
        str(f.relative_to(APP)) for f in APP.rglob("*.py") if f.parts[-2] != "risk"
        and any(m.startswith("app.risk") for m in _imports(f))
    )
    # services/journal_risk.py (8.2) é a segunda ponte, pura e somente-leitura (convertida de operações do Diário)
    assert users == ["services/journal_risk.py", "services/risk.py"]
    for name in ("risk.py", "journal_risk.py"):
        src = (APP / "services" / name).read_text()
        for word in ("session.add", ".commit(", "INSERT", "UPDATE ", "DELETE ", "place_order", "app.ai", "anthropic"):
            assert word not in src, (name, word)
