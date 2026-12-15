"""Prova da separação IA ↔ motor quantitativo ↔ Risk Engine (estática e comportamental)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import text

from app.ai import client as aic
from app.ai.client import AIClient
from app.ai.schemas import AnalysisInput
from tests.ai_fakes import fake_sdk, good_explanation, response
from tests.helpers import ScriptedProvider, breakout_session, history_then

APP = Path(__file__).resolve().parents[1] / "app"
V = "/api/v1"
# a IA não pode importar nada do motor, guardas, banco, serviços, API, domínio, backtest ou risco
AI_FORBIDDEN = ("app.quant", "app.guards", "app.db", "app.services", "app.api", "app.backtest", "app.risk",
                "app.domain", "app.data_providers", "app.config", "sqlalchemy", "fastapi")
NO_AI = ("app.ai", "anthropic")


def _imports(pkg: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for f in (APP / pkg).rglob("*.py"):
        for node in ast.walk(ast.parse(f.read_text())):
            if isinstance(node, ast.Import):
                out += [(f.name, a.name) for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                out.append((f.name, node.module))
    return out


def test_ai_package_imports_nothing_from_engine_or_risk() -> None:
    bad = [(f, m) for f, m in _imports("ai") if m.startswith(AI_FORBIDDEN)]
    assert bad == []


@pytest.mark.parametrize("pkg", ["quant", "guards", "backtest", "risk", "domain", "data_providers"])
def test_engine_guards_and_risk_never_import_ai(pkg: str) -> None:
    assert [(f, m) for f, m in _imports(pkg) if m.startswith(NO_AI)] == []


def test_risk_engine_package_exists_and_is_independent() -> None:
    assert (APP / "risk" / "__init__.py").exists()


def test_ai_input_is_read_only() -> None:
    from app.services.analysis import build_input  # noqa: F401  (apenas garante o caminho de construção)

    fields = AnalysisInput.model_fields
    assert set(fields) == {"signal", "market", "data", "unavailable"}
    from app.ai.schemas import SignalFacts

    sf = SignalFacts(id="x", symbol="WIN", direction="COMPRA", status="BUY", strategy="s", strategy_version="1",
                     model_version="1", issued_at="t", reference_price=1.0, stop=1.0, targets=(1.0,), risk_reward=1.0,
                     score=50, calibration="NAO_CALIBRADO", regime="TENDENCIA", confirmation=(), invalidation=(),
                     history=())
    with pytest.raises(ValidationError):
        sf.score = 99  # type: ignore[misc]


def test_ai_module_has_no_write_or_order_surface() -> None:
    src = " ".join(f.read_text() for f in (APP / "ai").rglob("*.py"))
    for forbidden in ("session.add", ".commit(", "INSERT", "UPDATE ", "DELETE ", "place_order", "broker"):
        assert forbidden not in src


def _snapshot(engine) -> tuple:  # type: ignore[no-untyped-def]
    with engine.connect() as c:
        sig = c.execute(text("SELECT id,status,score,stop,reference_price,targets,updated_at FROM signals ORDER BY id")).all()
        ch = c.execute(text("SELECT count(*) FROM signal_state_changes")).scalar()
    return sig, ch


def _client_with_signal(make_client, ai):  # type: ignore[no-untyped-def]
    c = make_client(ScriptedProvider({"WIN": history_then("WIN", breakout_session("WIN", 2))}), ai_client=ai)
    c.post(f"{V}/signals/evaluate")
    sid = c.get(f"{V}/signals").json()["data"][0]["id"]
    return c, sid


def test_ai_analysis_does_not_touch_signals_or_audit_trail(make_client, engine) -> None:  # type: ignore[no-untyped-def]
    ai = AIClient("k", "claude-opus-5-5", sdk=fake_sdk(response(good_explanation())))
    c, sid = _client_with_signal(make_client, ai)
    before = _snapshot(engine)
    r = c.post(f"{V}/signals/{sid}/analysis")
    assert r.status_code == 200 and r.json()["status"] == "OK"
    assert _snapshot(engine) == before
    assert c.get(f"{V}/signals/{sid}").json()["score"] == before[0][0].score


def test_engine_makes_zero_ai_calls(make_client) -> None:  # type: ignore[no-untyped-def]
    sdk = fake_sdk(response(good_explanation()))
    ai = AIClient("k", "claude-opus-5-5", sdk=sdk)
    c, _ = _client_with_signal(make_client, ai)
    c.post(f"{V}/signals/evaluate")
    c.get(f"{V}/data/status")
    assert sdk.messages.calls == []


@pytest.mark.parametrize("failure", ["disabled", "timeout", "down"])
def test_engine_works_when_ai_is_unavailable(make_client, failure) -> None:  # type: ignore[no-untyped-def]
    import anthropic
    import httpx2 as httpx

    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    sdk = {"disabled": None, "timeout": fake_sdk(anthropic.APITimeoutError(request=req)),
           "down": fake_sdk(anthropic.APIConnectionError(request=req))}[failure]
    ai = AIClient(None if failure == "disabled" else "k", "claude-opus-5-5", sdk=sdk)
    c, sid = _client_with_signal(make_client, ai)  # sinais são criados mesmo sem IA
    r = c.post(f"{V}/signals/{sid}/analysis")
    assert r.status_code == 200 and r.json()["status"] != "OK" and r.json()["explanation"] is None
    assert c.post(f"{V}/signals/evaluate").status_code == 200
    assert c.get(f"{V}/signals").json()["total"] >= 1


def test_ai_status_constants_cover_failures() -> None:
    assert {aic.DISABLED, aic.TIMEOUT, aic.UNAVAILABLE, aic.CIRCUIT_OPEN} <= set(aic.FAILURE_MESSAGES)
