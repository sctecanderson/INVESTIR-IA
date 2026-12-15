"""Diário 8.2: equivalência financeira entre `journal.calc` (Decimal, centavos) e `backtest.costs` (float).

Regra de ouro: as DUAS implementações usam a MESMA regra (verificada abaixo por custo isolado e contra uma referência
Decimal exata). A única diferença é de ARREDONDAMENTO: o backtest nunca arredonda (float de ponta a ponta) e o Diário
arredonda cada parcela a centavos (bruto, taxas, execução) antes de somar, para que as parcelas fechem exatamente.

Limites (provados e testados):
  - backtest(float) × exato(Decimal):   ≤ 1e-9      (ruído de ponto flutuante; observado ≈ 7e-11)
  - Diário(centavos) × exato(Decimal):  ≤ R$ 0,015  (3 parcelas × meio centavo; observado ≤ R$ 0,008 em 200 mil casos)
  - com preços alinhados ao tick e custos em centavos (parcelas já inteiras em centavos): diferença = 0
"""

from __future__ import annotations

import ast
import random
from decimal import ROUND_HALF_EVEN
from decimal import Decimal as D
from pathlib import Path

import pytest

from app.backtest.costs import WDO as B_WDO
from app.backtest.costs import WIN as B_WIN
from app.backtest.costs import CostModel
from app.journal import JournalCosts, compute_result
from app.journal.numbers import to_decimal
from tests.journal_helpers import WDO, WIN

CENT = D("0.01")
FLOAT_TOL = D("1e-9")
MAX_ROUNDING = D("0.015")  # 3 parcelas × 0,005
SPECS = {"WIN": (B_WIN, WIN, D(128000)), "WDO": (B_WDO, WDO, D(5000))}


def exact(direction: str, entry: D, exit_: D, n: int, spec, fee: D, spr: D, slip: D):  # type: ignore[no-untyped-def]
    """Referência EXATA em Decimal, derivada da regra do backtest (preço efetivo contra o operador em cada execução)."""
    side = 1 if direction == "COMPRA" else -1
    adverse = spr / 2 + slip * spec.tick  # por execução
    fill_in, fill_out = entry + side * adverse, exit_ - side * adverse
    net = (fill_out - fill_in) * side * spec.point_value * n - 2 * fee * n
    gross = (exit_ - entry) * side * spec.point_value * n
    fees = 2 * fee * n
    return gross, fees, gross - fees - net, net  # bruto, taxas, execução (= resto), líquido


def backtest(which: str, direction: str, entry: D, exit_: D, n: int, fee: D, spr: D, slip: D) -> D:
    side = 1 if direction == "COMPRA" else -1
    m = CostModel(SPECS[which][0], float(fee), float(spr), float(slip))
    return D(repr(m.round_trip_pnl(float(entry), float(exit_), side, n)))  # repr: sem somar erro de conversão


def grid():  # type: ignore[no-untyped-def]
    costs = ((D("0.5"), D(2), D(1)), (D("0.333"), D("2.5"), D("0.7")), (D("0.37"), D(3), D("1.3")), (D(0), D(0), D(0)))
    for which in SPECS:
        for direction in ("COMPRA", "VENDA"):
            for n in (1, 2, 3, 5, 7, 10):
                for delta in (D(-120), D(-5), D(0), D(5), D(75), D("0.5"), D("3.5"), D("17.5")):
                    for fee, spr, slip in costs:
                        yield which, direction, n, delta, fee, spr, slip


def test_backtest_float_error_is_pure_floating_point_noise() -> None:
    worst = D(0)
    for which, direction, n, delta, fee, spr, slip in grid():
        _, spec, e0 = SPECS[which]
        ex = exact(direction, e0, e0 + delta, n, spec, fee, spr, slip)[3]
        worst = max(worst, abs(backtest(which, direction, e0, e0 + delta, n, fee, spr, slip) - ex))
    assert worst <= FLOAT_TOL  # observado ≈ 7e-11: não há diferença de regra, só ponto flutuante


def test_journal_components_are_the_exact_components_rounded_to_cents() -> None:
    for which, direction, n, delta, fee, spr, slip in grid():
        _, spec, e0 = SPECS[which]
        g, f, x, _ = exact(direction, e0, e0 + delta, n, spec, fee, spr, slip)
        r = compute_result(direction, e0, e0 + delta, n, spec, JournalCosts(fee, spr, slip))
        assert (r.gross, r.fees, r.execution_cost) == tuple(v.quantize(CENT, ROUND_HALF_EVEN) for v in (g, f, x))
        assert r.net == r.gross - r.fees - r.execution_cost  # as parcelas fecham exatamente


def test_journal_vs_exact_is_bounded_by_three_half_cents_on_the_grid() -> None:
    worst = D(0)
    for which, direction, n, delta, fee, spr, slip in grid():
        _, spec, e0 = SPECS[which]
        ex = exact(direction, e0, e0 + delta, n, spec, fee, spr, slip)[3]
        r = compute_result(direction, e0, e0 + delta, n, spec, JournalCosts(fee, spr, slip))
        worst = max(worst, abs(r.net - ex))
    assert worst <= MAX_ROUNDING


def test_journal_vs_exact_bound_holds_with_cents_in_prices_seeded_random() -> None:
    """Preços com centésimos e custos com 3 casas: o pior caso sorteado (semente fixa) respeita o limite teórico."""
    rng = random.Random(1)
    worst = D(0)
    for _ in range(20_000):
        entry = D(128000) + D(rng.randint(-2000, 2000)) / 100
        ex = entry + D(rng.randint(-5000, 5000)) / 100
        n = rng.randint(1, 10)
        fee, spr, slip = D(rng.randint(0, 2000)) / 1000, D(rng.randint(0, 100)) / 10, D(rng.randint(0, 30)) / 10
        net_exact = exact("COMPRA", entry, ex, n, WIN, fee, spr, slip)[3]
        net = compute_result("COMPRA", entry, ex, n, WIN, JournalCosts(fee, spr, slip)).net
        worst = max(worst, abs(net - net_exact))
    assert worst <= MAX_ROUNDING
    assert worst > D("0.005")  # o desvio acima de meio centavo EXISTE e está documentado (≈ 0,008 em 200 mil casos)


