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
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any, cast

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

if TYPE_CHECKING:
    from sqlalchemy.engine import CursorResult

from app.ai import result as aic
from app.ai.budget import BudgetPolicy, check_budget, worst_case_cost_usd
from app.ai.pricing import Overrides, estimate_cost_usd, prices_for
from app.ai.prompt import PROMPT_VERSION
from app.ai.provider import AnalysisProvider
from app.ai.redact import redact
from app.ai.result import AnalysisResult
from app.ai.schemas import AnalysisInput, DataFacts, MarketFacts, SignalFacts, StateChange
from app.db.models import AiAnalysis, AiRejectedOutput, Signal
from app.quant import indicators as ind
from app.quant.regime import classify_regime
from app.services.runner import Runner

# Tipos de informação que o produto não fornece à IA. Quando a fonte é simulada, a ausência de dado real é declarada.
UNAVAILABLE_INFO = (
    "notícias e comunicados",
    "calendário econômico e eventos macro",
    "livro de ofertas e fluxo de ordens",
    "correlação com outros ativos",
)
SIMULATED_NOTE = "dados reais de mercado (a fonte é simulada)"
MODEL_MISSING_KEY = "model_missing_information"  # lista original do modelo: só auditoria, nunca exibida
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
    unavailable = (*UNAVAILABLE_INFO, SIMULATED_NOTE) if data.mode == "SIMULATED" else UNAVAILABLE_INFO
    return AnalysisInput(signal=sig, market=market, data=data, unavailable=unavailable)


def official_missing(inp: AnalysisInput) -> list[str]:
    """Lista OFICIAL de informações ausentes: montada pelo servidor, sem depender do modelo."""
    items = [x[:1].upper() + x[1:] for x in inp.unavailable]
    items += [f"Dado indisponível: {lbl}" for lbl in inp.missing_market_fields()]
    return list(dict.fromkeys(items))


