"""Gera shared/fixtures/{candles,indicators.golden}.json — a referência de paridade TS/Python.

Uso: python -m scripts.generate_golden [--check]
O gerador de candles usa LCG próprio (sem `random`) para ser reprodutível em qualquer versão.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from app.quant import indicators as ind
from app.quant.indicators import Candle
from app.quant.regime import classify_regime

FIXTURES = Path(__file__).resolve().parents[2] / "shared" / "fixtures"
SESSION_START_UTC = 1_760_000_400 - (1_760_000_400 % 86400) + 12 * 3600  # 09:00 BRT


def lcg(seed: int):  # type: ignore[no-untyped-def]
    state = seed
    while True:
        state = (state * 1103515245 + 12345) % 2**31
        yield state / 2**31


def make_candles() -> list[Candle]:
    rnd = lcg(42)
    out: list[Candle] = []
    price = 128000.0
    for day in range(3):
        t0 = SESSION_START_UTC + day * 86400
        for i in range(240):
            drift = 4.0 if (i // 60) % 2 == 0 else -3.0
            move = (next(rnd) - 0.5) * 60 + drift
            o = price
            c = round((o + move) / 5) * 5
            h = max(o, c) + round(next(rnd) * 40 / 5) * 5
            lo = min(o, c) - round(next(rnd) * 40 / 5) * 5
            v = 100 + int(next(rnd) * 900)
            out.append(
                {"time": t0 + i * 60, "open": o, "high": h, "low": lo, "close": c, "volume": v}
            )
            price = c
    return out


def build() -> tuple[list[Candle], dict[str, object]]:
    candles = make_candles()
    closes = [c["close"] for c in candles]
    m_line, m_sig, m_hist = ind.macd(closes)
    golden: dict[str, object] = {
        "sma9": ind.sma(closes, 9),
        "ema21": ind.ema(closes, 21),
        "rsi14": ind.rsi(closes, 14),
        "macd_line": m_line,
        "macd_signal": m_sig,
        "macd_hist": m_hist,
        "vwap": ind.vwap(candles),
        "atr14": ind.atr(candles, 14),
        "support_resistance": ind.support_resistance(candles),
        "regime": classify_regime(candles),
        "regime_first_day": classify_regime(candles[:240]),
    }
    return candles, golden


def main() -> int:
    candles, golden = build()
    files = {
        FIXTURES / "candles.json": json.dumps(candles, indent=None),
        FIXTURES / "indicators.golden.json": json.dumps(golden, indent=None),
    }
    if "--check" in sys.argv:
        bad = [p.name for p, txt in files.items() if not p.exists() or p.read_text() != txt + "\n"]
        if bad:
            print("Fixtures desatualizadas:", ", ".join(bad))
            return 1
        print("Fixtures em dia.")
        return 0
    FIXTURES.mkdir(parents=True, exist_ok=True)
    for p, txt in files.items():
        p.write_text(txt + "\n")
        print("escrito", p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
