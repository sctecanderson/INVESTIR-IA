import json
import math

from app.quant import indicators as ind
from app.quant.regime import classify_regime
from scripts.generate_golden import FIXTURES, build

CANDLES = json.loads((FIXTURES / "candles.json").read_text())
GOLDEN = json.loads((FIXTURES / "indicators.golden.json").read_text())


def test_sma_known_values() -> None:
    assert ind.sma([1, 2, 3, 4, 5], 3) == [None, None, 2.0, 3.0, 4.0]


def test_ema_seeds_with_sma() -> None:
    out = ind.ema([1, 2, 3, 4, 5], 3)
    assert out[:2] == [None, None]
    assert out[2] == 2.0
    assert math.isclose(out[3] or 0, 3.0)


def test_rsi_extremes() -> None:
    assert ind.rsi([float(i) for i in range(30)], 14)[-1] == 100.0
    assert ind.rsi([5.0] * 30, 14)[-1] == 50.0
    assert ind.rsi([float(30 - i) for i in range(30)], 14)[-1] == 0.0


def test_rsi_bounds_on_fixture() -> None:
    vals = [v for v in ind.rsi([c["close"] for c in CANDLES]) if v is not None]
    assert vals and all(0 <= v <= 100 for v in vals)


def test_macd_hist_is_line_minus_signal() -> None:
    line, sig, hist = ind.macd([c["close"] for c in CANDLES])
    for m, s, h in zip(line, sig, hist, strict=True):
        if s is not None:
            assert m is not None and h is not None and math.isclose(h, m - s, abs_tol=1e-9)


def test_vwap_resets_each_session() -> None:
    v = ind.vwap(CANDLES)
    first_of_day2 = CANDLES[240]
    typical = (first_of_day2["high"] + first_of_day2["low"] + first_of_day2["close"]) / 3
    assert math.isclose(v[240] or 0, typical)


def test_atr_positive() -> None:
    vals = [v for v in ind.atr(CANDLES) if v is not None]
    assert vals and all(v > 0 for v in vals)


def test_regime_high_volatility_on_spike() -> None:
    calm = [dict(c) for c in CANDLES[:200]]
    spiked = calm + [
        {**c, "high": c["high"] + 400, "low": c["low"] - 400} for c in CANDLES[200:230]
    ]
    assert classify_regime(spiked)["regime"] == "ALTA_VOLATILIDADE"  # type: ignore[arg-type]


def test_regime_insufficient_history() -> None:
    assert classify_regime(CANDLES[:5])["regime"] == "LATERALIZACAO"


def test_golden_fixture_is_current() -> None:
    """Se falhar: python -m scripts.generate_golden (e revisar o diff)."""
    candles, golden = build()
    assert candles == CANDLES
    assert json.loads(json.dumps(golden)) == GOLDEN
