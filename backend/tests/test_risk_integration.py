"""Risk Engine 8.1: integração com sinais reais no PostgreSQL — leitura apenas, sem alterar sinais nem estados."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import event, text

from app.config import Settings
from app.risk import ClosedTrade, RiskInputError, RiskParams
from app.services.risk import DEMO_SPECS, evaluate_signal, params_from_settings, plan_from_signal
from tests.helpers import ScriptedProvider, breakout_session, history_then

V = "/api/v1"
NOW = datetime(2026, 12, 9, 15, 0, 0, tzinfo=UTC)


def _snapshot(engine):  # type: ignore[no-untyped-def]
    with engine.connect() as c:
        sig = c.execute(text("SELECT id,status,score,stop,reference_price,targets,direction,updated_at "
                             "FROM signals ORDER BY id")).all()
        ch = c.execute(text("SELECT id,signal_id,from_status,to_status,changed_at FROM signal_state_changes "
                            "ORDER BY id")).all()
    return sig, ch


@pytest.fixture()
def signal_id(make_client, engine) -> str:  # type: ignore[no-untyped-def]
    c = make_client(ScriptedProvider({"WIN": history_then("WIN", breakout_session("WIN", 2))}))
    c.post(f"{V}/signals/evaluate")
    return c.get(f"{V}/signals").json()["data"][0]["id"]


def _confirm(engine, sid: str, direction: str = "COMPRA") -> None:  # type: ignore[no-untyped-def]
    """Prepara o cenário de teste (fora da janela de leitura): sinal confirmado com plano coerente."""
    stop, target = ("127945", "[128100]") if direction == "COMPRA" else ("128055", "[127900]")
    with engine.begin() as c:
        c.execute(text(f"UPDATE signals SET status=:s, direction=:d, reference_price=128000, stop={stop}, "
                       f"targets='{target}'::jsonb WHERE public_id=:p"),
                  {"s": "BUY" if direction == "COMPRA" else "SELL", "d": direction, "p": sid})


def test_unconfirmed_neutral_signal_is_blocked_with_auditable_reasons(db, signal_id) -> None:  # type: ignore[no-untyped-def]
    d = evaluate_signal(db, signal_id, RiskParams(), [], NOW)
    assert not d.allowed and d.contracts == 0
    assert {"DIRECAO_INVALIDA", "SINAL_NAO_CONFIRMADO"} <= set(d.codes)
    assert d.to_dict()["risk_decision"]["blocks"] and d.params["capital"] == "10000"


@pytest.mark.parametrize("direction", ["COMPRA", "VENDA"])
def test_confirmed_signal_is_allowed_and_sized(db, engine, signal_id, direction) -> None:  # type: ignore[no-untyped-def]
    _confirm(engine, signal_id, direction)
    db.expire_all()
    d = evaluate_signal(db, signal_id, RiskParams(max_contracts=100), [], NOW, requested_contracts=5)
    assert d.allowed and d.contracts == 9 and d.sizing is not None and d.sizing.risk_per_contract == D("11.00")


def test_breakers_block_a_confirmed_signal(db, engine, signal_id) -> None:  # type: ignore[no-untyped-def]
    _confirm(engine, signal_id)
    db.expire_all()
    trades = [ClosedTrade(NOW - timedelta(minutes=5), D(-310), True)]
    d = evaluate_signal(db, signal_id, RiskParams(), trades, NOW)
    assert set(d.codes) == {"CIRCUIT_BREAKER_DIARIO", "REVENGE_TRADING"}


def test_evaluation_is_strictly_read_only(db, engine, signal_id) -> None:  # type: ignore[no-untyped-def]
    _confirm(engine, signal_id)
    db.expire_all()
    before = _snapshot(engine)
    stmts: list[str] = []
    event.listen(engine, "before_cursor_execute", lambda *a: stmts.append(a[2].lstrip().split()[0].upper()))
    for _ in range(3):
        evaluate_signal(db, signal_id, RiskParams(), [ClosedTrade(NOW - timedelta(hours=1), D(-50))], NOW)
    db.rollback()
    assert stmts and set(stmts) == {"SELECT"}  # nenhuma escrita (INSERT/UPDATE/DELETE) no banco
    assert _snapshot(engine) == before  # sinais e trilha de estados intactos (inclui updated_at)


def test_unknown_signal_and_bad_inputs(db, signal_id) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(LookupError):
        evaluate_signal(db, "SIM-WIN-99999", RiskParams(), [], NOW)
    with pytest.raises(RiskInputError):
        evaluate_signal(db, signal_id, RiskParams(), [], datetime(2026, 12, 9, 15, 0, 0))  # now sem fuso


def test_plan_from_signal_and_demo_specs(db, signal_id) -> None:  # type: ignore[no-untyped-def]
    from sqlalchemy import select

    from app.db.models import Signal

    sig = db.scalar(select(Signal).where(Signal.public_id == signal_id))
    p = plan_from_signal(sig)
    assert (p.symbol, p.direction, p.entry, p.stop) == (sig.symbol, sig.direction, sig.reference_price, sig.stop)
    assert DEMO_SPECS["WIN"].point_value == D("0.2") and DEMO_SPECS["WIN"].tick == D(5)
    assert DEMO_SPECS["WDO"].point_value == D(10) and DEMO_SPECS["WDO"].tick == D("0.5")


def test_params_from_settings_defaults_and_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    d = params_from_settings(Settings(database_url="postgresql+psycopg://u@h/d"))
    assert (d.capital, d.risk_per_trade_pct, d.max_daily_loss_pct, d.stop_cooldown_minutes) == (
        D(10000), D(1), D(3), 15)
    for k, v in {"DATABASE_URL": "postgresql+psycopg://u@h/d", "RISK_CAPITAL_BRL": "50000", "RISK_PER_TRADE_PCT": "0.5",
                 "RISK_MAX_DAILY_LOSS_PCT": "2", "RISK_STOP_COOLDOWN_MIN": "30", "RISK_MAX_CONTRACTS": "8",
                 "RISK_MAX_DRAWDOWN_PCT": "4", "RISK_BLOCKED_REGIMES": "ALTA_VOLATILIDADE, LATERALIZACAO"}.items():
        monkeypatch.setenv(k, v)
    o = params_from_settings(Settings.from_env())
    assert (o.capital, o.risk_per_trade_pct, o.max_daily_loss_pct, o.stop_cooldown_minutes, o.max_contracts,
            o.max_drawdown_pct) == (D(50000), D("0.5"), D(2), 30, 8, D(4))
    assert o.blocked_regimes == frozenset({"ALTA_VOLATILIDADE", "LATERALIZACAO"})


def test_no_external_calls_during_risk_evaluation(db, engine, signal_id) -> None:  # type: ignore[no-untyped-def]
    from tests.conftest import EXTERNAL_ATTEMPTS

    _confirm(engine, signal_id)
    db.expire_all()
    evaluate_signal(db, signal_id, RiskParams(), [], NOW)
    assert EXTERNAL_ATTEMPTS == []


def test_demo_specs_are_never_homologated() -> None:
    assert set(DEMO_SPECS) == {"WIN", "WDO"}
    for s in DEMO_SPECS.values():
        assert s.homologated is False and s.snapshot()["status"] == "DEMONSTRACAO_NAO_HOMOLOGADA"


def test_decision_from_a_real_signal_reports_demo_contract_and_no_execution(db, engine, signal_id) -> None:  # type: ignore[no-untyped-def]
    _confirm(engine, signal_id)
    db.expire_all()
    d = evaluate_signal(db, signal_id, RiskParams(), [], NOW).to_dict()
    assert d["contract"]["status"] == "DEMONSTRACAO_NAO_HOMOLOGADA"
    assert d["execution"]["executed"] is False and d["execution"]["orders_sent"] == 0


def test_evaluation_works_inside_a_read_only_transaction_for_every_signal(db, engine, signal_id) -> None:  # type: ignore[no-untyped-def]
    """Prova mais forte: com a transação em modo SOMENTE LEITURA do PostgreSQL, qualquer escrita falharia."""
    _confirm(engine, signal_id)
    db.expire_all()
    before = _snapshot(engine)
    db.execute(text("SET TRANSACTION READ ONLY"))
    ids = [r[0] for r in db.execute(text("SELECT public_id FROM signals ORDER BY id"))]
    assert ids
    for pid in ids:
        evaluate_signal(db, pid, RiskParams(), [ClosedTrade(NOW - timedelta(minutes=3), D(-20), True)], NOW)
    with pytest.raises(Exception, match="read-only"):  # sanidade: o modo realmente impede escrita
        db.execute(text("UPDATE signals SET score = score"))
    db.rollback()
    assert _snapshot(engine) == before
