"""Risk Engine 8.1: portão pré-operação — bloqueios explícitos, motivos auditáveis, todas as verificações sempre rodam."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

from app.risk import ClosedTrade, ContractSpec, Decision, OrderPlan, RiskParams, evaluate

NOW = datetime(2026, 12, 9, 15, 0, 0, tzinfo=UTC)
WIN = ContractSpec("WIN", D("0.20"), D(5))
WDO = ContractSpec("WDO", D(10), D("0.5"))
P = RiskParams(max_contracts=100)


def good(d: str = "COMPRA") -> OrderPlan:
    return OrderPlan.of("WIN", d, 128000, 127945, (128100,)) if d == "COMPRA" else OrderPlan.of("WIN", d, 128000, 128055, (127900,))


def ev(plan=None, trades=(), params=P, **kw) -> Decision:  # type: ignore[no-untyped-def]
    return evaluate(plan or good(), WIN, params, list(trades), NOW, **kw)


def tr(minutes_ago: float, pnl: float, stop: bool = False) -> ClosedTrade:
    return ClosedTrade(NOW - timedelta(minutes=minutes_ago), D(str(pnl)), stop)


def test_clean_long_and_short_are_allowed_with_sizing() -> None:
    for d in ("COMPRA", "VENDA"):
        r = ev(good(d))
        assert r.allowed and r.blocks == () and r.contracts == 9 and r.sizing is not None
        assert all(c.passed for c in r.checks)


def test_every_check_is_recorded_for_audit() -> None:
    r = ev(regime="TENDENCIA", signal_status="BUY", requested_contracts=3)
    codes = [c.code for c in r.checks]
    assert codes == ["PLANO_VALIDO", "SINAL_NAO_CONFIRMADO", "REGIME_BLOQUEADO", "CIRCUIT_BREAKER_DIARIO",
                     "DRAWDOWN_MAXIMO", "REVENGE_TRADING", "TAMANHO_ZERO", "TAMANHO_EXCEDIDO"]
    assert r.params["capital"] == "10000" and r.evaluated_at == NOW.isoformat()


def test_decision_serializes_to_json_without_loss() -> None:
    d = ev(trades=[tr(5, -50, True)]).to_dict()
    back = json.loads(json.dumps(d))
    assert back["risk_decision"]["blocks"][0]["code"] == "REVENGE_TRADING"
    assert d["risk_decision"]["allowed"] is False and d["risk_decision"]["authorized_contracts"] == 0


def test_blocked_decision_authorizes_zero_contracts_but_keeps_sizing_for_audit() -> None:
    r = ev(trades=[tr(5, -50, True)])
    assert not r.allowed and r.contracts == 0 and r.sizing is not None and r.sizing.contracts == 9


def test_daily_circuit_breaker_blocks_with_detail() -> None:
    r = ev(trades=[tr(60, -300)])
    assert r.codes == ("CIRCUIT_BREAKER_DIARIO",) and r.blocks[0].detail["loss"] == "300"


def test_drawdown_blocks_even_when_new_day() -> None:
    old = [ClosedTrade(NOW - timedelta(days=3), D(-700))]  # perda de dias atrás: só o drawdown enxerga
    assert ev(trades=old).codes == ("DRAWDOWN_MAXIMO",)


def test_revenge_blocks_then_releases_at_boundary() -> None:
    assert "REVENGE_TRADING" in ev(trades=[tr(14.9, -10, True)]).codes
    assert ev(trades=[tr(15, -10, True)]).allowed


def test_regime_blocked_only_when_configured() -> None:
    assert ev(regime="ALTA_VOLATILIDADE").allowed  # padrão: nenhum regime bloqueia
    p = RiskParams(max_contracts=100, blocked_regimes=frozenset({"ALTA_VOLATILIDADE"}))
    assert ev(regime="ALTA_VOLATILIDADE", params=p).codes == ("REGIME_BLOQUEADO",)
    assert ev(regime="TENDENCIA", params=p).allowed
    assert ev(regime=None, params=p).allowed  # não informado: registrado como tal, sem bloqueio


def test_signal_status_only_confirmed_is_operable() -> None:
    for ok in ("BUY", "SELL"):
        assert ev(signal_status=ok).allowed
    for bad in ("WATCHING", "INVALIDATED", "EXPIRED"):
        assert ev(signal_status=bad).codes == ("SINAL_NAO_CONFIRMADO",)
    assert ev(signal_status=None).allowed


def test_invalid_plan_blocks_explicitly_and_other_checks_still_run() -> None:
    bad = OrderPlan.of("WIN", "COMPRA", 128000, 128010, (127000,))  # stop e alvo incoerentes
    r = ev(bad, trades=[tr(5, -10, True)])
    assert set(r.codes) == {"STOP_INCOERENTE", "ALVO_INCOERENTE", "REVENGE_TRADING"}
    assert r.sizing is None and r.contracts == 0
    assert all(b.message and b.detail is not None for b in r.blocks)


def test_incomplete_and_neutral_plans_block() -> None:
    assert "PLANO_INCOMPLETO" in ev(OrderPlan.of("WIN", "COMPRA", None, None, ())).codes
    assert ev(OrderPlan.of("WIN", "NEUTRO", 128000, 128055, (127900,))).codes == ("DIRECAO_INVALIDA",)


def test_symbol_mismatch_blocks() -> None:
    r = evaluate(good(), WDO, P, [], NOW)
    assert "CONTRATO_DIVERGENTE" in r.codes and r.sizing is None


def test_zero_contract_blocks() -> None:
    wdo_plan = OrderPlan.of("WDO", "COMPRA", 5000, 4980, (5030,))  # R$200 por contrato > R$100
    r = evaluate(wdo_plan, WDO, RiskParams(), [], NOW)
    assert r.codes == ("TAMANHO_ZERO",) and r.contracts == 0


def test_requested_contracts_over_limit_blocked_and_within_limit_allowed() -> None:
    assert ev(requested_contracts=9).allowed
    assert ev(requested_contracts=10).codes == ("TAMANHO_EXCEDIDO",)
    assert ev(requested_contracts=0).codes == ("TAMANHO_EXCEDIDO",)
    assert ev(requested_contracts=-2).codes == ("TAMANHO_EXCEDIDO",)
    assert ev(requested_contracts=True).codes == ("TAMANHO_EXCEDIDO",)  # type: ignore[arg-type]


def test_max_contracts_cap_applies_in_gate_independent_of_risk() -> None:
    r = ev(params=RiskParams(max_contracts=2), requested_contracts=3)
    assert r.codes == ("TAMANHO_EXCEDIDO",) and r.sizing is not None and r.sizing.contracts == 2 and r.sizing.capped


def test_remaining_daily_allowance_shrinks_size() -> None:
    r = ev(trades=[tr(60, -245)])  # folga R$55 < orçamento R$100 → 5 contratos (R$11 cada)
    assert r.allowed and r.contracts == 5 and r.sizing is not None and r.sizing.risk_budget == D(55)


def test_multiple_blocks_are_all_reported() -> None:
    r = ev(trades=[tr(60, -700), tr(5, -10, True)], signal_status="WATCHING")
    assert set(r.codes) == {"SINAL_NAO_CONFIRMADO", "CIRCUIT_BREAKER_DIARIO", "DRAWDOWN_MAXIMO", "REVENGE_TRADING"}


def test_decision_is_deterministic() -> None:
    a = ev(trades=[tr(5, -10, True)], regime="TENDENCIA", signal_status="BUY")
    b = ev(trades=[tr(5, -10, True)], regime="TENDENCIA", signal_status="BUY")
    assert a == b


# ---------- revisão final 8.1 ----------
def test_regime_has_four_distinct_states_and_only_blocked_blocks() -> None:
    blocked = RiskParams(max_contracts=100, blocked_regimes=frozenset({"ALTA_VOLATILIDADE"}))

    def state(**kw):  # type: ignore[no-untyped-def]
        r = ev(**kw)
        chk = next(c for c in r.checks if c.code == "REGIME_BLOQUEADO")
        return chk.detail["estado"], chk.detail["lista_configurada"], r.allowed, r.codes

    assert state(regime="ALTA_VOLATILIDADE") == ("SEM_LISTA_DE_BLOQUEIO", False, True, ())  # não configurado
    assert state(regime="TENDENCIA", params=blocked) == ("PERMITIDO", True, True, ())  # configurado e permitido
    assert state(regime="ALTA_VOLATILIDADE", params=blocked) == ("BLOQUEADO", True, False, ("REGIME_BLOQUEADO",))
    assert state(regime=None, params=blocked) == ("NAO_INFORMADO", True, True, ())  # não informado: registrado à parte
    assert state(regime=None)[0] == "NAO_INFORMADO"


def test_max_contracts_is_never_exceeded_across_a_parameter_sweep() -> None:
    entries = (128000, 5000)
    for cap in (1, 2, 3, 5, 9, 50):
        for pct in ("0.1", "1", "10", "100"):
            for capital in (1_000, 10_000, 1_000_000):
                p = RiskParams(capital=D(capital), risk_per_trade_pct=D(pct), max_contracts=cap)
                for stop_dist in (5, 10, 55, 500):
                    plan_win = OrderPlan.of("WIN", "COMPRA", entries[0], entries[0] - stop_dist, (entries[0] + 100,))
                    for spec, pl in ((WIN, plan_win),):
                        d = evaluate(pl, spec, p, [], NOW)
                        assert d.contracts <= cap and (d.sizing is None or d.sizing.contracts <= cap)
                        assert d.sizing is not None and d.sizing.risk_total <= d.sizing.risk_budget
                        # solicitar acima do teto sempre bloqueia
                        assert "TAMANHO_EXCEDIDO" in evaluate(pl, spec, p, [], NOW, requested_contracts=cap + 1).codes


def test_decision_separates_calculated_plan_risk_decision_and_execution() -> None:
    ok = ev(good(), regime="TENDENCIA", signal_status="BUY").to_dict()
    assert set(ok) == {"calculated_plan", "risk_decision", "execution", "contract", "checks", "params", "evaluated_at"}
    assert ok["risk_decision"]["status"] == "PERMITIDA" and ok["risk_decision"]["authorized_contracts"] == 9
    assert ok["execution"] == {"executed": False, "orders_sent": 0,
                               "note": "O Risk Engine apenas permite ou bloqueia; não executa nem envia ordens."}
    # bloqueada: o plano calculado continua visível, mas nada é autorizado
    bl = ev(good(), trades=[tr(5, -10, True)])
    d = bl.to_dict()
    assert d["calculated_plan"]["contracts"] == 9 and d["risk_decision"]["authorized_contracts"] == 0
    assert d["risk_decision"]["status"] == "BLOQUEADA" and d["execution"]["executed"] is False
    assert bl.status == "BLOQUEADA" and bl.executed is False and ok["calculated_plan"] != ok["risk_decision"]
    # plano inválido: não há plano calculado
    assert ev(OrderPlan.of("WIN", "NEUTRO", 1, 2, ())).to_dict()["calculated_plan"] is None


def test_decision_has_no_execution_capability() -> None:
    d = ev()
    assert d.executed is False
    for attr in ("execute", "send_order", "place_order", "submit"):
        assert not hasattr(d, attr)


def test_contract_spec_is_reported_as_demo_not_homologated_by_default() -> None:
    assert WIN.homologated is False and WIN.snapshot()["status"] == "DEMONSTRACAO_NAO_HOMOLOGADA"
    c = ev().to_dict()["contract"]
    assert c["homologated"] == "false" and c["status"] == "DEMONSTRACAO_NAO_HOMOLOGADA" and c["symbol"] == "WIN"
    official = ContractSpec("WIN", D("0.20"), D(5), homologated=True)  # só com conferência oficial explícita
    assert official.snapshot()["status"] == "HOMOLOGADA"
