from __future__ import annotations

from app.quant.indicators import Candle


def aggregate(candles: list[Candle], minutes: int, complete_only: bool = True) -> list[Candle]:
    """Agrega candles de 1m em `minutes`. Com `complete_only`, descarta o balde incompleto."""
    step = minutes * 60
    if minutes == 1:
        return list(candles)
    out: list[Candle] = []
    counts: list[int] = []
    for c in candles:
        bucket = c["time"] // step * step
        if out and out[-1]["time"] == bucket:
            last = out[-1]
            last["high"] = max(last["high"], c["high"])
            last["low"] = min(last["low"], c["low"])
            last["close"] = c["close"]
            last["volume"] += c["volume"]
            counts[-1] += 1
        else:
            out.append({**c, "time": bucket})
            counts.append(1)
    if complete_only and out and counts[-1] < minutes:
        out.pop()
    return out
