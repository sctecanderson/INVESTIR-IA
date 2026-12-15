"""Contratos da API (camelCase, idênticos aos tipos do frontend)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from app.db.models import Signal

Symbol = Literal["WIN", "WDO"]
Timeframe = Literal["1m", "5m", "15m", "60m"]
TF_MINUTES = {"1m": 1, "5m": 5, "15m": 15, "60m": 60}
Status = Literal["WATCHING", "BUY", "SELL", "INVALIDATED", "EXPIRED"]


class Camel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


class DataMeta(Camel):
    source: str
    mode: Literal["SIMULATED", "DELAYED", "REALTIME"]
    quality: Literal["DEMO", "VALIDATED", "UNVERIFIED"]
    as_of: datetime


class Candle(Camel):
    time: int
    open: float
    high: float
    low: float
    close: float
    volume: float


class CandlesResponse(Camel):
    data: list[Candle]
    meta: DataMeta


class Quote(Camel):
    symbol: str
    name: str
    last: float
    prev_close: float
    high: float
    low: float
    volume: float | None
    decimals: int
    priority: bool = True


class QuotesResponse(Camel):
    data: list[Quote]
    meta: DataMeta


class Condition(Camel):
    symbol: str
    regime: Literal["TENDENCIA", "LATERALIZACAO", "ALTA_VOLATILIDADE"]
    efficiency_ratio: float | None
    volatility_ratio: float | None
    atr: float | None
    atr_pct: float | None
    volume_vs_avg: float | None


class ConditionsResponse(Camel):
    data: list[Condition]
    meta: DataMeta


class HistoryEntry(Camel):
    at: datetime
    status: Status
    note: str


class SignalOut(Camel):
    id: str
    symbol: Symbol
    direction: Literal["COMPRA", "VENDA", "NEUTRO"]
    strategy: str
    status: Status
    timestamp: datetime
    expires_at: datetime
    reference_price: float
    stop: float
    targets: list[float]
    risk_reward: float
    confirmation: list[str]
    invalidation: list[str]
    score: int
    calibration: Literal["NAO_CALIBRADO", "CALIBRADO"]
    regime: str
    data: DataMeta
    strategy_version: str
    model_version: str
    history: list[HistoryEntry]

    @classmethod
    def from_row(cls, s: Signal) -> SignalOut:
        return cls(
            id=s.public_id, symbol=s.symbol, direction=s.direction, strategy=s.strategy,  # type: ignore[arg-type]
            status=s.status, timestamp=s.issued_at, expires_at=s.expires_at,  # type: ignore[arg-type]
            reference_price=float(s.reference_price), stop=float(s.stop), targets=[float(t) for t in s.targets],
            risk_reward=float(s.risk_reward), confirmation=s.confirmation, invalidation=s.invalidation,
            score=s.score, calibration=s.calibration, regime=s.regime,  # type: ignore[arg-type]
            data=DataMeta(source=s.snapshot.source, mode=s.snapshot.mode, quality=s.snapshot.quality,  # type: ignore[arg-type]
                          as_of=s.snapshot.as_of),
            strategy_version=s.strategy_version, model_version=s.model_version,
            history=[HistoryEntry(at=c.changed_at, status=c.to_status, note=c.note) for c in s.changes],  # type: ignore[arg-type]
        )


class SignalsResponse(Camel):
    data: list[SignalOut]
    meta: DataMeta
    total: int


class GateReason(Camel):
    code: str
    message: str


class DataStatus(Camel):
    symbol: Symbol
    stale: bool
    signals_allowed: bool
    reasons: list[GateReason]
    meta: DataMeta | None
    age_seconds: float | None
    max_age_seconds: int


class DataStatusResponse(Camel):
    data: list[DataStatus]
    clock: datetime


class BlockOut(Camel):
    id: int
    symbol: str
    reasons: list[GateReason]
    source: str
    mode: str
    quality: str
    data_as_of: datetime | None
    evaluated_at: datetime
    attempts: int


class EvaluateResponse(Camel):
    symbol: Symbol
    allowed: bool
    reasons: list[GateReason]
    created: list[str]
    changed: list[str]


class Health(Camel):
    status: Literal["ok", "degraded"]
    database: Literal["ok", "error"]
    data_mode: str
    version: str


class SimState(Camel):
    clock: datetime
    stalled_seconds: float
    exhausted: bool
    controls_enabled: bool


class AdvanceRequest(Camel):
    bars: int = 1


class StallRequest(Camel):
    seconds: int


class AnalysisUsage(Camel):
    input_tokens: int
    output_tokens: int
    cost_usd: float | None


class AnalysisRequest(Camel):
    refresh: bool = False


class AnalysisOut(Camel):
    """Explicação gerada por IA. Não é sinal, não é probabilidade, não é recomendação."""

    id: int | None
    signal_id: str
    status: str
    provider: str
    model: str
    served_model: str | None
    prompt_version: str
    requested_at: datetime
    data_as_of: datetime | None
    explanation: dict[str, object] | None
    warnings: list[str]
    error: str | None
    usage: AnalysisUsage
    latency_ms: int
    cached: bool
    disclaimer: str = (
        "Explicação gerada por IA a partir dos dados do motor quantitativo. Não altera o sinal, não é "
        "probabilidade de lucro e não é recomendação."
    )


class AiModelUsage(Camel):
    provider: str
    model: str
    analyses: int
    cost_usd: float
    input_tokens: int
    output_tokens: int


class AiStatus(Camel):
    enabled: bool
    provider: str
    model: str
    prompt_version: str
    breaker_open: bool
    max_per_minute: int
    # totais do fornecedor ativo
    analyses: int
    cost_usd: float
    input_tokens: int
    output_tokens: int
    # orçamento (None = sem teto) e custo desconhecido bloqueia chamadas
    budget_usd: float | None
    remaining_usd: float | None
    daily_budget_usd: float | None
    spent_today_usd: float
    price_configured: bool
    rejected_stored: int  # só a contagem: o conteúdo rejeitado nunca é exposto pela API
    rejected_retention_days: int
    by_model: list[AiModelUsage]
