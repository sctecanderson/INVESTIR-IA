"""O motor quantitativo não pode depender do LLM, do banco nem da API."""

import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
FORBIDDEN = ("app.ai", "anthropic", "app.db", "app.api", "app.services", "sqlalchemy", "fastapi", "httpx", "requests")


def _imports(pkg: str) -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    for f in (APP / pkg).rglob("*.py"):
        for node in ast.walk(ast.parse(f.read_text())):
            mods: list[str] = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods = [node.module]
            found.update((f.name, m) for m in mods)
    return found


def test_quant_and_guards_do_not_import_llm_db_or_api() -> None:
    for pkg in ("quant", "guards", "backtest"):
        bad = [(f, m) for f, m in _imports(pkg) if m.startswith(FORBIDDEN)]
        assert bad == [], f"app/{pkg} importa dependência proibida: {bad}"


def test_ai_package_has_no_write_path_into_rules() -> None:
    # a camada de IA (etapa 7) só pode LER: nenhuma função do motor é importada com efeito de escrita
    assert not any(m.startswith("app.quant.engine") and n != "__init__.py" for n, m in _imports("ai"))


def test_no_order_execution_code_in_backend() -> None:
    import re

    bad = re.compile(r"(place_order|send_order|submit_order|execute_order|/orders|broker)", re.IGNORECASE)
    hits = [str(f) for f in APP.rglob("*.py") if bad.search(f.read_text())]
    assert hits == []
