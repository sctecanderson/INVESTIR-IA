"""Endpoints de análise: persistência/auditoria, cache, limite de taxa, falhas, imutabilidade da trilha."""

from __future__ import annotations

import anthropic
import httpx2 as httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.ai.client import AIClient
from tests.ai_fakes import fake_sdk, good_explanation, response
from tests.helpers import ScriptedProvider, breakout_session, history_then

V = "/api/v1"
REQ = httpx.Request("POST", "https://api.anthropic.com/v1/messages")


def _setup(make_client, outcome=None, key="k", **cfg):  # type: ignore[no-untyped-def]
    sdk = fake_sdk(outcome if outcome is not None else response(good_explanation()))
    ai = AIClient(key, "claude-opus-5-5", sdk=sdk if key else None)
    c = make_client(ScriptedProvider({"WIN": history_then("WIN", breakout_session("WIN", 2))}), ai_client=ai, **cfg)
    c.post(f"{V}/signals/evaluate")
    return c, c.get(f"{V}/signals").json()["data"][0]["id"], sdk


def test_analysis_is_stored_with_model_version_timestamp_and_result(make_client, engine) -> None:  # type: ignore[no-untyped-def]
    c, sid, _ = _setup(make_client)
    r = c.post(f"{V}/signals/{sid}/analysis").json()
    assert r["status"] == "OK" and r["model"] == "claude-opus-5-5" and r["promptVersion"] == "explain-1.0.0"
    assert r["servedModel"] == "claude-opus-5-5" and r["requestedAt"] and r["cached"] is False
    assert r["usage"]["inputTokens"] == 2200 and r["usage"]["costUsd"] == pytest.approx(0.0588, abs=1e-4)
    assert "não é recomendação" in r["disclaimer"]
    e = r["explanation"]
    assert e["sufficiency"] in {"SUFICIENTE", "PARCIAL", "INSUFICIENTE"}
    assert e["whyGenerated"] and "missingInformation" in e
    with engine.connect() as cn:
        row = cn.execute(text("SELECT status, model, prompt_version, input_hash, input_json, result_json, cost_usd "
                              "FROM ai_analyses")).one()
    assert row.status == "OK" and len(row.input_hash) == 64 and row.input_json["signal"]["id"] == sid
    assert row.result_json["summary"] and float(row.cost_usd) > 0


def test_server_adds_missing_information_not_left_to_model(make_client) -> None:  # type: ignore[no-untyped-def]
    c, sid, _ = _setup(make_client, response(good_explanation(missing_information=[])))
    miss = c.post(f"{V}/signals/{sid}/analysis").json()["explanation"]["missingInformation"]
    joined = " ".join(miss)
    assert "notícias" in joined and "calendário" in joined and "dados reais" in joined


def test_cache_hit_avoids_second_paid_call_and_refresh_forces_one(make_client) -> None:  # type: ignore[no-untyped-def]
    c, sid, sdk = _setup(make_client)
    c.post(f"{V}/signals/{sid}/analysis")
    again = c.post(f"{V}/signals/{sid}/analysis").json()
    assert again["cached"] is True and len(sdk.messages.calls) == 1
    forced = c.post(f"{V}/signals/{sid}/analysis", json={"refresh": True}).json()
    assert forced["cached"] is False and len(sdk.messages.calls) == 2


def test_get_latest_never_calls_the_api(make_client) -> None:  # type: ignore[no-untyped-def]
    c, sid, sdk = _setup(make_client)
    assert c.get(f"{V}/signals/{sid}/analysis").json() is None
    c.post(f"{V}/signals/{sid}/analysis")
    assert c.get(f"{V}/signals/{sid}/analysis").json()["status"] == "OK" and len(sdk.messages.calls) == 1


def test_unknown_signal_is_404(make_client) -> None:  # type: ignore[no-untyped-def]
    c, _, _ = _setup(make_client)
    assert c.post(f"{V}/signals/SIM-WIN-99999/analysis").status_code == 404
    assert c.get(f"{V}/signals/SIM-WIN-99999/analysis").status_code == 404


def test_disabled_ai_reports_clearly_and_stores_nothing(make_client, engine) -> None:  # type: ignore[no-untyped-def]
    c, sid, _ = _setup(make_client, key=None)
    r = c.post(f"{V}/signals/{sid}/analysis").json()
    assert r["status"] == "DESABILITADA" and "ANTHROPIC_API_KEY" in r["error"] and r["explanation"] is None
    with engine.connect() as cn:
        assert cn.execute(text("SELECT count(*) FROM ai_analyses")).scalar() == 0
    assert c.get(f"{V}/ai/status").json()["enabled"] is False


def test_api_failure_is_stored_and_does_not_leak(make_client, engine) -> None:  # type: ignore[no-untyped-def]
    c, sid, _ = _setup(make_client, anthropic.APITimeoutError(request=REQ))
    r = c.post(f"{V}/signals/{sid}/analysis").json()
    assert r["status"] == "TIMEOUT" and r["explanation"] is None and r["error"]
    with engine.connect() as cn:
        assert cn.execute(text("SELECT status FROM ai_analyses")).scalar() == "TIMEOUT"
    assert c.get(f"{V}/signals/{sid}").status_code == 200  # sinal intacto


def test_rate_limit_returns_429(make_client) -> None:  # type: ignore[no-untyped-def]
    c, sid, sdk = _setup(make_client, ai_max_per_minute=2)
    for _ in range(2):
        assert c.post(f"{V}/signals/{sid}/analysis", json={"refresh": True}).status_code == 200
    assert c.post(f"{V}/signals/{sid}/analysis", json={"refresh": True}).status_code == 429
    assert len(sdk.messages.calls) == 2


def test_ai_status_totals(make_client) -> None:  # type: ignore[no-untyped-def]
    c, sid, _ = _setup(make_client)
    c.post(f"{V}/signals/{sid}/analysis")
    st = c.get(f"{V}/ai/status").json()
    assert st["enabled"] and st["analyses"] == 1 and st["costUsd"] > 0 and st["model"] == "claude-opus-5-5"
    assert "apiKey" not in str(st) and "sk-ant" not in str(st)


def test_ai_analyses_table_is_append_only(make_client, engine) -> None:  # type: ignore[no-untyped-def]
    c, sid, _ = _setup(make_client)
    c.post(f"{V}/signals/{sid}/analysis")
    with engine.begin() as cn, pytest.raises(DBAPIError):
        cn.execute(text("UPDATE ai_analyses SET status='X'"))
    with engine.begin() as cn, pytest.raises(DBAPIError):
        cn.execute(text("DELETE FROM ai_analyses"))
