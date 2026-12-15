"""Risk Engine 8.1: dimensionamento determinístico, tick, arredondamento, teto de contratos, compra e venda."""

from __future__ import annotations

from decimal import Decimal as D

import pytest

from app.risk import ContractSpec, OrderPlan, RiskConfigError, RiskInputError, RiskParams, size_position, validate_plan

WIN = ContractSpec("WIN", D("0.20"), D(5))
WDO = ContractSpec("WDO", D(10), D("0.5"))
P = RiskParams()  # demonstração: 10.000 / 1% / teto 5


def plan(sym="WIN", d="COMPRA", entry=128000, stop=127945, targets=(128100,)):  # type: ignore[no-untyped-def]
    return OrderPlan.of(sym, d, entry, stop, targets)


def test_long_sizing_floors_and_reports_risk() -> None:
    s = size_position(plan(), WIN, RiskParams(max_contracts=100))
    # distância 55 pts × R$0,20 = R$11/contrato; orçamento R$100 → piso(100/11) = 9
    assert (s.stop_distance_points, s.risk_per_contract, s.raw_contracts, s.contracts) == (D(55), D("11.00"), 9, 9)
    assert s.risk_budget == D(100) and s.risk_total == D("99.00") and not s.capped
    assert s.reward_risk == (D("1.81"),)  # 100/55 truncado, nunca arredondado para cima


def test_short_sizing_mirrors_long() -> None:
    long = size_position(plan(), WIN, RiskParams(max_contracts=100))
    short = size_position(plan(d="VENDA", entry=128000, stop=128055, targets=(127900,)), WIN, RiskParams(max_contracts=100))
    assert short.contracts == long.contracts and short.risk_per_contract == long.risk_per_contract
    assert short.reward_risk == long.reward_risk


def test_stop_distance_rounds_up_to_tick_never_understates_risk() -> None:
    # distância 52 pts em tick de 5 → 55 (sobe ao próximo múltiplo)
    s = size_position(plan(stop=127948), WIN, RiskParams(max_contracts=100))
    assert s.stop_distance_points == D(55)
    # WDO tick 0,5: 3,2 pts → 3,5
    w = size_position(plan("WDO", entry=5000, stop=4996.8, targets=(5005,)), WDO, RiskParams(max_contracts=100))
    assert w.stop_distance_points == D("3.5") and w.risk_per_contract == D("35.0")
    assert w.contracts == 2  # piso(100/35)


def test_rounding_is_always_down_never_exceeds_budget() -> None:
    for stop in (127999, 127990, 127970, 127950, 127900, 127500):
        s = size_position(plan(stop=stop), WIN, RiskParams(max_contracts=10_000))
        assert s.risk_total <= s.risk_budget
        assert (s.contracts + 1) * s.risk_per_contract > s.risk_budget  # nenhum contrato a mais cabia


def test_max_contracts_cap_is_independent_of_risk_calculation() -> None:
    s = size_position(plan(), WIN, RiskParams(max_contracts=3))
    assert s.raw_contracts == 9 and s.contracts == 3 and s.capped
    assert s.risk_total == D("33.00")  # risco real do que foi autorizado, não do bruto
    big = size_position(plan(stop=127995), WIN, RiskParams(max_contracts=2))  # stop de 5 pts → 100 cabem
    assert big.raw_contracts == 100 and big.contracts == 2


def test_zero_contracts_when_one_contract_exceeds_budget() -> None:
    s = size_position(plan("WDO", entry=5000, stop=4980, targets=(5030,)), WDO, P)  # R$200/contrato > R$100
    assert s.raw_contracts == 0 and s.contracts == 0 and s.risk_total == 0


def test_budget_cap_only_reduces() -> None:
    assert size_position(plan(), WIN, RiskParams(max_contracts=100), budget_cap=D(33)).contracts == 3
    assert size_position(plan(), WIN, RiskParams(max_contracts=100), budget_cap=D(100000)).contracts == 9
    assert size_position(plan(), WIN, RiskParams(max_contracts=100), budget_cap=D(-5)).contracts == 0