def test_when_parts_are_whole_cents_journal_equals_backtest() -> None:
    """Preços alinhados ao tick e custos em centavos: nenhuma parcela precisa arredondar → diferença nula."""
    for which, (bs, spec, e0) in SPECS.items():
        for direction in ("COMPRA", "VENDA"):
            for n in (1, 2, 3, 5, 10):
                for ticks in (-20, -3, 0, 1, 4, 15):
                    ex = e0 + spec.tick * ticks
                    fee, spr, slip = D("0.5"), D(2), D(1)
                    r = compute_result(direction, e0, ex, n, spec, JournalCosts(fee, spr, slip))
                    g, f, x, _net = exact(direction, e0, ex, n, spec, fee, spr, slip)
                    if (g, f, x) == tuple(v.quantize(CENT) for v in (g, f, x)):  # parcelas já em centavos
                        assert abs(r.net - backtest(which, direction, e0, ex, n, fee, spr, slip)) <= FLOAT_TOL


@pytest.mark.parametrize(("which", "isolated"), [
    ("WIN", {"fee": D("0.5")}), ("WIN", {"spr": D(6)}), ("WIN", {"slip": D(2)}),
    ("WDO", {"fee": D("0.8")}), ("WDO", {"spr": D("1.5")}), ("WDO", {"slip": D(3)}),
])
@pytest.mark.parametrize("direction", ["COMPRA", "VENDA"])
@pytest.mark.parametrize("n", [1, 4])
def test_same_rule_for_each_cost_taken_alone(which: str, isolated: dict, direction: str, n: int) -> None:  # type: ignore[type-arg]
    """Taxa, spread e derrapagem, um de cada vez: o custo que o backtest embute no preço = a parcela do Diário."""
    _, spec, e0 = SPECS[which]
    fee, spr, slip = isolated.get("fee", D(0)), isolated.get("spr", D(0)), isolated.get("slip", D(0))
    ex = e0 + spec.tick * 10
    free = backtest(which, direction, e0, ex, n, D(0), D(0), D(0))  # sem custos
    with_cost = backtest(which, direction, e0, ex, n, fee, spr, slip)
    implied = free - with_cost  # custo total (R$) que o backtest aplicou
    r = compute_result(direction, e0, ex, n, spec, JournalCosts(fee, spr, slip))
    assert abs(implied - r.costs_total) <= FLOAT_TOL
    assert abs(free - r.gross) <= FLOAT_TOL  # sem custos, bruto == líquido do backtest
    if fee:
        assert r.execution_cost == 0 and r.fees == r.costs_total
    else:
        assert r.fees == 0 and r.execution_cost == r.costs_total


def test_spread_is_split_half_per_side_and_slippage_is_paid_on_both_sides() -> None:
    """Spread 4 pts: 2 pts por lado (total 4). Derrapagem 1 tick: 1 tick por execução (total 2 ticks)."""
    spr_only = compute_result("COMPRA", D(128000), D(128000), 1, WIN, JournalCosts(spread_points=D(4)))
    assert spr_only.execution_cost == D("0.80")  # 4 pts × R$0,20
    slip_only = compute_result("COMPRA", D(128000), D(128000), 1, WIN, JournalCosts(slippage_ticks=D(1)))
    assert slip_only.execution_cost == D("2.00")  # 2 execuções × 1 tick (5 pts) × R$0,20


def test_costs_always_work_against_the_operator_in_both_directions() -> None:
    c = JournalCosts(D("0.5"), D(2), D(1))
    for direction in ("COMPRA", "VENDA"):
        flat = compute_result(direction, D(128000), D(128000), 1, WIN, c)  # entrada = saída
        assert flat.gross == 0 and flat.net < 0


def test_float_inputs_are_taken_by_their_shortest_repr_not_binary_expansion() -> None:
    assert to_decimal(0.1) == D("0.1") and to_decimal(128000.37) == D("128000.37")
    assert to_decimal(0.1) != D.from_float(0.1)  # a expansão binária seria 0,1000000000000000055...; o Diário não usa essa conversão
    a = compute_result("COMPRA", to_decimal(128000.1), to_decimal(128000.3), 1, WIN, JournalCosts())  # type: ignore[arg-type]
    assert a.gross == D("0.04")


def test_journal_calc_never_converts_to_float() -> None:
    """Nenhuma chamada float(...) nem literal float no pacote do Diário (Decimal de ponta a ponta)."""
    for f in Path(__file__).resolve().parents[1].joinpath("app", "journal").rglob("*.py"):
        for node in ast.walk(ast.parse(f.read_text())):
            assert not (isinstance(node, ast.Name) and node.id == "float" and isinstance(node.ctx, ast.Load)), f.name
            assert not (isinstance(node, ast.Constant) and isinstance(node.value, float)), f.name


def test_backtest_remains_float_by_design() -> None:
    """Documenta a diferença estrutural: o backtest é float (simulação); o Diário é Decimal (contabilidade)."""
    m = CostModel(B_WIN, 0.5, 2.0, 1.0)
    assert isinstance(m.round_trip_pnl(128000.0, 128100.0, 1, 2), float)
    assert isinstance(compute_result("COMPRA", D(128000), D(128100), 2, WIN, JournalCosts()).net, D)
