"""Diário 8.2 (commit 1): ponte somente-leitura Diário → Risk Engine (`ClosedTrade`)."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal as D

from app.journal import Event, project
from app.risk import ClosedTrade, RiskParams, daily_loss_status, drawdown_status, revenge_status
from app.services.journal_risk import to_closed_trades
from tests.journal_helpers import BASE, at, header, net_trade, opened, reg, trade


def test_only_closed_trades_become_closed_trades() -> None:
    closed = trade("C", entry=128000, exit_=127950, reason="STOP", t_exit=10)
    annulled = project(header("N"), [reg(), opened(128000, at(0)), Event("CANCELADA", at(2), reason="x", id=3)])
    cancelled = project(header("X"), [reg(), Event("CANCELADA", at(1), reason="x", id=2)])
    open_ = project(header("O"), [reg(), opened(128000, at(0))])
    planned = project(header("P"), [reg()])
    out = to_closed_trades([closed, annulled, cancelled, open_, planned])
    assert len(out) == 1 and isinstance(out[0], ClosedTrade)
    assert out[0].pnl == D("-10.00") and out[0].closed_at == at(10) and out[0].stopped_out is True


def test_stopped_out_only_for_stop_reason() -> None:
    vs = [trade(f"T{i}", reason=r, t_exit=10 * (i + 1)) for i, r in enumerate(("ALVO", "STOP", "MANUAL", "EXPIRACAO"))]
    assert [c.stopped_out for c in to_closed_trades(vs)] == [False, True, False, False]


def test_uses_net_result_after_costs_and_corrections() -> None:
    from app.journal import JournalCosts

    t = trade(entry=128000, exit_=128100, contracts=2, costs=JournalCosts(D("0.5"), D(5), D(1)))
    assert to_closed_trades([t])[0].pnl == D("32.00")
    corr = project(header("K"), [reg(), opened(128000, at(0)),
                                 Event("ENCERRADA", at(5), {"exit_price": D(128100), "exit_reason": "MANUAL"}, id=3),
                                 Event("CORRIGIDA", at(6), {"exit_price": D(128050)}, id=4, corrects=3, reason="x")])
    assert to_closed_trades([corr])[0].pnl == D("10.00")


def test_ordered_by_exit_time_and_until_filter() -> None:
    a, b = net_trade("A", 10, t_exit=30), net_trade("B", -5, t_exit=10)
    assert [c.pnl for c in to_closed_trades([a, b])] == [D("-5.00"), D("10.00")]
    assert [c.pnl for c in to_closed_trades([a, b], until=at(20))] == [D("-5.00")]  # saída futura descartada


def test_feeds_the_risk_engine_breakers_unchanged() -> None:
    p = RiskParams()  # perda diária 300 · drawdown 600 · pós-stop 15 min
    vs = [net_trade("A", -200, t_exit=10), trade("S", entry=128000, exit_=127500, reason="STOP", t_entry=15, t_exit=20)]
    now = BASE + timedelta(minutes=25)  # S perdeu R$100 (500 pts × 0,20) no stop
    cts = to_closed_trades(vs, until=now)
    assert daily_loss_status(cts, now, p).tripped  # −200 −100 = −300: no limite
    assert revenge_status(cts, now, p).tripped  # stop há 5 min
    assert revenge_status(cts, BASE + timedelta(minutes=35), p).tripped is False  # exatamente 15 min depois: liberado
    assert not drawdown_status(cts, now, p).tripped


def test_conversion_is_pure_and_does_not_mutate_views() -> None:
    vs = [net_trade("A", 10, t_exit=10)]
    before = [v for v in vs]
    to_closed_trades(vs)
    assert vs == before