def test_configurable_params_change_result() -> None:
    a = size_position(plan(), WIN, RiskParams(capital=D(20000), max_contracts=100))
    assert a.contracts == 18  # capital dobra → orçamento R$200
    b = size_position(plan(), WIN, RiskParams(risk_per_trade_pct=D("0.5"), max_contracts=100))
    assert b.contracts == 4  # orçamento R$50


def test_is_deterministic() -> None:
    assert size_position(plan(), WIN, P) == size_position(plan(), WIN, P)


@pytest.mark.parametrize("kw,code", [
    ({"d": "NEUTRO"}, "DIRECAO_INVALIDA"),
    ({"d": "compra"}, "DIRECAO_INVALIDA"),
    ({"entry": None}, "PLANO_INCOMPLETO"),
    ({"stop": None}, "PLANO_INCOMPLETO"),
    ({"targets": ()}, "PLANO_INCOMPLETO"),
    ({"entry": 0}, "PRECO_INVALIDO"),
    ({"entry": -1, "stop": -5}, "PRECO_INVALIDO"),
    ({"stop": 128000}, "STOP_INCOERENTE"),  # stop == entrada
    ({"stop": 128010}, "STOP_INCOERENTE"),  # compra com stop acima
    ({"d": "VENDA", "stop": 127900, "targets": (127900,)}, "STOP_INCOERENTE"),  # venda com stop abaixo
    ({"targets": (127900,)}, "ALVO_INCOERENTE"),  # compra com alvo abaixo
    ({"targets": (128000,)}, "ALVO_INCOERENTE"),  # alvo == entrada
    ({"targets": (128100, 127000)}, "ALVO_INCOERENTE"),  # um alvo ruim entre bons
    ({"d": "VENDA", "stop": 128055, "targets": (128100,)}, "ALVO_INCOERENTE"),  # venda com alvo acima
    ({"entry": "abc"}, "PLANO_INCOMPLETO"),
    ({"entry": float("nan")}, "PLANO_INCOMPLETO"),
    ({"stop": float("inf")}, "PLANO_INCOMPLETO"),
    ({"targets": (128100, "x")}, "ALVO_INCOERENTE"),
    ({"entry": True}, "PLANO_INCOMPLETO"),  # bool não é preço
])
def test_invalid_plans_are_reported_and_rejected(kw: dict, code: str) -> None:  # type: ignore[type-arg]
    p = plan(**kw)
    assert code in [i.code for i in validate_plan(p)]
    with pytest.raises(RiskInputError):
        size_position(p, WIN, P)


def test_valid_plans_have_no_issues() -> None:
    assert validate_plan(plan()) == []
    assert validate_plan(plan(d="VENDA", stop=128055, targets=(127900, 127800))) == []


def test_symbol_must_match_contract() -> None:
    with pytest.raises(RiskInputError):
        size_position(plan("WIN"), WDO, P)


@pytest.mark.parametrize("kw", [
    {"capital": 0}, {"capital": -1}, {"capital": "x"}, {"risk_per_trade_pct": 0}, {"risk_per_trade_pct": 101},
    {"max_daily_loss_pct": 0}, {"max_drawdown_pct": float("nan")}, {"stop_cooldown_minutes": -1},
    {"stop_cooldown_minutes": 1.5}, {"max_contracts": 0}, {"max_contracts": True}, {"timezone": "Marte/Olimpo"},
])
def test_invalid_params_are_rejected(kw: dict) -> None:  # type: ignore[type-arg]
    with pytest.raises(RiskConfigError):
        RiskParams(**kw)


def test_invalid_contract_spec_rejected() -> None:
    for kw in ({"point_value": 0, "tick": 5}, {"point_value": 1, "tick": 0}, {"point_value": "x", "tick": 1}):
        with pytest.raises(RiskConfigError):
            ContractSpec("WIN", **kw)  # type: ignore[arg-type]
    with pytest.raises(RiskConfigError):
        ContractSpec("", 1, 1)