def input_hash(inp: AnalysisInput) -> str:
    return hashlib.sha256(json.dumps(inp.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()


@dataclass
class Outcome:
    row: AiAnalysis
    cached: bool


class AnalysisService:
    def __init__(
        self, runner: Runner, ai: AnalysisProvider, per_minute: int,
        budget: BudgetPolicy | None = None, price_overrides: Overrides | None = None,
        store_rejected: bool = True, rejected_retention_days: int = 7,
    ) -> None:
        self.runner, self.ai = runner, ai
        self.limiter = SlidingLimiter(per_minute)
        self.budget = budget or BudgetPolicy(total_usd=None)
        self.overrides = price_overrides or {}
        self.store_rejected, self.retention = store_rejected, timedelta(days=max(1, rejected_retention_days))
        self._reserved = 0.0  # custo pior-caso das chamadas em andamento (evita estourar com pedidos simultâneos)
        self._lock = threading.Lock()

    # ---- orçamento ----
    def prices(self) -> tuple[float, float] | None:
        return prices_for(self.ai.name, self.ai.model, self.overrides)

    def worst_case(self, inp: AnalysisInput) -> float | None:
        return worst_case_cost_usd(self.prices(), self.ai.estimate_input_tokens(inp), self.ai.max_tokens)

    def spent(self, db: Session) -> tuple[float, float]:
        """(acumulado, hoje UTC) do fornecedor ativo, somando todos os modelos."""
        day = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        base = select(func.coalesce(func.sum(AiAnalysis.cost_usd), 0)).where(AiAnalysis.provider == self.ai.name)
        return float(db.scalar(base) or 0), float(db.scalar(base.where(AiAnalysis.requested_at >= day)) or 0)

    def _reserve(self, db: Session, inp: AnalysisInput) -> tuple[str | None, float]:
        worst = self.worst_case(inp)
        with self._lock:
            total, today = self.spent(db)
            blocked = check_budget(self.budget, worst, total, today, self._reserved)
            if blocked is None and worst is not None:
                self._reserved += worst
            return blocked, worst or 0.0

    def _release(self, amount: float) -> None:
        with self._lock:
            self._reserved = max(0.0, self._reserved - amount)

    def latest(self, db: Session, signal_id: int) -> AiAnalysis | None:
        return db.scalar(select(AiAnalysis).where(AiAnalysis.signal_id == signal_id)
                         .order_by(AiAnalysis.id.desc()).limit(1))

    def run(self, db: Session, row: Signal, refresh: bool = False) -> Outcome:
        market, data = build_market(self.runner, row.symbol)
        inp = build_input(row, market, data)
        digest = input_hash(inp)
        if not refresh:
            hit = db.scalar(select(AiAnalysis).where(
                AiAnalysis.signal_id == row.id, AiAnalysis.provider == self.ai.name, AiAnalysis.input_hash == digest,
                AiAnalysis.status == aic.OK,
                AiAnalysis.prompt_version == PROMPT_VERSION, AiAnalysis.model == self.ai.model,
            ).order_by(AiAnalysis.id.desc()).limit(1))
            if hit:
                return Outcome(hit, True)
        if not self.ai.enabled:
            res = self.ai.analyze(inp)  # DESABILITADA: não grava (não houve consulta)
            return Outcome(self._transient(row, inp, digest, res), False)
        if self.ai.breaker_open:  # nada será enviado: não gasta cota nem orçamento
            return Outcome(self._transient(row, inp, digest, self.ai.analyze(inp)), False)
        blocked, _ = self._reserve(db, inp)  # pré-cheque: custo desconhecido ou orçamento estourado ⇒ não chama
        if blocked is not None:
            res = AnalysisResult(status=blocked, model=self.ai.model, provider=self.ai.name,
                                 error_message=aic.FAILURE_MESSAGES[blocked])
            return Outcome(self._transient(row, inp, digest, res), False)
        worst = self.worst_case(inp) or 0.0
        try:
            self.limiter.acquire()
            res = self.ai.analyze(inp)
            if res.status == aic.CIRCUIT_OPEN:
                return Outcome(self._transient(row, inp, digest, res), False)
            return Outcome(self._store(db, row, inp, digest, res), False)
        finally:
            self._release(worst)

    @staticmethod
    def _merge_missing(inp: AnalysisInput, res: AnalysisResult) -> dict[str, Any] | None:
        """O servidor é a fonte oficial: a lista do modelo é substituída (nunca somada) e guardada só para auditoria."""
        if res.explanation is None:
            return None
        out = res.explanation.model_dump()
        out[MODEL_MISSING_KEY] = out["missing_information"]
        out["missing_information"] = official_missing(inp)
        return out

    def _build(self, row: Signal, inp: AnalysisInput, digest: str, res: AnalysisResult) -> AiAnalysis:
        prices = prices_for(res.provider, res.model, self.overrides) or prices_for(
            res.provider, res.served_model or "", self.overrides)
        cost = estimate_cost_usd(res.model, res.input_tokens, res.output_tokens, prices) if prices else None
        return AiAnalysis(
            signal_id=row.id, status=res.status, provider=res.provider, model=res.model,
            usage_json=res.usage_raw or None,
            price_in_per_mtok=Decimal(str(prices[0])) if prices else None,
            price_out_per_mtok=Decimal(str(prices[1])) if prices else None, served_model=res.served_model,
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
        db.flush()
        self.purge_expired(db)
        if res.rejected is not None and self.store_rejected:  # diagnóstico controlado; nunca vai para a API
            db.add(AiRejectedOutput(
                analysis_id=a.id, expires_at=datetime.now(UTC) + self.retention,
                content_json=redact(res.rejected.model_dump()), violations=redact(res.violation_details),
            ))
        db.commit()
        return a

    @staticmethod
    def purge_expired(db: Session) -> int:
        """Retenção: apaga somente o que já passou de `expires_at` (o trigger recusa o resto)."""
        res = cast("CursorResult[Any]", db.execute(delete(AiRejectedOutput).where(AiRejectedOutput.expires_at <= func.now())))
        return int(res.rowcount or 0)

    def rejected_count(self, db: Session) -> int:
        return int(db.scalar(select(func.count()).select_from(AiRejectedOutput)) or 0)

    def totals(self, db: Session) -> dict[str, Any]:
        """Totais do fornecedor ativo + quebra por fornecedor e modelo."""
        rows = db.execute(select(
            AiAnalysis.provider, AiAnalysis.model, func.count(),
            func.coalesce(func.sum(AiAnalysis.cost_usd), 0),
            func.coalesce(func.sum(AiAnalysis.input_tokens), 0), func.coalesce(func.sum(AiAnalysis.output_tokens), 0),
        ).group_by(AiAnalysis.provider, AiAnalysis.model).order_by(AiAnalysis.provider, AiAnalysis.model)).all()
        by_model = [{"provider": p, "model": m, "analyses": n, "cost_usd": float(c), "input_tokens": int(i),
                     "output_tokens": int(o)} for p, m, n, c, i, o in rows]
        mine = [r for r in by_model if r["provider"] == self.ai.name]
        spent, today = self.spent(db)
        remaining = None if self.budget.total_usd is None else max(0.0, round(self.budget.total_usd - spent, 6))
        return {
            "analyses": sum(r["analyses"] for r in mine), "cost_usd": spent,
            "input_tokens": sum(r["input_tokens"] for r in mine), "output_tokens": sum(r["output_tokens"] for r in mine),
            "spent_today_usd": today, "remaining_usd": remaining, "by_model": by_model,
        }
