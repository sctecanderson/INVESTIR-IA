"""Classificação de regime de mercado: tendência, lateralização, alta volatilidade."""

from __future__ import annotations

from typing import Literal, TypedDict

from app.quant.indicators import Candle, atr

Regime = Literal["TENDENCIA", "LATERALIZACAO", "ALTA_VOLATILIDADE"]


class RegimeResult(TypedDict):
    regime: Regime
    efficiency_ratio: float | None
    volatility_ratio: float | None


def classify_regime(
    candles: list[Candle],
    er_n: int = 20,
    atr_n: int = 14,
    base_n: int = 100,
    er_trend: float = 0.3,
    vol_high: float = 1.5,
) -> RegimeResult:
    """ER (Kaufman) mede direcionalidade; ATR atual / média do ATR mede estresse de volatilidade.

    Prioridade: alta volatilidade > tendência > lateralização.
    Com histórico insuficiente devolve LATERALIZACAO e métricas None.
    """
    er: float | None = None
    if len(candles) > er_n:
        closes = [c["close"] for c in candles]
        window = closes[-(er_n + 1) :]
        path = sum(abs(window[i] - window[i - 1]) for i in range(1, len(window)))
        er = abs(window[-1] - window[0]) / path if path > 0 else 0.0

    vr: float | None = None
    series = [v for v in atr(candles, atr_n) if v is not None]
    if series:
        base = series[-base_n:]
        mean = sum(base) / len(base)
        vr = series[-1] / mean if mean > 0 else None

    regime: Regime = "LATERALIZACAO"
    if vr is not None and vr >= vol_high:
        regime = "ALTA_VOLATILIDADE"
    elif er is not None and er >= er_trend:
        regime = "TENDENCIA"
    return {"regime": regime, "efficiency_ratio": er, "volatility_ratio": vr}
