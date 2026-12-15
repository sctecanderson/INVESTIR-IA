"""Construtores de teste para o Diário (sem banco)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

from app.journal import ContractSpec, Event, JournalCosts, TradeHeader, TradeView, project

WIN = ContractSpec("WIN", D("0.20"), D(5))
WDO = ContractSpec("WDO", D(10), D("0.5"))
NO_COSTS = JournalCosts()
BASE = datetime(2026, 12, 9, 13, 0, 0, tzinfo=UTC)  # quarta 10:00 em São Paulo (UTC−3)


def at(minutes: float = 0, base: datetime = BASE) -> datetime:
    return base + timedelta(minutes=minutes)


def header(pid: str = "DIA-WIN-00001", symbol: str = "WIN", direction: str = "COMPRA", contracts: int = 1,
           costs: JournalCosts = NO_COSTS, stop: D | None = None, **kw) -> TradeHeader:  # type: ignore[no-untyped-def]
    spec = WIN if symbol == "WIN" else WDO
    return TradeHeader(pid, symbol, direction, contracts, spec, costs, planned_stop=stop, **kw)


def reg(t: datetime = BASE) -> Event:
    return Event("REGISTRADA", t, id=1)


def opened(price: float | D, t: datetime, id: int = 2) -> Event:
    return Event("ABERTA", t, {"entry_price": D(str(price))}, id=id)


def closed(price: float | D, t: datetime, reason: str = "MANUAL", id: int = 3) -> Event:
    return Event("ENCERRADA", t, {"exit_price": D(str(price)), "exit_reason": reason}, id=id)


def trade(pid: str = "DIA-WIN-00001", entry: float = 128000, exit_: float = 128100, t_entry: float = 0,
          t_exit: float = 10, reason: str = "MANUAL", base: datetime = BASE, **hk) -> TradeView:  # type: ignore[no-untyped-def]
    """Operação completa REGISTRADA → ABERTA → ENCERRADA."""
    h = header(pid, **hk)
    ev = [reg(at(t_entry - 1, base)), opened(entry, at(t_entry, base)), closed(exit_, at(t_exit, base), reason)]
    return project(h, ev)


def net_trade(pid: str, net: float, t_exit: float, **kw) -> TradeView:  # type: ignore[no-untyped-def]
    """Operação WIN de 1 contrato (R$ 0,20/ponto, sem custos) com o líquido desejado."""
    pts = D(str(net)) / D("0.2")
    return trade(pid, 128000, float(D(128000) + pts), t_exit=t_exit, t_entry=t_exit - 5, **kw)
