"""Digest semanal do Diário: determinístico, sem IA, texto por modelos fixos em pt-BR.

Semana ISO (segunda a domingo) no fuso configurado, pela data de ENCERRAMENTO. Os "padrões" são observações
descritivas com limites configuráveis; não são previsão, recomendação nem probabilidade de lucro.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any
from zoneinfo import ZoneInfo

from app.journal import states as st
from app.journal.errors import JournalInputError
from app.journal.model import TradeView
from app.journal.numbers import money
from app.journal.stats import DEFAULT_MIN_SAMPLE, DISCLAIMER, Stats, closed_by_exit_time, compute_stats

ZERO = Decimal(0)


@dataclass(frozen=True)
class DigestParams:
    timezone: str = "America/Sao_Paulo"
    revenge_window_minutes: int = 15  # janela de "reentrada após stop" (use a do Risk Engine, passada de fora)
    concentration_pct: Decimal = Decimal(60)  # % das perdas num único símbolo/horário que vira observação
    manual_exit_pct: Decimal = Decimal(50)  # % de saídas manuais que vira observação
    min_trades_for_patterns: int = 5  # abaixo disso as observações ficam suprimidas
    min_sample: int = DEFAULT_MIN_SAMPLE

    def __post_init__(self) -> None:
        try:
            ZoneInfo(self.timezone)
        except Exception as exc:
            raise JournalInputError(f"timezone inválido: {self.timezone!r}") from exc
        if self.revenge_window_minutes < 0 or self.min_trades_for_patterns < 1 or self.min_sample < 1:
            raise JournalInputError("parâmetros do digest inválidos")
        for name in ("concentration_pct", "manual_exit_pct"):
            if not Decimal(0) < getattr(self, name) <= Decimal(100):
                raise JournalInputError(f"{name} deve estar em (0, 100]")


@dataclass(frozen=True)
class Pattern:
    code: str
    text: str
    detail: dict[str, Any]


@dataclass(frozen=True)
class Digest:
    week: str  # "2026-W50"
    start: datetime  # segunda 00:00 local (inclusive)
    end: datetime  # segunda seguinte 00:00 local (exclusivo)
    stats: Stats
    previous_stats: Stats
    net_delta: Decimal  # líquido da semana − líquido da semana anterior
    daily: tuple[dict[str, Any], ...]  # 7 dias: data, n, líquido
    best_trade: dict[str, str] | None
    worst_trade: dict[str, str] | None
    open_at_week_end: int  # operações ainda ABERTAS no fim da semana
    annulled_in_week: int
    cancelled_in_week: int
    corrections_in_week: int
    patterns: tuple[Pattern, ...]
    patterns_suppressed: bool  # amostra pequena demais para observações
    summary_lines: tuple[str, ...]
    disclaimer: str = DISCLAIMER

    def to_dict(self) -> dict[str, Any]:
        return {
            "week": self.week, "start": self.start.isoformat(), "end": self.end.isoformat(),
            "stats": self.stats.to_dict(), "previous_stats": self.previous_stats.to_dict(),
            "net_delta": str(self.net_delta), "daily": list(self.daily),
            "best_trade": self.best_trade, "worst_trade": self.worst_trade,
            "open_at_week_end": self.open_at_week_end, "annulled_in_week": self.annulled_in_week,
            "cancelled_in_week": self.cancelled_in_week, "corrections_in_week": self.corrections_in_week,
            "patterns": [{"code": p.code, "text": p.text, "detail": p.detail} for p in self.patterns],
            "patterns_suppressed": self.patterns_suppressed, "summary_lines": list(self.summary_lines),
            "disclaimer": self.disclaimer,
        }


# ---------- formatação pt-BR ----------
def brl(v: Decimal) -> str:
    q = money(v)
    s = f"{abs(q):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"-R$ {s}" if q < 0 else f"R$ {s}"


def pct(fraction: Decimal) -> str:
    return f"{(fraction * 100).quantize(Decimal('0.1'), ROUND_HALF_EVEN)}".replace(".", ",") + "%"


def dmy(d: date | datetime) -> str:
    return d.strftime("%d/%m/%Y")


# ---------- semana ----------
def week_bounds(iso_year: int, iso_week: int, tz: str) -> tuple[datetime, datetime]:
    """[segunda 00:00, segunda seguinte 00:00) no fuso `tz`."""
    try:
        monday = date.fromisocalendar(iso_year, iso_week, 1)
    except ValueError as exc:
        raise JournalInputError(f"semana ISO inválida: {iso_year}-W{iso_week}") from exc
    z = ZoneInfo(tz)
    nxt = monday + timedelta(days=7)
    return (datetime(monday.year, monday.month, monday.day, tzinfo=z), datetime(nxt.year, nxt.month, nxt.day, tzinfo=z))


def week_of(dt: datetime, tz: str) -> tuple[int, int]:
    """(ano ISO, semana ISO) em que `dt` cai no fuso `tz`."""
    if dt.tzinfo is None:
        raise JournalInputError("datetime deve ter fuso horário")
    iso = dt.astimezone(ZoneInfo(tz)).isocalendar()
    return iso.year, iso.week


def _prev(iso_year: int, iso_week: int) -> tuple[int, int]:
    iso = (date.fromisocalendar(iso_year, iso_week, 1) - timedelta(days=7)).isocalendar()
    return iso.year, iso.week


def _in(dt: datetime | None, start: datetime, end: datetime) -> bool:
    return dt is not None and start <= dt < end


def _closed_in(views: list[TradeView], start: datetime, end: datetime) -> list[TradeView]:
    return [v for v in closed_by_exit_time(views) if _in(v.exit_at, start, end)]


# ---------- observações ----------
def _patterns(views: list[TradeView], closed: list[TradeView], start: datetime, end: datetime,
              p: DigestParams) -> list[Pattern]:
    out: list[Pattern] = []
    n = len(closed)
    tz = ZoneInfo(p.timezone)
    # reentrada logo após uma saída no stop (todas as entradas da semana, de qualquer operação)
    stops = [(v.header.public_id, v.exit_at) for v in views
             if v.state == st.ENCERRADA and v.exit_reason == "STOP" and v.exit_at is not None]
    entries = [v for v in views if v.entry_at is not None and _in(v.entry_at, start, end)]
    window = timedelta(minutes=p.revenge_window_minutes)
    quick = [v for v in entries if any(pid != v.header.public_id and ex <= v.entry_at < ex + window  # type: ignore[operator]
                                       for pid, ex in stops)]
    if quick and p.revenge_window_minutes > 0:
        net = sum((v.result.net for v in quick if v.result), ZERO)
        out.append(Pattern("REENTRADA_APOS_STOP",
                           f"{len(quick)} de {len(entries)} entradas da semana ocorreram até "
                           f"{p.revenge_window_minutes} min após uma saída no stop (resultado dessas já encerradas: {brl(net)}).",
                           {"entradas": len(quick), "entradas_semana": len(entries), "janela_min": p.revenge_window_minutes,
                            "liquido_encerradas": str(net)}))
    # concentração das perdas
    losers = [v for v in closed if v.result and v.result.net < 0]
    total_loss = sum((abs(v.result.net) for v in losers if v.result), ZERO)
    for code, label, keyf, universe in (
        ("CONCENTRACAO_POR_SIMBOLO", "no símbolo", lambda v: v.header.symbol, {v.header.symbol for v in closed}),
        ("CONCENTRACAO_POR_HORARIO", "na faixa das", lambda v: f"{v.entry_at.astimezone(tz).hour:02d}h" if v.entry_at else "?",
         {(v.entry_at.astimezone(tz).hour if v.entry_at else -1) for v in closed}),
    ):
        if total_loss > 0 and len(universe) >= 2:
            groups: dict[str, Decimal] = {}
            for v in losers:
                groups[keyf(v)] = groups.get(keyf(v), ZERO) + abs(v.result.net)  # type: ignore[union-attr]
            key, loss = max(sorted(groups.items()), key=lambda kv: kv[1])
            share = loss / total_loss
            if share * 100 >= p.concentration_pct:
                out.append(Pattern(code, f"{pct(share)} do prejuízo da semana ({brl(-loss)}) concentrou-se {label} {key}.",
                                   {"grupo": key, "perda": str(loss), "fracao": str(share.quantize(Decimal('0.0001')))}))
    manual = [v for v in closed if v.exit_reason == "MANUAL"]
    if n and Decimal(len(manual)) * 100 / n >= p.manual_exit_pct:
        out.append(Pattern("SAIDAS_MANUAIS", f"{len(manual)} de {n} operações encerradas ({pct(Decimal(len(manual)) / n)}) "
                           "tiveram saída manual.", {"manuais": len(manual), "encerradas": n}))
    unlinked = [v for v in closed if v.header.signal_id is None]
    if unlinked:
        out.append(Pattern("SEM_VINCULO_COM_SINAL", f"{len(unlinked)} de {n} operações encerradas não têm vínculo com sinal.",
                           {"sem_vinculo": len(unlinked), "encerradas": n}))
    diverge = [v for v in closed if v.header.diverges_from_signal]
    if diverge:
        out.append(Pattern("DIVERGE_DO_SINAL", f"{len(diverge)} de {n} operações encerradas tiveram direção diferente "
                           "da do sinal vinculado.", {"divergentes": len(diverge), "encerradas": n}))
    return out


def weekly_digest(views: Iterable[TradeView], iso_year: int, iso_week: int, params: DigestParams | None = None) -> Digest:
    p = params or DigestParams()
    views = list(views)
    start, end = week_bounds(iso_year, iso_week, p.timezone)
    py, pw = _prev(iso_year, iso_week)
    pstart, pend = week_bounds(py, pw, p.timezone)
    closed = _closed_in(views, start, end)
    stats = compute_stats(closed, p.min_sample)
    prev = compute_stats(_closed_in(views, pstart, pend), p.min_sample)
    tz = ZoneInfo(p.timezone)
    daily = []
    for i in range(7):
        day = start.date() + timedelta(days=i)
        todays = [v for v in closed if v.exit_at and v.exit_at.astimezone(tz).date() == day]
        daily.append({"date": day.isoformat(), "n": len(todays),
                      "net": str(sum((v.result.net for v in todays if v.result), ZERO))})
    ranked = sorted((v for v in closed if v.result), key=lambda v: (v.result.net, v.header.public_id))  # type: ignore[union-attr]
    best = {"id": ranked[-1].header.public_id, "net": str(ranked[-1].result.net)} if ranked else None  # type: ignore[union-attr]
    worst = {"id": ranked[0].header.public_id, "net": str(ranked[0].result.net)} if ranked else None  # type: ignore[union-attr]
    open_end = sum(1 for v in views if v.state == st.ABERTA and v.entry_at is not None and v.entry_at < end)
    annulled = sum(1 for v in views if v.state == st.ANULADA and _in(v.last_event_at, start, end))
    cancelled = sum(1 for v in views if v.state == st.CANCELADA and _in(v.last_event_at, start, end))
    corrections = sum(1 for v in views for e in v.events if e.type == st.CORRIGIDA and _in(e.occurred_at, start, end))
    suppressed = stats.n < p.min_trades_for_patterns
    patterns = [] if suppressed else _patterns(views, closed, start, end, p)

    label = f"{iso_year}-W{iso_week:02d}"
    lines = [f"Semana {label} ({dmy(start)} a {dmy(end - timedelta(days=1))})."]
    if stats.n:
        lines.append(f"{stats.n} operações encerradas: {stats.wins} com ganho, {stats.losses} com perda, "
                     f"{stats.breakeven} sem variação.")
        lines.append(f"Resultado líquido: {brl(stats.net_total)} (bruto {brl(stats.gross_total)}, custos {brl(stats.costs_total)}); "
                     f"semana anterior: {brl(prev.net_total)}.")
        if stats.hit_rate is not None:
            lines.append(f"Frequência observada de operações com ganho: {pct(stats.hit_rate)}.")
        if stats.small_sample:
            lines.append(f"Amostra pequena (menos de {p.min_sample} operações): os números descrevem só esta semana.")
    else:
        lines.append("Nenhuma operação encerrada na semana.")
    if open_end:
        lines.append(f"{open_end} operação(ões) ainda aberta(s) no fim da semana.")
    if annulled or cancelled:
        lines.append(f"{annulled} anulada(s) e {cancelled} cancelada(s) na semana (fora do resultado).")
    if corrections:
        lines.append(f"{corrections} correção(ões) registrada(s) na semana.")
    if suppressed and stats.n:
        lines.append(f"Observações suprimidas: menos de {p.min_trades_for_patterns} operações encerradas.")
    lines.extend(pt.text for pt in patterns)
    lines.append(DISCLAIMER)
    return Digest(label, start, end, stats, prev, stats.net_total - prev.net_total, tuple(daily), best, worst, open_end,
                  annulled, cancelled, corrections, tuple(patterns), suppressed, tuple(lines))
