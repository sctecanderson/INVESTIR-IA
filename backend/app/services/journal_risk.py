"""Ponte SOMENTE-LEITURA Diário → Risk Engine (etapa 8.2): converte operações encerradas em `ClosedTrade`.

Função pura (sem banco, rede, IA nem escrita). Só o ESTADO `ENCERRADA` vira `ClosedTrade`; `ANULADA`, `CANCELADA`,
`ABERTA` e `PLANEJADA` nunca entram. O Risk Engine não é alterado: ele continua recebendo o histórico de quem chama.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from app.journal import TradeView, states
from app.journal.stats import closed_by_exit_time
from app.risk import ClosedTrade


def to_closed_trades(views: Iterable[TradeView], *, until: datetime | None = None) -> list[ClosedTrade]:
    """Líquido (R$) como P&L, horário de saída como `closed_at`, `stopped_out` = motivo de saída STOP.

    `until` (opcional) descarta saídas posteriores (o Risk Engine rejeita operações no futuro).
    """
    out: list[ClosedTrade] = []
    for v in closed_by_exit_time(views):
        if v.state != states.ENCERRADA or v.result is None or v.exit_at is None:
            continue
        if until is not None and v.exit_at > until:
            continue
        out.append(ClosedTrade(closed_at=v.exit_at, pnl=v.result.net, stopped_out=v.exit_reason == "STOP"))
    return out
