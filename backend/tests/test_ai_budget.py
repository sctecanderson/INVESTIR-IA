"""Orçamento, custo desconhecido, cache e custos separados por fornecedor/modelo (sem rede)."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.ai.anthropic_provider import AnthropicProvider
from app.ai.budget import BudgetPolicy, check_budget, worst_case_cost_usd
from app.ai.openai_provider import OpenAIProvider
from app.config import Settings
from tests.ai_fakes import fake_openai_sdk, fake_sdk, good_explanation, openai_response, response
from tests.helpers import ScriptedProvider, breakout_session, history_then

V = "/api/v1"
MODEL = "gpt-6.1-terra"
PRICED = {"openai_model": MODEL, "openai_price_in_per_mtok": 1.0, "openai_price_out_per_mtok": 2.0}


def _oa(outcome=None, max_tokens: int = 1000):  # type: ignore[no-untyped-def]
    sdk = fake_openai_sdk(outcome or openai_response(good_explanation()))
    return OpenAIProvider("k", MODEL, max_tokens=max_tokens, sdk=sdk), sdk


def _setup(make_client, ai, **cfg):  # type: ignore[no-untyped-def]
    c = make_client(ScriptedProvider({"WIN": history_then("WIN", breakout_session("WIN", 2))}),
                    ai_client=ai, ai_provider="openai", **cfg)
    c.post(f"{V}/signals/evaluate")
    return c, c.get(f"{V}/signals").json()["data"][0]["id"]


# ---------- regras puras ----------
def test_worst_case_and_unknown_cost() -> None:
    assert worst_case_cost_usd((1.0, 2.0), 3000, 1000) == pytest.approx(0.005)
    assert worst_case_cost_usd(None, 3000, 1000) is None


def test_check_budget_rules() -> None:
    pol = BudgetPolicy(total_usd=3.5, daily_usd=1.0)
    assert check_budget(pol, 0.01, 0, 0, 0) is None
    assert check_budget(pol, None, 0, 0, 0) == "CUSTO_DESCONHECIDO"  # nunca passa
    assert check_budget(pol, 0.01, 3.495, 0, 0) == "ORCAMENTO_ESGOTADO"  # 3,495 + 0,01 > 3,50
    assert check_budget(pol, 0.01, 3.49, 0, 0) is None  # exatamente no limite ainda cabe
    assert check_budget(pol, 0.01, 0, 0.995, 0) == "ORCAMENTO_ESGOTADO"  # teto diário
    assert check_budget(pol, 0.01, 3.0, 0, 0.495) == "ORCAMENTO_ESGOTADO"  # reservas em andamento contam
    assert check_budget(BudgetPolicy(None), 5.0, 1e9, 1e9, 1e9) is None  # sem teto configurado


def test_default_budget_is_3_50_for_openai_and_provider_defaults_to_anthropic() -> None:
    s = Settings(database_url="x")
    assert s.openai_budget_usd == 3.50 and s.ai_provider == "anthropic" and s.openai_model is None
    assert s.openai_price_in_per_mtok is None and s.openai_price_out_per_mtok is None  # preço nunca chutado


def test_settings_from_env_validates_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u@h/d")
    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_MODEL", MODEL)
    monkeypatch.setenv("OPENAI_PRICE_IN_PER_MTOK", "0.5")
    monkeypatch.setenv("OPENAI_PRICE_OUT_PER_MTOK", "")
    s = Settings.from_env()
    assert (s.ai_provider, s.openai_model, s.openai_price_in_per_mtok, s.openai_price_out_per_mtok) == (
        "openai", MODEL, 0.5, None)
    monkeypatch.setenv("AI_PROVIDER", "outro")
    with pytest.raises(RuntimeError, match="AI_PROVIDER"):
        Settings.from_env()


# ---------- fluxo completo ----------
def test_unknown_cost_blocks_the_call(make_client) -> None:  # type: ignore[no-untyped-def]
    ai, sdk = _oa()
    c, sid = _setup(make_client, ai, openai_model=MODEL)  # sem preços
    r = c.post(f"{V}/signals/{sid}/analysis").json()
    assert r["status"] == "CUSTO_DESCONHECIDO" and r["explanation"] is None and r["provider"] == "openai"
    assert sdk.chat.completions.calls == []
    st = c.get(f"{V}/ai/status").json()
    assert st["priceConfigured"] is False and st["provider"] == "openai"


def test_effective_cost_is_computed_from_returned_usage_and_audited(make_client, engine) -> None:  # type: ignore[no-untyped-def]
    ai, _ = _oa(openai_response(good_explanation(), in_tok=1500, out_tok=800))
    c, sid = _setup(make_client, ai, **PRICED)
    r = c.post(f"{V}/signals/{sid}/analysis").json()
    assert r["status"] == "OK" and r["provider"] == "openai" and r["model"] == MODEL
    assert r["usage"] == {"inputTokens": 1500, "outputTokens": 800, "costUsd": pytest.approx(0.0031, abs=1e-7)}
    with engine.connect() as cn:
        row = cn.execute(text("SELECT provider, model, usage_json, price_in_per_mtok, price_out_per_mtok, cost_usd "
                              "FROM ai_analyses")).one()
    assert row.provider == "openai" and row.usage_json == {"prompt_tokens": 1500, "completion_tokens": 800}
    assert float(row.price_in_per_mtok) == 1.0 and float(row.price_out_per_mtok) == 2.0
    assert float(row.cost_usd) == pytest.approx(0.0031)


def test_budget_is_never_exceeded_and_blocked_calls_are_not_sent(make_client) -> None:  # type: ignore[no-untyped-def]
    ai, sdk = _oa(max_tokens=1000)
    c, sid = _setup(make_client, ai, openai_budget_usd=0.0065, **PRICED)
    assert c.post(f"{V}/signals/{sid}/analysis").json()["status"] == "OK"  # pior caso ~0,005 cabe
    r = c.post(f"{V}/signals/{sid}/analysis", json={"refresh": True}).json()  # gasto 0,0031 + pior caso > 0,0065
    assert r["status"] == "ORCAMENTO_ESGOTADO" and r["explanation"] is None
    assert len(sdk.chat.completions.calls) == 1
    st = c.get(f"{V}/ai/status").json()
    assert st["budgetUsd"] == 0.0065 and st["costUsd"] <= st["budgetUsd"]
    assert st["remainingUsd"] == pytest.approx(0.0065 - 0.0031, abs=1e-6)


def test_budget_smaller_than_one_worst_case_blocks_everything(make_client) -> None:  # type: ignore[no-untyped-def]
    ai, sdk = _oa(max_tokens=1000)
    c, sid = _setup(make_client, ai, openai_budget_usd=0.001, **PRICED)
    assert c.post(f"{V}/signals/{sid}/analysis").json()["status"] == "ORCAMENTO_ESGOTADO"
    assert sdk.chat.completions.calls == []


def test_daily_budget_blocks(make_client) -> None:  # type: ignore[no-untyped-def]
    ai, sdk = _oa(max_tokens=1000)
    c, sid = _setup(make_client, ai, ai_daily_budget_usd=0.001, **PRICED)
    assert c.post(f"{V}/signals/{sid}/analysis").json()["status"] == "ORCAMENTO_ESGOTADO"
    assert sdk.chat.completions.calls == []


def test_in_flight_reservations_count_against_the_budget(make_client) -> None:  # type: ignore[no-untyped-def]
    ai, _ = _oa(max_tokens=1000)
    c, sid = _setup(make_client, ai, openai_budget_usd=0.0065, **PRICED)
    svc = c.app.state.ai  # type: ignore[attr-defined]
    from sqlalchemy import select

    from app.db.models import Signal

    with svc.runner.sessions() as db:
        row = db.scalar(select(Signal).where(Signal.public_id == sid))
        from app.services.analysis import build_input, build_market

        inp = build_input(row, *build_market(svc.runner, row.symbol))
        assert svc._reserve(db, inp)[0] is None  # 1ª reserva cabe
        assert svc._reserve(db, inp)[0] == "ORCAMENTO_ESGOTADO"  # 2ª simultânea não cabe
        svc._release(svc.worst_case(inp) or 0.0)
        assert svc._reserve(db, inp)[0] is None  # liberada, volta a caber


def test_insufficient_quota_from_provider_is_reported(make_client) -> None:  # type: ignore[no-untyped-def]
    from tests.ai_fakes import sdk_error

    ai, _ = _oa(sdk_error("RateLimitError", ("APIStatusError",), code="insufficient_quota"))
    c, sid = _setup(make_client, ai, **PRICED)
    r = c.post(f"{V}/signals/{sid}/analysis").json()
    assert r["status"] == "SALDO_INSUFICIENTE" and r["error"] and "detalhe interno" not in str(r)


def test_cache_and_costs_are_separated_by_provider_and_model(make_client) -> None:  # type: ignore[no-untyped-def]
    price = {"openai_model": MODEL, "openai_price_in_per_mtok": 1.0, "openai_price_out_per_mtok": 2.0}
    a_sdk = fake_sdk(response(good_explanation()))
    claude = AnthropicProvider("k", "claude-sonnet-5-5", sdk=a_sdk)
    c1 = make_client(ScriptedProvider({"WIN": history_then("WIN", breakout_session("WIN", 2))}), ai_client=claude)
    c1.post(f"{V}/signals/evaluate")
    sid = c1.get(f"{V}/signals").json()["data"][0]["id"]
    assert c1.post(f"{V}/signals/{sid}/analysis").json()["cached"] is False
    assert c1.post(f"{V}/signals/{sid}/analysis").json()["cached"] is True  # mesmo fornecedor/modelo: cache

    gpt, o_sdk = _oa()
    c2 = make_client(ScriptedProvider({"WIN": history_then("WIN", breakout_session("WIN", 2))}), ai_client=gpt,
                     ai_provider="openai", **price)
    c2.post(f"{V}/signals/evaluate")
    r = c2.post(f"{V}/signals/{sid}/analysis").json()
    assert r["cached"] is False and r["provider"] == "openai"  # a análise da Anthropic NÃO é reaproveitada
    assert len(o_sdk.chat.completions.calls) == 1 and len(a_sdk.messages.calls) == 1

    st = c2.get(f"{V}/ai/status").json()
    by = {(x["provider"], x["model"]): x for x in st["byModel"]}
    assert set(by) == {("anthropic", "claude-sonnet-5-5"), ("openai", MODEL)}
    assert st["analyses"] == 1 and by[("anthropic", "claude-sonnet-5-5")]["costUsd"] > 0  # totais = fornecedor ativo
    assert by[("openai", MODEL)]["costUsd"] == pytest.approx(0.0031, abs=1e-6)
    assert c1.get(f"{V}/ai/status").json()["provider"] == "anthropic"
    assert c1.get(f"{V}/ai/status").json()["analyses"] == 1


def test_unknown_anthropic_model_is_also_blocked(make_client) -> None:  # type: ignore[no-untyped-def]
    sdk = fake_sdk(response(good_explanation()))
    ai = AnthropicProvider("k", "claude-modelo-sem-preco", sdk=sdk)
    c = make_client(ScriptedProvider({"WIN": history_then("WIN", breakout_session("WIN", 2))}), ai_client=ai)
    c.post(f"{V}/signals/evaluate")
    sid = c.get(f"{V}/signals").json()["data"][0]["id"]
    assert c.post(f"{V}/signals/{sid}/analysis").json()["status"] == "CUSTO_DESCONHECIDO"
    assert sdk.messages.calls == []


def test_network_guard_blocks_any_external_connection() -> None:
    """Salvaguarda da suíte: nenhuma chamada fora do loopback (OpenAI/Anthropic) é possível nos testes."""
    import socket

    s = socket.socket()
    with pytest.raises(AssertionError, match="chamada externa bloqueada"):
        s.connect(("api.openai.com", 443))
    s.close()
