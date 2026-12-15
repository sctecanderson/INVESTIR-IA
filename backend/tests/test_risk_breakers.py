"""Risk Engine 8.1: circuit breaker diário, drawdown e revenge trading (inclui fronteiras temporais)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest

from app.risk import ClosedTrade, RiskInputError, RiskParams, daily_loss_status, drawdown_status, revenge_status

NOW = datetime(2026, 12, 9, 15, 0, 0, tzinfo=UTC)  # 12:00 em São Paulo (UTC−3)
P = RiskParams()  # capital 10.000: perda diária 300 · drawdown 600 · pós-stop 15 min


def t(minutes_ago: float, pnl: float, stop: bool = False, base: datetime = NOW) -> ClosedTrade:
    return ClosedTrade(base - timedelta(minutes=minutes_ago), D(str(pnl)), stop)


# ---------- circuit breaker diário ----------
def test_daily_loss_boundaries_inclusive() -> None:
    assert not daily_loss_status([t(60, -299.99)], NOW, P).tripped
    assert daily_loss_status([t(60, -300)], NOW, P).tripped  # exatamente no limite aciona
    assert daily_loss_status([t(60, -300.01)], NOW, P).tripped


def test_daily_loss_sums_trades_and_gains_offset_losses() -> None:
    assert daily_loss_status([t(90, -200), t(60, -100)], NOW, P).tripped
    assert not daily_loss_status([t(90, -200), t(60, -100), t(30, +50)], NOW, P).tripped
    st = daily_loss_status([t(90, -200), t(30, 50)], NOW, P)
    assert st.detail["loss"] == "150" and st.detail["remaining"] == "150"


def test_daily_profit_never_trips_and_remaining_capped_at_limit() -> None:
    st = daily_loss_status([t(30, 500)], NOW, P)
    assert not st.tripped and st.detail["loss"] == "0" and st.detail["remaining"] == "300"


def test_daily_window_uses_local_trading_day_boundary() -> None:
    # 2026-12-10 03:00Z = 00:00 local; um trade às 02:59:59Z ainda é do dia 9 local
    midnight = datetime(2026, 12, 10, 3, 0, 0, tzinfo=UTC)
    prev = ClosedTrade(midnight - timedelta(seconds=1), D(-500))
    assert not daily_loss_status([prev], midnight, P).tripped  # perda de ontem não conta hoje
    same = ClosedTrade(midnight, D(-500))
    assert daily_loss_status([same], midnight, P).tripped  # exatamente 00:00 local já é hoje
    assert daily_loss_status([prev], midnight - timedelta(seconds=1), P).tripped  # um segundo antes ainda é o dia 9


def test_daily_timezone_is_configurable() -> None:
    now = datetime(2026, 12, 10, 1, 0, 0, tzinfo=UTC)  # 22:00 do dia 9 em SP; já é dia 10 em UTC
    tr = ClosedTrade(datetime(2026, 12, 9, 23, 0, 0, tzinfo=UTC), D(-500))  # 20:00 do dia 9 em SP
    assert daily_loss_status([tr], now, P).tripped  # mesmo dia local (SP)
    assert not daily_loss_status([tr], now, RiskParams(timezone="UTC")).tripped  # dias diferentes em UTC


def test_daily_limit_follows_params() -> None:
    p = RiskParams(capital=D(20000), max_daily_loss_pct=D("1.5"))  # limite 300
    assert daily_loss_status([t(10, -300)], NOW, p).tripped and not daily_loss_status([t(10, -299)], NOW, p).tripped


# ---------- drawdown ----------
def test_drawdown_peak_to_trough_and_boundary() -> None:
    # curva: +400, +100 (pico 500... ) → ordem importa
    tr = [t(300, 400), t(200, 200), t(100, -599.99)]  # pico 600, vale 0,01 → drawdown 599,99
    assert not drawdown_status(tr, NOW, P).tripped
    tr2 = [t(300, 400), t(200, 200), t(100, -600)]  # drawdown exatamente 600
    st = drawdown_status(tr2, NOW, P)
    assert st.tripped and st.detail["drawdown"] == "600" and st.detail["peak"] == "600"


def test_drawdown_from_start_when_no_gains_and_recovery_does_not_erase_worst() -> None:
    assert drawdown_status([t(50, -600)], NOW, P).tripped  # pico inicial = 0
    # caiu 650 e recuperou tudo: o pior drawdown continua registrado
    st = drawdown_status([t(300, -650), t(200, +700)], NOW, P)
    assert st.tripped and st.detail["drawdown"] == "650"


def test_drawdown_sorts_by_time_and_ignores_input_order() -> None:
    a = [t(100, -400), t(300, 500), t(200, -300)]
    b = sorted(a, key=lambda x: x.closed_at)
    assert drawdown_status(a, NOW, P) == drawdown_status(b, NOW, P)


def test_drawdown_limit_follows_params_and_empty_history() -> None:
    assert not drawdown_status([], NOW, P).tripped
    assert drawdown_status([t(10, -100)], NOW, RiskParams(max_drawdown_pct=D(1))).tripped  # limite R$100


# ---------- revenge trading ----------
def test_revenge_window_boundaries() -> None:
    stop_at = NOW - timedelta(minutes=14, seconds=59)
    assert revenge_status([ClosedTrade(stop_at, D(-50), True)], NOW, P).tripped  # 1 s antes do fim
    exact = NOW - timedelta(minutes=15)
    assert not revenge_status([ClosedTrade(exact, D(-50), True)], NOW, P).tripped  # exatamente 15 min: liberado
    after = NOW - timedelta(minutes=15, seconds=1)
    assert not revenge_status([ClosedTrade(after, D(-50), True)], NOW, P).tripped
    just = revenge_status([ClosedTrade(NOW, D(-50), True)], NOW, P)  # acabou de sair no stop
    assert just.tripped and just.detail["remaining_seconds"] == 900


def test_revenge_remaining_seconds_and_last_stop_wins() -> None:
    tr = [t(60, -10, True), t(5, -10, True), t(1, +20, False)]  # o ganho posterior não libera
    st = revenge_status(tr, NOW, P)
    assert st.tripped and st.detail["remaining_seconds"] == 600  # 15 min − 5 min
    assert st.detail["last_stop_at"] == (NOW - timedelta(minutes=5)).isoformat()


def test_revenge_ignores_non_stop_losses() -> None:
    assert not revenge_status([t(1, -200, False)], NOW, P).tripped  # perda sem ser stop não aciona
    assert not revenge_status([], NOW, P).tripped


def test_revenge_window_is_configurable_and_zero_disables() -> None:
    tr = [t(20, -10, True)]
    assert not revenge_status(tr, NOW, P).tripped
    assert revenge_status(tr, NOW, RiskParams(stop_cooldown_minutes=30)).tripped
    assert not revenge_status([t(0, -10, True)], NOW, RiskParams(stop_cooldown_minutes=0)).tripped


def test_revenge_crosses_midnight() -> None:
    now = datetime(2026, 12, 10, 3, 5, 0, tzinfo=UTC)  # 00:05 local
    prev_day_stop = ClosedTrade(datetime(2026, 12, 10, 2, 55, 0, tzinfo=UTC), D(-10), True)  # 23:55 local, 10 min antes
    assert revenge_status([prev_day_stop], now, P).tripped  # janela vale mesmo virando o dia


# ---------- entradas inválidas ----------
def test_invalid_trade_and_clock_inputs() -> None:
    with pytest.raises(RiskInputError):
        ClosedTrade(datetime(2026, 12, 9, 12, 0, 0), D(1))  # sem fuso
    with pytest.raises(RiskInputError):
        ClosedTrade(NOW, "x")  # type: ignore[arg-type]
    with pytest.raises(RiskInputError):
        ClosedTrade(NOW, float("nan"))  # type: ignore[arg-type]
    for fn in (daily_loss_status, drawdown_status, revenge_status):
        with pytest.raises(RiskInputError):
            fn([], datetime(2026, 12, 9, 12, 0, 0), P)  # now sem fuso
        with pytest.raises(RiskInputError):
            fn([ClosedTrade(NOW + timedelta(seconds=1), D(-1), True)], NOW, P)  # operação no futuro
