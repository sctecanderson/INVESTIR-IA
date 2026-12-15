"""Circuit breaker diário, controle de drawdown e bloqueio pós-stop (revenge trading). Tudo puro e determinístico."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from app.risk.errors import RiskInputError
from app.risk.params import RiskParams, to_decimal

ZERO = Decimal(0)


@dataclass(frozen=True)
class ClosedTrade:
    """Operação encerrada (simulada), informada por quem chama. `stopped_out`: terminou no stop."""

    closed_at: datetime
    pnl: Decimal  # R$ (negativo = prejuízo)
    stopped_out: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.closed_at, datetime) or self.closed_at.tzinfo is None:
            raise RiskInputError("closed_at deve ser datetime com fuso horário")
        pnl = to_decimal(self.pnl)
        if pnl is None:
            raise RiskInputError(f"pnl deve ser um número finito (recebido: {self.pnl!r})")
        object.__setattr__(self, "pnl", pnl)


@dataclass(frozen=True)
class BreakerStatus:
    tripped: bool
    detail: dict[str, Any]


def _check_now(now: datetime, trades: list[ClosedTrade]) -> None:
    if not isinstance(now, datetime) or now.tzinfo is None:
        raise RiskInputError("now deve ser datetime com fuso horário")
    future = [t for t in trades if t.closed_at > now]
    if future:
        raise RiskInputError(f"{len(future)} operação(ões) encerrada(s) depois de 'now' (relógio inconsistente)")


def _day(dt: datetime, tz: str) -> date:
    return dt.astimezone(ZoneInfo(tz)).date()


def daily_loss_status(trades: list[ClosedTrade], now: datetime, params: RiskParams) -> BreakerStatus:
    """Perda do dia (fuso do parâmetro) = −soma do P&L das operações encerradas hoje, se negativa.

    Aciona quando perda >= limite (fronteira inclusiva). `remaining` é a folga até o limite.
    """
    _check_now(now, trades)
    today = _day(now, params.timezone)
    pnl = sum((t.pnl for t in trades if _day(t.closed_at, params.timezone) == today), ZERO)
    loss = max(-pnl, ZERO)
    limit = params.daily_loss_limit
    return BreakerStatus(loss >= limit, {
        "day": today.isoformat(), "pnl_day": str(pnl), "loss": str(loss), "limit": str(limit),
        "remaining": str(max(limit - loss, ZERO)),
    })


def drawdown_status(trades: list[ClosedTrade], now: datetime, params: RiskParams) -> BreakerStatus:
    """Drawdown = maior queda (R$) do pico da curva acumulada (começando em 0) até um vale, nas operações informadas.

    Aciona quando drawdown >= limite (fronteira inclusiva). Empates de horário mantêm a ordem recebida.
    """
    _check_now(now, trades)
    equity = peak = worst = ZERO
    for t in sorted(trades, key=lambda x: x.closed_at):
        equity += t.pnl
        peak = max(peak, equity)
        worst = max(worst, peak - equity)
    limit = params.drawdown_limit
    return BreakerStatus(worst >= limit, {
        "drawdown": str(worst), "limit": str(limit), "equity": str(equity), "peak": str(peak), "trades": len(trades),
    })


def revenge_status(trades: list[ClosedTrade], now: datetime, params: RiskParams) -> BreakerStatus:
    """Bloqueia novas entradas até `stop_cooldown_minutes` após a ÚLTIMA operação encerrada no stop.

    Fronteira: com decorrido == janela já está liberado (bloqueia enquanto decorrido < janela). Janela 0 desliga.
    """
    _check_now(now, trades)
    stops = [t.closed_at for t in trades if t.stopped_out]
    if not stops or params.stop_cooldown_minutes == 0:
        return BreakerStatus(False, {"last_stop_at": max(stops).isoformat() if stops else None,
                                     "cooldown_minutes": params.stop_cooldown_minutes, "remaining_seconds": 0})
    last = max(stops)
    window = timedelta(minutes=params.stop_cooldown_minutes)
    elapsed = now - last
    remaining = max(window - elapsed, timedelta(0))
    return BreakerStatus(elapsed < window, {
        "last_stop_at": last.isoformat(), "cooldown_minutes": params.stop_cooldown_minutes,
        "elapsed_seconds": int(elapsed.total_seconds()), "remaining_seconds": int(remaining.total_seconds()),
    })
