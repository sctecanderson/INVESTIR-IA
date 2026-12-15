"""Indicadores técnicos — implementação de REFERÊNCIA.

A versão TypeScript (frontend/src/lib/indicators) deve produzir os mesmos valores;
a paridade é verificada contra shared/fixtures/indicators.golden.json.
Valores indefinidos são representados por None.
"""

from __future__ import annotations

from typing import TypedDict

Series = list[float | None]
BRT_OFFSET_S = 3 * 3600


class Candle(TypedDict):
    time: int  # unix, segundos
    open: float
    high: float
    low: float
    close: float
    volume: float


def sma(values: list[float], n: int) -> Series:
    out: Series = [None] * len(values)
    s = 0.0
    for i, v in enumerate(values):
        s += v
        if i >= n:
            s -= values[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def ema(values: list[float], n: int) -> Series:
    out: Series = [None] * len(values)
    if len(values) < n:
        return out
    k = 2 / (n + 1)
    prev = sum(values[:n]) / n
    out[n - 1] = prev
    for i in range(n, len(values)):
        prev = values[i] * k + prev * (1 - k)
        out[i] = prev
    return out


def rsi(closes: list[float], n: int = 14) -> Series:
    out: Series = [None] * len(closes)
    if len(closes) <= n:
        return out
    gain = loss = 0.0
    for i in range(1, n + 1):
        d = closes[i] - closes[i - 1]
        gain += max(d, 0.0)
        loss += max(-d, 0.0)
    avg_g, avg_l = gain / n, loss / n
    out[n] = _rsi_value(avg_g, avg_l)
    for i in range(n + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        avg_g = (avg_g * (n - 1) + max(d, 0.0)) / n
        avg_l = (avg_l * (n - 1) + max(-d, 0.0)) / n
        out[i] = _rsi_value(avg_g, avg_l)
    return out


def _rsi_value(avg_g: float, avg_l: float) -> float:
    if avg_l == 0:
        return 100.0 if avg_g > 0 else 50.0
    return 100 - 100 / (1 + avg_g / avg_l)


def macd(
    closes: list[float], fast: int = 12, slow: int = 26, signal: int = 9
) -> tuple[Series, Series, Series]:
    ef, es = ema(closes, fast), ema(closes, slow)
    line: Series = [None] * len(closes)
    for i in range(len(closes)):
        a, b = ef[i], es[i]
        if a is not None and b is not None:
            line[i] = a - b
    first = next((i for i, v in enumerate(line) if v is not None), None)
    sig: Series = [None] * len(closes)
    hist: Series = [None] * len(closes)
    if first is not None:
        defined = [v for v in line[first:] if v is not None]
        sig_part = ema(defined, signal)
        for j, s in enumerate(sig_part):
            i = first + j
            sig[i] = s
            m = line[i]
            if s is not None and m is not None:
                hist[i] = m - s
    return line, sig, hist


def vwap(candles: list[Candle]) -> Series:
    """VWAP com reinício a cada sessão (dia em BRT)."""
    out: Series = []
    cum_pv = cum_v = 0.0
    day: int | None = None
    for c in candles:
        d = (c["time"] - BRT_OFFSET_S) // 86400
        if d != day:
            day, cum_pv, cum_v = d, 0.0, 0.0
        typical = (c["high"] + c["low"] + c["close"]) / 3
        cum_pv += typical * c["volume"]
        cum_v += c["volume"]
        out.append(cum_pv / cum_v if cum_v > 0 else None)
    return out


def atr(candles: list[Candle], n: int = 14) -> Series:
    out: Series = [None] * len(candles)
    if len(candles) < n:
        return out
    trs: list[float] = []
    for i, c in enumerate(candles):
        if i == 0:
            trs.append(c["high"] - c["low"])
        else:
            pc = candles[i - 1]["close"]
            trs.append(max(c["high"] - c["low"], abs(c["high"] - pc), abs(c["low"] - pc)))
    prev = sum(trs[:n]) / n
    out[n - 1] = prev
    for i in range(n, len(candles)):
        prev = (prev * (n - 1) + trs[i]) / n
        out[i] = prev
    return out


class Level(TypedDict):
    price: float
    touches: int
    kind: str  # "support" | "resistance"


def support_resistance(
    candles: list[Candle],
    wing: int = 3,
    tolerance: float = 0.0005,
    max_levels: int = 6,
) -> list[Level]:
    """Pivôs de topo/fundo agrupados por proximidade; devolve os mais tocados."""
    pivots: list[float] = []
    for i in range(wing, len(candles) - wing):
        hi, lo = candles[i]["high"], candles[i]["low"]
        window = candles[i - wing : i + wing + 1]
        if hi == max(c["high"] for c in window):
            pivots.append(hi)
        if lo == min(c["low"] for c in window):
            pivots.append(lo)
    clusters: list[list[float]] = []
    for p in pivots:
        for cl in clusters:
            mean = sum(cl) / len(cl)
            if abs(p - mean) <= tolerance * mean:
                cl.append(p)
                break
        else:
            clusters.append([p])
    ranked = sorted(clusters, key=lambda cl: -len(cl))[:max_levels]
    last = candles[-1]["close"] if candles else 0.0
    levels: list[Level] = []
    for cl in ranked:
        price = sum(cl) / len(cl)
        levels.append(
            {"price": price, "touches": len(cl), "kind": "support" if price < last else "resistance"}
        )
    levels.sort(key=lambda lv: lv["price"])
    return levels
