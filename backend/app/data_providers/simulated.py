"""Simulador de mercado (WIN/WDO). TODOS os dados são fictícios e deterministas.

Reproduz uma sessão se desenrolando: `advance()` revela mais um candle de 1m. O relógio
simulado acompanha o último candle; `stall()` o adianta sem novos dados, simulando uma
fonte parada (usado para provar o bloqueio por dados desatualizados).
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

from app.domain.provenance import DataMode, DataProvenance, DataQuality
from app.guards.validation import validate_candles
from app.quant.indicators import Candle

SESSION_MINUTES = 540  # 09:00–17:59 BRT
TOTAL_SESSIONS = 30
SOURCE = "Simulador Dinho (backend) v1"

PARAMS: dict[str, dict[str, float]] = {
    "WIN": {"start": 128000.0, "tick": 5.0, "vol": 38.0, "base_volume": 1800.0, "seed": 20261211},
    "WDO": {"start": 5815.0, "tick": 0.5, "vol": 1.1, "base_volume": 900.0, "seed": 77001211},
}


def _lcg(seed: int) -> Iterator[float]:
    state = int(seed)
    while True:
        state = (state * 1103515245 + 12345) % 2**31
        yield state / 2**31


def _weekdays(n: int, first: datetime) -> list[datetime]:
    days: list[datetime] = []
    d = first
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    return days


def generate(symbol: str, sessions: int = TOTAL_SESSIONS) -> list[Candle]:
    p = PARAMS[symbol]
    rnd = _lcg(int(p["seed"]))

    def gauss() -> float:
        u = max(next(rnd), 1e-9)
        return math.sqrt(-2 * math.log(u)) * math.cos(2 * math.pi * next(rnd))

    tick, vol = p["tick"], p["vol"]
    def snap(v: float) -> float:
        return round(v / tick) * tick

    out: list[Candle] = []
    price = p["start"]
    first = datetime(2026, 11, 2, tzinfo=UTC)  # segunda-feira
    for day in _weekdays(sessions, first):
        t0 = int(day.timestamp()) + 12 * 3600  # 09:00 BRT = 12:00 UTC
        price = snap(price + gauss() * vol * 6)
        drift, vol_mul = 0.0, 1.0
        for i in range(SESSION_MINUTES):
            if i % 45 == 0:
                drift = gauss() * vol * 0.12
                vol_mul = 0.7 + next(rnd) * 1.1
            o = price
            c = snap(o + drift + gauss() * vol * vol_mul)
            h = max(o, c) + snap(next(rnd) * vol * 0.9 * vol_mul)
            lo = min(o, c) - snap(next(rnd) * vol * 0.9 * vol_mul)
            edge = 1.8 if i < 30 or i > SESSION_MINUTES - 40 else 1.0
            v = round(p["base_volume"] * edge * (0.5 + next(rnd)) * vol_mul)
            out.append({"time": t0 + i * 60, "open": o, "high": h, "low": lo, "close": c, "volume": float(v)})
            price = c
    return out


class SimulatedProvider:
    source = SOURCE
    mode = DataMode.SIMULATED

    def __init__(self, start_session: int = 25, start_bar: int = 20, sessions: int = TOTAL_SESSIONS) -> None:
        self._all = {s: generate(s, sessions) for s in PARAMS}
        self._initial = start_session * SESSION_MINUTES + start_bar
        self._cursor = self._initial
        self._skew = timedelta(0)

    # --- MarketDataProvider ---
    def symbols(self) -> list[str]:
        return list(PARAMS)

    def candles_1m(self, symbol: str) -> list[Candle]:
        return [dict(c) for c in self._all[symbol][: self._cursor]]  # type: ignore[misc]

    def last_bar_time(self, symbol: str) -> datetime | None:
        if self._cursor == 0:
            return None
        return datetime.fromtimestamp(self._all[symbol][self._cursor - 1]["time"] + 60, UTC)

    def now(self) -> datetime:
        last = self.last_bar_time("WIN")
        return (last or datetime(2026, 11, 2, 12, tzinfo=UTC)) + self._skew

    def provenance(self, symbol: str) -> DataProvenance | None:
        as_of = self.last_bar_time(symbol)
        if as_of is None:
            return None
        issues = validate_candles(self.candles_1m(symbol)[-600:], tick=PARAMS[symbol]["tick"])
        return DataProvenance(
            source=SOURCE,
            mode=self.mode,
            quality=DataQuality.UNVERIFIED if issues else DataQuality.DEMO,
            as_of=as_of,
        )

    # --- controle do simulador ---
    @property
    def exhausted(self) -> bool:
        return self._cursor >= len(self._all["WIN"])

    @property
    def stalled_for(self) -> timedelta:
        return self._skew

    def advance(self, bars: int = 1) -> int:
        """Revela `bars` candles de 1m; retoma o fluxo (zera o atraso). Retorna quantos revelou."""
        n = max(0, min(bars, len(self._all["WIN"]) - self._cursor))
        self._cursor += n
        if n:
            self._skew = timedelta(0)
        return n

    def stall(self, seconds: int) -> None:
        """Fonte parada: o relógio avança, os dados não."""
        self._skew += timedelta(seconds=seconds)

    def reset(self) -> None:
        self._cursor = self._initial
        self._skew = timedelta(0)
