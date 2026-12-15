"""Diário 8.2 (commit 1): estatísticas com amostra calculada à mão e casos extremos."""

from __future__ import annotations

from decimal import Decimal as D

from app.journal import Event, compute_stats, project
from app.journal.stats import BY_DIRECTION, BY_EXIT_REASON, BY_STRATEGY, BY_SYMBOL, DISCLAIMER, breakdown, select
from tests.journal_helpers import BASE, at, header, net_trade, opened, reg, trade

# líquidos (R$) em ordem de saída: +100, +50, −40, −30, 0, +20
NETS = [100, 50, -40, -30, 0, 20]


def sample():  # type: ignore[no-untyped-def]
    return [net_trade(f"DIA-WIN-{i:05d}", n, t_exit=10 * (i + 1)) for i, n in enumerate(NETS, 1)]


def test_hand_computed_statistics() -> None:
    s = compute_stats(sample())
    assert (s.n, s.wins, s.losses, s.breakeven) == (6, 3, 2, 1)
    assert s.hit_rate == D("0.5000")
    assert s.avg_win == D("56.67") and s.avg_loss == D("35.00")  # (100+50+20)/3 · (40+30)/2
    assert s.payoff == D("1.62") and s.profit_factor == D("2.43")  # 56,67/35 · 170/70
    assert s.expectancy == D("16.67") and s.net_total == D(100) and s.gross_total == D(100) and s.costs_total == 0
    assert s.max_drawdown == D(70)  # curva 100,150,110,80,80,100: pico 150 → vale 80
    assert s.max_consecutive_losses == 2
    assert s.distribution == {"min": D("-40.00"), "p25": D("-22.50"), "median": D("10.00"), "p75": D("42.50"),
                              "max": D("100.00")}
    assert s.small_sample is True and s.min_sample == 30 and s.disclaimer == DISCLAIMER


def test_empty_sample_is_safe() -> None:
    s = compute_stats([])
    assert s.n == 0 and s.hit_rate is None and s.expectancy is None and s.payoff is None
    assert s.profit_factor is None and s.distribution is None and s.max_drawdown == 0 and s.net_total == 0
    assert s.small_sample is True


def test_all_wins_has_no_profit_factor_or_avg_loss() -> None:
    s = compute_stats([net_trade("A", 10, 10), net_trade("B", 20, 20)])
    assert s.profit_factor is None and s.avg_loss is None and s.payoff is None and s.hit_rate == D("1.0000")
    assert s.max_drawdown == 0 and s.max_consecutive_losses == 0


def test_all_losses() -> None:
    s = compute_stats([net_trade("A", -10, 10), net_trade("B", -20, 20), net_trade("C", -5, 30)])
    assert s.hit_rate == D("0.0000") and s.avg_win is None and s.payoff is None
    assert s.profit_factor == D("0.00") and s.max_consecutive_losses == 3 and s.max_drawdown == D(35)


def test_single_trade_distribution() -> None:
    s = compute_stats([net_trade("A", 40, 10)])
    assert s.distribution == {k: D("40.00") for k in ("min", "p25", "median", "p75", "max")}


def test_streak_resets_on_win_and_breakeven() -> None:
    nets = [-1, -1, 5, -1, -1, -1, 0, -1]
    s = compute_stats([net_trade(f"T{i}", n, 10 * (i + 1)) for i, n in enumerate(nets)])
    assert s.max_consecutive_losses == 3


def test_order_is_by_exit_time_not_input_order() -> None:
    a = compute_stats(sample())
    b = compute_stats(list(reversed(sample())))
    assert a == b


def test_small_sample_flag_and_custom_minimum() -> None:
    assert compute_stats(sample(), min_sample=6).small_sample is False
    assert compute_stats(sample(), min_sample=7).small_sample is True
    many = [net_trade(f"M{i}", 1, 10 + i) for i in range(30)]
    assert compute_stats(many).small_sample is False


def test_costs_flow_into_net_and_totals() -> None:
    from app.journal import JournalCosts

    t = trade(entry=128000, exit_=128100, contracts=2, costs=JournalCosts(D("0.5"), D(5), D(1)))
    s = compute_stats([t])
    assert (s.gross_total, s.costs_total, s.net_total) == (D("40.00"), D("8.00"), D("32.00"))


