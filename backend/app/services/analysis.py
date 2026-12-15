"""Serviço de análise por IA. Fica FORA de `app.ai` de propósito: é ele que lê o banco/motor e entrega à IA
uma cópia imutável. Nada aqui altera sinais, indicadores, parâmetros ou o Risk Engine; só grava em `ai_analyses`.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai import client as aic
from app.ai.client import AIClient, AnalysisResult
from app.ai.pricing import estimate_cost_usd
from app.ai.prompt import PROMPT_VERSION
from app.ai.schemas import AnalysisInput, DataFacts, MarketFacts, SignalFacts, StateChange
from app.db.models import AiAnalysis, Signal
from app.quant import indicators as ind
from app.quant.regime import classify_regime
from app.services.runner import Runner

UNAVAILABLE_INFO = (
    "notícias e comunicados",
    "calendário econômico e eventos macro",
    "livro de ofertas e fluxo de ordens",
    "correlação com outros ativos",
    "dados reais de mercado (a fonte é simulada)",
)
OPENING_BARS = 6  # 30 min em candles de 5m


class RateLimited(Exception):
    pass


class SlidingLimiter:
    def __init__(self, per_minute: int, clock: Any = time.monotonic) -> None:
        self.per_minute, self._clock, self._hits = per_minute, clock, deque[float]()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        with self._lock:
            now = self._clock()
            while self._hits and now - self._hits[0] > 60:
                self._hits.popleft()
            if len(self._hits) >= self.per_minute:
                raise RateLimited
            self._hits.append(now)


def _last(series: list[float | None]) -> float | None:
    return next((v for v in reversed(series) if v is not None), None)


def _r(v: float | None, n: int = 2) -> float | None:
    return None if v is None else round(float(v), n)


def build_market(runner: Runner, symbol: str) -> tuple[MarketFacts, DataFacts]:
    c5, _ = runner.analyse(symbol)
    prov = runner.provider.provenance(symbol)
    dec = runner.decision(symbol)
    data = DataFacts(
        source=prov.source if prov else "indisponível", mode=prov.mode.value if prov else "SIMULATED",
        quality=prov.quality.value if prov else "UNVERIFIED", as_of=prov.as_of.isoformat() if prov else None,
        signals_allowed=dec.allowed, gate_reasons=tuple(r["message"] for r in dec.reasons),
    )
    if not c5:
        return MarketFacts(), data
    closes = [c["close"] for c in c5]
    day = (c5[-1]["time"] - 3 * 3600) // 86400
    today = [c for c in c5 if (c["time"] - 3 * 3600) // 86400 == day]
    opening = today[:OPENING_BARS] if len(today) >= OPENING_BARS else []
    vols = [c["volume"] for c in c5[-21:-1]]
    vwap_today = _last(ind.vwap(today)) if today else None
    reg = classify_regime(c5[-200:])
    market = MarketFacts(
        as_of=data.as_of, last_close=_r(closes[-1]), ema9=_r(_last(ind.ema(closes, 9))),
        ema21=_r(_last(ind.ema(closes, 21))), rsi14=_r(_last(ind.rsi(closes, 14))),
        atr14=_r(_last(ind.atr(c5))), vwap=_r(vwap_today),
        session_high=_r(max(c["high"] for c in today)) if today else None,
        session_low=_r(min(c["low"] for c in today)) if today else None,
        opening_range_high=_r(max(c["high"] for c in opening)) if opening else None,
        opening_range_low=_r(min(c["low"] for c in opening)) if opening else None,
        volume_ratio=_r(c5[-1]["volume"] / (sum(vols) / len(vols))) if vols and sum(vols) > 0 else None,
        efficiency_ratio=_r(reg["efficiency_ratio"], 3), volatility_ratio=_r(reg["volatility_ratio"], 3),
        regime_now=reg["regime"],
    )
    return market, data


def build_input(row: Signal, market: MarketFacts, data: DataFacts) -> AnalysisInput:
    sig = SignalFacts(
        id=row.public_id, symbol=row.symbol, direction=row.direction, status=row.status,
        strategy=row.strategy, strategy_version=row.strategy_version, model_version=row.model_version,
        issued_at=row.issued_at.isoformat(), reference_price=float(row.reference_price), stop=float(row.stop),
        targets=tuple(float(t) for t in row.targets), risk_reward=float(row.risk_reward), score=row.score,
        calibration=row.calibration, regime=row.regime, confirmation=tuple(row.confirmation),
        invalidation=tuple(row.invalidation),
        history=tuple(StateChange(at=c.changed_at.isoformat(), status=c.to_status, note=c.note) for c in row.changes),
    )
    return AnalysisInput(signal=sig, market=market, data=data, unavailable=UNAVAILABLE_INFO)


def input_hash(inp: AnalysisInput) -> str:
    return hashlib.sha256(json.dumps(inp.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()


@dataclass
class Outcome:
    row: AiAnalysis
    cached: bool


class AnalysisService:
    def __init__(self, runner: Runner, ai: AIClient, per_minute: int) -> None:
        self.runner, self.ai = runner, ai
        self.limiter = SlidingLimiter(per_minute)

    def latest(self, db: Session, signal_id: int) -> AiAnalysis | None:
        return db.scalar(select(AiAnalysis).where(AiAnalysis.signal_id == signal_id)
                         .order_by(AiAnalysis.id.desc()).limit(1))

    def run(self, db: Session, row: Signal, refresh: bool = False) -> Outcome:
        market, data = build_market(self.runner, row.symbol)
        inp = build_input(row, market, data)
        digest = input_hash(inp)
        if not refresh:
            hit = db.scalar(select(AiAnalysis).where(
                AiAnalysis.signal_id == row.id, AiAnalysis.input_hash == digest, AiAnalysis.status == aic.OK,
                AiAnalysis.prompt_version == PROMPT_VERSION, AiAnalysis.model == self.ai.model,
            ).order_by(AiAnalysis.id.desc()).limit(1))
            if hit:
                return Outcome(hit, True)
        if not self.ai.enabled:
            res = self.ai.analyze(inp)  # DESABILITADA: não grava (não houve consulta)
            return Outcome(self._transient(row, inp, digest, res), False)
        self.limiter.acquire()
        res = self.ai.analyze(inp)
        if res.status == aic.CIRCUIT_OPEN:  # nada foi enviado à API
            return Outcome(self._transient(row, inp, digest, res), False)
        return Outcome(self._store(db, row, inp, digest, res), False)

    @staticmethod
    def _merge_missing(inp: AnalysisInput, res: AnalysisResult) -> dict[str, Any] | None:
        if res.explanation is None:
            return None
        out = res.explanation.model_dump()
        server = [f"{x} (não fornecido à IA)" for x in inp.unavailable]
        server += [f"{x} (indicador indisponível)" for x in inp.missing_market_fields()]
        out["missing_information"] = server + [m for m in out["missing_information"] if m not in server]
        return out

    def _build(self, row: Signal, inp: AnalysisInput, digest: str, res: AnalysisResult) -> AiAnalysis:
        cost = estimate_cost_usd(res.served_model or res.model, res.input_tokens, res.output_tokens)
        return AiAnalysis(
            signal_id=row.id, status=res.status, model=res.model, served_model=res.served_model,
            prompt_version=res.prompt_version, requested_at=datetime.now(UTC),
            data_as_of=datetime.fromisoformat(inp.data.as_of) if inp.data.as_of else None,
            input_hash=digest, input_json=inp.model_dump(mode="json"), result_json=self._merge_missing(inp, res),
            warnings=res.warnings, error_message=res.error_message, stop_reason=res.stop_reason,
            input_tokens=res.input_tokens, output_tokens=res.output_tokens,
            cost_usd=Decimal(str(cost)) if cost is not None else None, latency_ms=res.latency_ms,
        )

    def _transient(self, row: Signal, inp: AnalysisInput, digest: str, res: AnalysisResult) -> AiAnalysis:
        return self._build(row, inp, digest, res)

    def _store(self, db: Session, row: Signal, inp: AnalysisInput, digest: str, res: AnalysisResult) -> AiAnalysis:
        a = self._build(row, inp, digest, res)
        db.add(a)
        db.commit()
        return a

    def totals(self, db: Session) -> dict[str, Any]:
        n, cost, tin, tout = db.execute(select(
            func.count(), func.coalesce(func.sum(AiAnalysis.cost_usd), 0),
            func.coalesce(func.sum(AiAnalysis.input_tokens), 0), func.coalesce(func.sum(AiAnalysis.output_tokens), 0),
        )).one()
        return {"analyses": n, "cost_usd": float(cost), "input_tokens": int(tin), "output_tokens": int(tout)}
