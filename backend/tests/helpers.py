"""Provedor roteirizado para testes: candles montados à mão e relógio controlável."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.domain.provenance import DataMode, DataProvenance, DataQuality
from app.guards.validation import validate_candles
from app.quant.indicators import Candle

BASE = {"WIN": 128000.0, "WDO": 5800.0}
TICK = {"WIN": 5.0, "WDO": 0.5}
DAY0 = int(datetime(2026, 12, 7, tzinfo=UTC).timestamp()) + 12 * 3600  # 07/12 09:00 BRT


def flat_session(symbol: str, day: int, minutes: int = 540, vol: float = 1000.0) -> list[Candle]:
    """Sessão lateral (oscila ±10 pontos, sem rompimentos)."""
    base, tick = BASE[symbol], TICK[symbol]
    out: list[Candle] = []
    t0 = DAY0 + day * 86400
    for i in range(minutes):
        o = base + (tick * 2 if i % 2 else 0)
        c = base + (0 if i % 2 else tick * 2)
        out.append({"time": t0 + i * 60, "open": o, "high": max(o, c) + tick, "low": min(o, c) - tick,
                    "close": c, "volume": vol})
    return out


def breakout_session(symbol: str, day: int, up: bool = True, minutes_after: int = 10) -> list[Candle]:
    """30 min de faixa estreita + rompimento com volume alto. up=False rompe para baixo."""
    base, tick = BASE[symbol], TICK[symbol]
    c = flat_session(symbol, day, minutes=30, vol=1000.0)
    t0 = DAY0 + day * 86400
    price = base
    sign = 1 if up else -1
    step = tick * 4
    for k in range(minutes_after + 5):
        o = price
        price = o + sign * step
        c.append({"time": t0 + (30 + k) * 60, "open": o, "high": max(o, price) + tick,
                  "low": min(o, price) - tick, "close": price, "volume": 6000.0})
    return c


class ScriptedProvider:
    source = "Roteiro de teste"
    mode = DataMode.SIMULATED

    def __init__(self, candles: dict[str, list[Candle]], quality_override: DataQuality | None = None) -> None:
        self._c = candles
        self.skew = timedelta(0)
        self.quality_override = quality_override

    def symbols(self) -> list[str]:
        return list(self._c)

    def candles_1m(self, symbol: str) -> list[Candle]:
        return [dict(c) for c in self._c[symbol]]  # type: ignore[misc]

    def last_bar_time(self, symbol: str) -> datetime | None:
        c = self._c[symbol]
        return datetime.fromtimestamp(c[-1]["time"] + 60, UTC) if c else None

    def now(self) -> datetime:
        last = self.last_bar_time(self.symbols()[0])
        assert last is not None
        return last + self.skew

    def provenance(self, symbol: str) -> DataProvenance | None:
        as_of = self.last_bar_time(symbol)
        if as_of is None:
            return None
        bad = validate_candles(self._c[symbol], tick=TICK[symbol])
        q = self.quality_override or (DataQuality.UNVERIFIED if bad else DataQuality.DEMO)
        return DataProvenance(self.source, self.mode, q, as_of)

    def extend(self, symbol: str, candles: list[Candle]) -> None:
        self._c[symbol].extend(candles)


def history_then(symbol: str, today: list[Candle]) -> list[Candle]:
    """2 sessões laterais completas (dias -2 e -1 em relação ao 'hoje' = dia 2) + sessão do dia."""
    return flat_session(symbol, 0) + flat_session(symbol, 1) + today
