"""Estatísticas do Diário (puras, Decimal). Só operações ENCERRADAS entram no P&L.

Linguagem: "frequência observada" e "expectativa observada na amostra". NUNCA probabilidade de lucro nem previsão.
Amostra pequena (n < mínimo) vem sinalizada em `small_sample`.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

from app.journal import states as st
from app.journal.model import TradeView
from app.journal.numbers import CENT, money

ZERO = Decimal(0)
DEFAULT_MIN_SAMPLE = 30
DISCLAIMER = ("Frequência e expectativa observadas na amostra de operações simuladas; "
              "não são probabilidade de lucro nem previsão de resultado.")
RATIO = Decimal("0.01")
FRACTION = Decimal("0.0001")


@dataclass(frozen=True)
class Stats:
    n: int  # operações encerradas
    wins: int
    losses: int
    breakeven: int
    hit_rate: Decimal | None  # fração 0..1 (frequência observada de ganhos)
    avg_win: Decimal | None  # R$
    avg_loss: Decimal | None  # R$, módulo
    payoff: Decimal | None  # avg_win / avg_loss
    expectancy: Decimal | None  # líquido médio por operação (R$)
    profit_factor: Decimal | None  # soma dos ganhos / módulo da soma das perdas (None sem perdas)
    gross_total: Decimal
    costs_total: Decimal
    net_total: Decimal
    max_drawdown: Decimal  # R$ (maior queda pico→vale da curva de encerradas; >= 0)
    max_consecutive_losses: int
    avg_r: Decimal | None  # R-múltiplo médio (só operações com stop planejado)
    r_count: int
    distribution: dict[str, Decimal] | None  # min, p25, median, p75, max do líquido
    small_sample: bool
    min_sample: int
    # contagens fora do P&L
    open: int
    planned: int
    cancelled: int
    annulled: int
    corrected: int  # operações encerradas com pelo menos uma correção
    disclaimer: str = DISCLAIMER

    def to_dict(self) -> dict[str, Any]:
        return {k: (str(v) if isinstance(v, Decimal) else
                    {kk: str(vv) for kk, vv in v.items()} if isinstance(v, dict) else v)
                for k, v in self.__dict__.items()}


def _quantile(sorted_vals: list[Decimal], q: Decimal) -> Decimal:
    """Interpolação linear (método inclusivo), determinística."""
    if len(sorted_vals) == 1:
        return money(sorted_vals[0])
    pos = (len(sorted_vals) - 1) * q
    lo = int(pos)  # piso (pos >= 0)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return money(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac)


def closed_by_exit_time(views: Iterable[TradeView]) -> list[TradeView]:
    """Encerradas por horário de saída (desempate pelo identificador): ordem estável."""
    done = [v for v in views if v.state == st.ENCERRADA and v.exit_at is not None]
    return sorted(done, key=lambda v: (v.exit_at, v.header.public_id))


def compute_stats(views: Iterable[TradeView], min_sample: int = DEFAULT_MIN_SAMPLE) -> Stats:
    views = list(views)
    done = closed_by_exit_time(views)
    nets = [v.result.net for v in done if v.result]
    n = len(nets)
    wins = [x for x in nets if x > 0]
    losses = [x for x in nets if x < 0]
    hit = (Decimal(len(wins)) / n).quantize(FRACTION, ROUND_HALF_EVEN) if n else None
    avg_win = money(sum(wins, ZERO) / len(wins)) if wins else None
    avg_loss = money(abs(sum(losses, ZERO)) / len(losses)) if losses else None
    payoff = (avg_win / avg_loss).quantize(RATIO, ROUND_HALF_EVEN) if avg_win is not None and avg_loss else None
    pf = (sum(wins, ZERO) / abs(sum(losses, ZERO))).quantize(RATIO, ROUND_HALF_EVEN) if losses else None
    equity = peak = dd = ZERO
    streak = best_streak = 0
    for x in nets:
        equity += x
        peak = max(peak, equity)
        dd = max(dd, peak - equity)
        streak = streak + 1 if x < 0 else 0
        best_streak = max(best_streak, streak)
    rs = [v.result.r_multiple for v in done if v.result and v.result.r_multiple is not None]
    dist = None
    if nets:
        s = sorted(nets)
        dist = {"min": money(s[0]), "p25": _quantile(s, Decimal("0.25")), "median": _quantile(s, Decimal("0.5")),
                "p75": _quantile(s, Decimal("0.75")), "max": money(s[-1])}
    def count(state: str) -> int:
        return sum(1 for v in views if v.state == state)

    return Stats(
        n=n, wins=len(wins), losses=len(losses), breakeven=n - len(wins) - len(losses), hit_rate=hit,
        avg_win=avg_win, avg_loss=avg_loss, payoff=payoff,
        expectancy=money(sum(nets, ZERO) / n) if n else None, profit_factor=pf,
        gross_total=sum((v.result.gross for v in done if v.result), ZERO),
        costs_total=sum((v.result.costs_total for v in done if v.result), ZERO),
        net_total=sum(nets, ZERO), max_drawdown=dd, max_consecutive_losses=best_streak,
        avg_r=(sum(rs, ZERO) / len(rs)).quantize(RATIO, ROUND_HALF_EVEN) if rs else None, r_count=len(rs),
        distribution=dist, small_sample=n < min_sample, min_sample=min_sample,
        open=count(st.ABERTA), planned=count(st.PLANEJADA), cancelled=count(st.CANCELADA),
        annulled=count(st.ANULADA), corrected=sum(1 for v in done if v.corrections),
    )


def select(
    views: Iterable[TradeView],
    *,
    symbol: str | None = None,
    direction: str | None = None,
    exit_reason: str | None = None,
    strategy: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> list[TradeView]:
    """Filtra; o período [start, end) vale pelo horário de saída (encerradas) ou de registro (demais)."""
    out: list[TradeView] = []
    for v in views:
        if symbol and v.header.symbol != symbol:
            continue
        if direction and v.header.direction != direction:
            continue
        if exit_reason and v.exit_reason != exit_reason:
            continue
        if strategy and v.header.strategy_label != strategy:
            continue
        ref = v.exit_at if v.state == st.ENCERRADA else v.registered_at
        if start and (ref is None or ref < start):
            continue
        if end and (ref is None or ref >= end):
            continue
        out.append(v)
    return out


def breakdown(views: Iterable[TradeView], key: Callable[[TradeView], str | None],
              min_sample: int = DEFAULT_MIN_SAMPLE) -> dict[str, Stats]:
    """Estatísticas por grupo (símbolo, direção, motivo de saída, estratégia...). Chave None vira 'SEM_VALOR'."""
    groups: dict[str, list[TradeView]] = {}
    for v in views:
        groups.setdefault(key(v) or "SEM_VALOR", []).append(v)
    return {k: compute_stats(g, min_sample) for k, g in sorted(groups.items())}


BY_SYMBOL: Callable[[TradeView], str | None] = lambda v: v.header.symbol
BY_DIRECTION: Callable[[TradeView], str | None] = lambda v: v.header.direction
BY_EXIT_REASON: Callable[[TradeView], str | None] = lambda v: v.exit_reason
BY_STRATEGY: Callable[[TradeView], str | None] = lambda v: v.header.strategy_label

__all__ = ["BY_DIRECTION", "BY_EXIT_REASON", "BY_STRATEGY", "BY_SYMBOL", "CENT", "DEFAULT_MIN_SAMPLE", "DISCLAIMER",
           "Stats", "breakdown", "closed_by_exit_time", "compute_stats", "select"]