def test_r_multiple_average_only_over_trades_with_stop() -> None:
    a = trade("A", entry=128000, exit_=128100, stop=D(127950))  # +2,00 R
    b = trade("B", entry=128000, exit_=127975, stop=D(127950), t_exit=20)  # −0,50 R
    c = trade("C", entry=128000, exit_=128100, t_exit=30)  # sem stop: fora do R médio
    s = compute_stats([a, b, c])
    assert s.r_count == 2 and s.avg_r == D("0.75")


def test_annulled_cancelled_open_planned_are_outside_pnl_but_counted() -> None:
    H = lambda n: header(f"DIA-WIN-{n:05d}")
    annulled = project(H(10), [reg(), opened(128000, at(0)), Event("CANCELADA", at(2), reason="duplicada", id=3)])
    cancelled = project(H(11), [reg(), Event("CANCELADA", at(1), reason="não entrei", id=2)])
    aberta = project(H(12), [reg(), opened(128000, at(0))])
    planned = project(H(13), [reg()])
    s = compute_stats([*sample(), annulled, cancelled, aberta, planned])
    assert s.n == 6 and s.net_total == D(100)  # nada disso toca o P&L
    assert (s.annulled, s.cancelled, s.open, s.planned) == (1, 1, 1, 1)


def test_corrected_count_and_corrected_value_used() -> None:
    h = header("DIA-WIN-00001")
    corr = project(h, [reg(), opened(128000, at(0)), Event("ENCERRADA", at(5), {"exit_price": D(128100),
                      "exit_reason": "MANUAL"}, id=3), Event("CORRIGIDA", at(6), {"exit_price": D(128050)}, id=4,
                                                            corrects=3, reason="preço certo")])
    s = compute_stats([corr, net_trade("B", 20, 30)])
    assert s.corrected == 1 and s.net_total == D(30)  # 10 (corrigido) + 20


def test_select_filters_by_period_symbol_direction_reason_strategy() -> None:
    vs = [
        trade("A", exit_=128100, t_exit=10, reason="ALVO", strategy_label="breakout"),
        trade("B", exit_=127900, t_exit=70, reason="STOP", strategy_label="reversao"),
        trade("DIA-WDO-1", symbol="WDO", direction="VENDA", entry=5000, exit_=4990, t_exit=130, reason="ALVO"),
    ]
    assert [v.header.public_id for v in select(vs, symbol="WDO")] == ["DIA-WDO-1"]
    assert [v.header.public_id for v in select(vs, direction="COMPRA")] == ["A", "B"]
    assert [v.header.public_id for v in select(vs, exit_reason="STOP")] == ["B"]
    assert [v.header.public_id for v in select(vs, strategy="breakout")] == ["A"]
    # período [início, fim): fim exclusivo pelo horário de saída
    assert [v.header.public_id for v in select(vs, start=at(10), end=at(70))] == ["A"]
    assert [v.header.public_id for v in select(vs, start=at(10), end=at(70.01))] == ["A", "B"]
    assert len(select(vs)) == 3


def test_breakdowns() -> None:
    vs = [trade("A", exit_=128100, t_exit=10, reason="ALVO"), trade("B", exit_=127900, t_exit=20, reason="STOP"),
          trade("DIA-WDO-1", symbol="WDO", direction="VENDA", entry=5000, exit_=4990, t_exit=30, reason="ALVO",
                strategy_label="x")]
    by_sym = breakdown(vs, BY_SYMBOL)
    assert set(by_sym) == {"WDO", "WIN"} and by_sym["WIN"].n == 2 and by_sym["WDO"].net_total == D(100)
    assert breakdown(vs, BY_DIRECTION)["VENDA"].n == 1
    assert breakdown(vs, BY_EXIT_REASON)["ALVO"].n == 2
    assert set(breakdown(vs, BY_STRATEGY)) == {"SEM_VALOR", "x"}


def test_to_dict_is_json_friendly() -> None:
    import json

    d = compute_stats(sample()).to_dict()
    assert json.loads(json.dumps(d))["net_total"] == "100.00" and d["distribution"]["median"] == "10.00"


def test_language_is_observational_not_predictive() -> None:
    low = DISCLAIMER.lower()
    assert "não são probabilidade de lucro" in low and "observadas" in low
    assert BASE.tzinfo is not None
