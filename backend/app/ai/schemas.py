"""Contratos da camada de IA: entrada SOMENTE LEITURA (imutável) e saída estruturada.

Este módulo não importa nada do restante do backend: a IA só enxerga o que for passado aqui.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class StateChange(_Frozen):
    at: str
    status: str
    note: str


class SignalFacts(_Frozen):
    id: str
    symbol: str
    direction: str
    status: str
    strategy: str
    strategy_version: str
    model_version: str
    issued_at: str
    reference_price: float
    stop: float
    targets: tuple[float, ...]
    risk_reward: float
    score: int
    calibration: str
    regime: str
    confirmation: tuple[str, ...]
    invalidation: tuple[str, ...]
    history: tuple[StateChange, ...]


class MarketFacts(_Frozen):
    """Valores calculados pelo motor quantitativo; `None` = indisponível."""

    as_of: str | None = None
    last_close: float | None = None
    ema9: float | None = None
    ema21: float | None = None
    rsi14: float | None = None
    atr14: float | None = None
    vwap: float | None = None
    session_high: float | None = None
    session_low: float | None = None
    opening_range_high: float | None = None
    opening_range_low: float | None = None
    volume_ratio: float | None = None
    efficiency_ratio: float | None = None
    volatility_ratio: float | None = None
    regime_now: str | None = None


class DataFacts(_Frozen):
    source: str
    mode: str
    quality: str
    as_of: str | None
    signals_allowed: bool
    gate_reasons: tuple[str, ...]


class AnalysisInput(_Frozen):
    signal: SignalFacts
    market: MarketFacts
    data: DataFacts
    #: tipos de informação que NÃO foram fornecidos à IA (ex.: notícias, calendário)
    unavailable: tuple[str, ...]

    def missing_market_fields(self) -> list[str]:
        labels = {
            "last_close": "último preço", "ema9": "EMA 9", "ema21": "EMA 21", "rsi14": "RSI 14", "atr14": "ATR 14",
            "vwap": "VWAP", "session_high": "máxima da sessão", "session_low": "mínima da sessão",
            "opening_range_high": "máxima da faixa de abertura", "opening_range_low": "mínima da faixa de abertura",
            "volume_ratio": "volume relativo", "efficiency_ratio": "eficiência direcional",
            "volatility_ratio": "volatilidade relativa", "regime_now": "regime atual",
        }
        return [lbl for k, lbl in labels.items() if getattr(self.market, k) is None]


Sufficiency = Literal["SUFICIENTE", "PARCIAL", "INSUFICIENTE"]


class SignalExplanation(BaseModel):
    """Saída estruturada exigida do modelo. Cada lista é curta e em português do Brasil."""

    sufficiency: Sufficiency
    summary: str
    context: str
    trend: str
    why_generated: list[str]
    supporting_factors: list[str]
    indicators: list[str]
    risks: list[str]
    invalidation: list[str]
    facts: list[str]
    interpretations: list[str]
    missing_information: list[str]
