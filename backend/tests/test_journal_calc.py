"""Diário 8.2 (commit 1): cálculo financeiro com Decimal — bruto, custos e líquido."""

from __future__ import annotations

from decimal import Decimal as D

import pytest

from app.backtest.costs import WDO as B_WDO
from app.backtest.costs import WIN as B_WIN
from app.backtest.costs import CostModel
from app.journal import ContractSpec, JournalCosts, JournalInputError, compute_result
from tests.journal_helpers import WDO, WIN

C0 = JournalCosts()


def test_long_win_no_costs() -> None:
    r = compute_result("COMPRA", D(128000), D(128100), 2, WIN, C0)
    assert (r.gross, r.costs_total, r.net, r.gross_points) == (D("40.00"), 0, D("40.00"), D(100))


def test_short_profits_when_price_falls_and_mirrors_long() -> None:
    s = compute_result("VENDA", D(5000), D(4990), 1, WDO, C0)
    assert s.gross == D("100.00") and s.net == D("100.00") and s.gross_points == D(10)
    assert compute_result("VENDA", D(5000), D(5010), 1, WDO, C0).net == D("-100.00")
    assert compute_result("COMPRA", D(5000), D(5010), 1, WDO, C0).net == D("100.00")


def test_loss_is_negative_and_scales_with_contracts() -> None:
    assert compute_result("COMPRA", D(128000), D(127900), 3, WIN, C0).net == D("-60.00")


def test_all_costs_worked_example() -> None:
    c = JournalCosts(fee_per_contract_per_side=D("0.5"), spread_points=D(5), slippage_ticks=D(1))
    r = compute_result("COMPRA", D(128000), D(128100), 2, WIN, c)
    assert r.gross == D("40.00")
    assert r.fees == D("2.00")  # 2 lados × R$0,50 × 2 contratos
    assert r.execution_cost == D("6.00")  # (5 + 2×1×5) pts × R$0,20 × 2
    assert r.costs_total == D("8.00") and r.net == D("32.00")


def test_parts_always_add_up_exactly() -> None:
    c = JournalCosts(fee_per_contract_per_side=D("0.333"), spread_points=D("2.5"), slippage_ticks=D("0.7"))
    for contracts in (1, 3, 7):
        for exit_ in (127990, 128003, 128217):
            r = compute_result("COMPRA", D(128000), D(exit_), contracts, WIN, c)
            assert r.net == r.gross - r.fees - r.execution_cost == r.gross - r.costs_total
            for part in (r.gross, r.fees, r.execution_cost, r.net):
                assert part == part.quantize(D("0.01"))  # sempre em centavos


@pytest.mark.parametrize("direction", ["COMPRA", "VENDA"])
@pytest.mark.parametrize("contracts", [1, 2, 5])
@pytest.mark.parametrize("delta", [-120.0, -5.0, 0.0, 5.0, 75.0])
@pytest.mark.parametrize("which", ["WIN", "WDO"])
def test_parity_with_backtest_cost_model(direction: str, contracts: int, delta: float, which: str) -> None:
    """O líquido do Diário bate com o `backtest.costs.CostModel` (mesma regra de spread, derrapagem e taxas)."""
    bspec, spec, entry = (B_WIN, WIN, 128000.0) if which == "WIN" else (B_WDO, WDO, 5000.0)
    model = CostModel(bspec, fee_per_contract_per_side=0.5, spread_points=2.0, slippage_ticks=1.0)
    side = 1 if direction == "COMPRA" else -1
    expected = model.round_trip_pnl(entry, entry + delta, side, contracts)
    mine = compute_result(direction, D(str(entry)), D(str(entry + delta)), contracts, spec,
                          JournalCosts(D("0.5"), D(2), D(1))).net
    # só arredondamento: o Diário fecha cada parcela em centavos (limite teórico R$ 0,015); o backtest não arredonda.
    # Detalhes, limites provados e equivalência por custo isolado: tests/test_journal_calc_equivalence.py
    assert abs(float(mine) - expected) <= 0.015


def test_r_multiple_needs_planned_stop() -> None:
    r = compute_result("COMPRA", D(128000), D(128100), 1, WIN, C0, planned_stop=D(127950))
    assert r.initial_risk == D("10.00") and r.r_multiple == D("2.00")  # +R$20 / R$10 em risco
    assert compute_result("COMPRA", D(128000), D(127950), 1, WIN, C0, D(127950)).r_multiple == D("-1.00")
    none = compute_result("COMPRA", D(128000), D(128100), 1, WIN, C0)
    assert none.initial_risk is None and none.r_multiple is None


def test_r_multiple_uses_net_result() -> None:
    c = JournalCosts(fee_per_contract_per_side=D(1))
    r = compute_result("COMPRA", D(128000), D(128100), 1, WIN, c, D(127950))
    assert r.net == D("18.00") and r.r_multiple == D("1.80")


def test_is_deterministic_and_serializable() -> None:
    a = compute_result("COMPRA", D(128000), D(128100), 2, WIN, C0, D(127950))
    assert a == compute_result("COMPRA", D(128000), D(128100), 2, WIN, C0, D(127950))
    d = a.to_dict()
    assert d["net"] == "40.00" and d["calc_version"] == "1" and d["r_multiple"] == "2.00"


def test_no_float_artifacts() -> None:
    # 0,1 + 0,2 em float daria 0,30000000000000004; em Decimal fica exato
    r = compute_result("COMPRA", D("100.1"), D("100.3"), 1, ContractSpec("WIN", D(1), D("0.1")), C0)
    assert r.gross == D("0.20") and r.net == D("0.20")


@pytest.mark.parametrize("kw", [
    {"direction": "NEUTRO"}, {"direction": "compra"}, {"entry": D(0)}, {"entry": D(-1)}, {"exit_": D(0)},
    {"entry": "abc"}, {"exit_": float("nan")}, {"exit_": float("inf")}, {"contracts": 0}, {"contracts": -1},
    {"contracts": 1.5}, {"contracts": True},
])
def test_invalid_inputs_rejected(kw: dict) -> None:  # type: ignore[type-arg]
    args = {"direction": "COMPRA", "entry": D(128000), "exit_": D(128100), "contracts": 1} | kw
    with pytest.raises(JournalInputError):
        compute_result(args["direction"], args["entry"], args["exit_"], args["contracts"], WIN, C0)


@pytest.mark.parametrize("kw", [
    {"fee_per_contract_per_side": D(-1)}, {"spread_points": D(-1)}, {"slippage_ticks": D(-1)},
    {"spread_points": "x"}, {"slippage_ticks": float("nan")},
])
def test_invalid_costs_rejected(kw: dict) -> None:  # type: ignore[type-arg]
    with pytest.raises(JournalInputError):
        JournalCosts(**kw)


def test_defaults_embed_no_market_values_and_spec_is_flagged_demo() -> None:
    c = JournalCosts()
    assert (c.fee_per_contract_per_side, c.spread_points, c.slippage_ticks) == (0, 0, 0)
    assert WIN.homologated is False and WIN.snapshot()["status"] == "DEMONSTRACAO_NAO_HOMOLOGADA"
    assert ContractSpec("WIN", D("0.2"), D(5), homologated=True).snapshot()["status"] == "HOMOLOGADA"
    for kw in ({"point_value": 0, "tick": 1}, {"point_value": 1, "tick": 0}, {"point_value": "x", "tick": 1}):
        with pytest.raises(JournalInputError):
            ContractSpec("WIN", **kw)  # type: ignore[arg-type]
