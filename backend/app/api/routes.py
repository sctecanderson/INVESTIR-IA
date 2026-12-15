"""Endpoints REST. Somente leitura de dados/sinais; NÃO existe rota de ordens."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any, cast

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from pydantic.alias_generators import to_camel
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.ai.prompt import PROMPT_VERSION
from app.api import schemas as s
from app.data_providers.simulated import PARAMS, SESSION_MINUTES, SimulatedProvider
from app.db.models import AiAnalysis, Signal, SignalBlock
from app.domain.provenance import DataProvenance
from app.quant import indicators as ind
from app.quant.aggregate import aggregate
from app.quant.regime import classify_regime
from app.services.analysis import MODEL_MISSING_KEY, AnalysisService, RateLimited
from app.services.runner import Runner

VERSION = "0.2.0"
router = APIRouter(prefix="/api/v1")

NAMES = {"WIN": "Mini-índice", "WDO": "Mini-dólar"}
DECIMALS = {"WIN": 0, "WDO": 1}


def get_runner(request: Request) -> Runner:
    return cast(Runner, request.app.state.runner)


def get_db(runner: Runner = Depends(get_runner)) -> Iterator[Session]:
    with runner.sessions() as db:
        yield db


def _meta(runner: Runner, symbol: str) -> s.DataMeta:
    p = runner.provider.provenance(symbol)
    if p is None:
        raise HTTPException(503, "Sem dados disponíveis")
    return _meta_from(p)


def _meta_from(p: DataProvenance) -> s.DataMeta:
    return s.DataMeta(source=p.source, mode=p.mode.value, quality=p.quality.value, as_of=p.as_of)


@router.get("/health", response_model=s.Health)
def health(request: Request, runner: Runner = Depends(get_runner)) -> s.Health:
    try:
        with runner.sessions() as db:
            db.execute(text("SELECT 1"))
        db_ok = "ok"
    except Exception:
        db_ok = "error"
    return s.Health(status="ok" if db_ok == "ok" else "degraded", database=db_ok,  # type: ignore[arg-type]
                    data_mode=runner.provider.mode.value, version=VERSION)


@router.get("/instruments")
def instruments() -> list[dict[str, Any]]:
    from app.quant.engine import SPECS

    return [{"symbol": k, "name": NAMES[k], "contract": f"{k}FUT (contínuo, simulado)", "tick": v.tick,
             "pointValue": v.point_value, "decimals": DECIMALS[k]} for k, v in SPECS.items()]


@router.get("/candles", response_model=s.CandlesResponse)
def candles(symbol: s.Symbol, timeframe: s.Timeframe = "5m", limit: int = Query(1000, ge=1, le=5000),
            runner: Runner = Depends(get_runner)) -> s.CandlesResponse:
    c1 = runner.provider.candles_1m(symbol)
    c = aggregate(c1, s.TF_MINUTES[timeframe], complete_only=False)[-limit:]
    return s.CandlesResponse(data=[s.Candle(**x) for x in c], meta=_meta(runner, symbol))


@router.get("/quotes", response_model=s.QuotesResponse)
def quotes(runner: Runner = Depends(get_runner)) -> s.QuotesResponse:
    out: list[s.Quote] = []
    for sym in runner.provider.symbols():
        c = runner.provider.candles_1m(sym)
        last_day = c[-SESSION_MINUTES:] if len(c) >= SESSION_MINUTES else c
        key = (last_day[-1]["time"] - 3 * 3600) // 86400
        today = [x for x in last_day if (x["time"] - 3 * 3600) // 86400 == key]
        before = [x for x in c if (x["time"] - 3 * 3600) // 86400 < key]
        prev_close = before[-1]["close"] if before else today[0]["open"]
        out.append(s.Quote(symbol=sym, name=NAMES[sym], last=today[-1]["close"], prev_close=prev_close,
                           high=max(x["high"] for x in today), low=min(x["low"] for x in today),
                           volume=sum(x["volume"] for x in today), decimals=DECIMALS[sym]))
    return s.QuotesResponse(data=out, meta=_meta(runner, "WIN"))


@router.get("/market/conditions", response_model=s.ConditionsResponse)
def conditions(runner: Runner = Depends(get_runner)) -> s.ConditionsResponse:
    out: list[s.Condition] = []
    for sym in runner.provider.symbols():
        c5 = aggregate(runner.provider.candles_1m(sym)[-3 * SESSION_MINUTES :], 5)
        r = classify_regime(c5[-200:])
        a = next((v for v in reversed(ind.atr(c5)) if v is not None), None)
        c1 = runner.provider.candles_1m(sym)
        today_vol = sum(x["volume"] for x in c1[-SESSION_MINUTES:])
        prior = sum(x["volume"] for x in c1[:-SESSION_MINUTES]) / max(1, (len(c1) - SESSION_MINUTES) / SESSION_MINUTES)
        out.append(s.Condition(symbol=sym, regime=r["regime"], efficiency_ratio=r["efficiency_ratio"],
                               volatility_ratio=r["volatility_ratio"], atr=a,
                               atr_pct=(a / c5[-1]["close"] * 100) if a and c5 else None,
                               volume_vs_avg=today_vol / prior if prior > 0 else None))
    return s.ConditionsResponse(data=out, meta=_meta(runner, "WIN"))


def _signals_query(symbol: str | None, status: list[str] | None) -> Any:
    q = select(Signal)
    if symbol:
        q = q.where(Signal.symbol == symbol)
    if status:
        q = q.where(Signal.status.in_(status))
    return q


@router.get("/signals", response_model=s.SignalsResponse)
def signals_active(symbol: s.Symbol | None = None, db: Session = Depends(get_db),
                   runner: Runner = Depends(get_runner)) -> s.SignalsResponse:
    q = _signals_query(symbol, ["WATCHING", "BUY", "SELL"]).order_by(Signal.issued_at.desc(), Signal.id.desc())
    rows = list(db.scalars(q))
    return s.SignalsResponse(data=[s.SignalOut.from_row(r) for r in rows], total=len(rows), meta=_meta(runner, "WIN"))


@router.get("/signals/history", response_model=s.SignalsResponse)
def signals_history(symbol: s.Symbol | None = None, status: list[s.Status] | None = Query(None),
                    limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
                    db: Session = Depends(get_db), runner: Runner = Depends(get_runner)) -> s.SignalsResponse:
    base = _signals_query(symbol, list(status) if status else None)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(base.order_by(Signal.issued_at.desc(), Signal.id.desc()).limit(limit).offset(offset))
    return s.SignalsResponse(data=[s.SignalOut.from_row(r) for r in rows], total=total, meta=_meta(runner, "WIN"))


@router.get("/signals/{public_id}", response_model=s.SignalOut)
def signal_detail(public_id: str, db: Session = Depends(get_db)) -> s.SignalOut:
    row = db.scalar(select(Signal).where(Signal.public_id == public_id))
    if row is None:
        raise HTTPException(404, "Sinal não encontrado")
    return s.SignalOut.from_row(row)


def get_ai(request: Request) -> AnalysisService:
    return cast(AnalysisService, request.app.state.ai)


def _camel_keys(d: dict[str, Any] | None) -> dict[str, Any] | None:
    # a lista de ausências devolvida pelo modelo fica só na auditoria: o que a API expõe é a lista do servidor
    return None if d is None else {to_camel(k): v for k, v in d.items() if k != MODEL_MISSING_KEY}


def _analysis_out(a: AiAnalysis, public_id: str, cached: bool) -> s.AnalysisOut:
    return s.AnalysisOut(
        id=a.id, signal_id=public_id, status=a.status, provider=a.provider, model=a.model, served_model=a.served_model,
        prompt_version=a.prompt_version, requested_at=a.requested_at, data_as_of=a.data_as_of,
        explanation=_camel_keys(a.result_json), warnings=list(a.warnings or []), error=a.error_message,
        usage=s.AnalysisUsage(input_tokens=a.input_tokens, output_tokens=a.output_tokens,
                              cost_usd=float(a.cost_usd) if a.cost_usd is not None else None),
        latency_ms=a.latency_ms, cached=cached,
    )


def _signal_or_404(db: Session, public_id: str) -> Signal:
    row = db.scalar(select(Signal).where(Signal.public_id == public_id))
    if row is None:
        raise HTTPException(404, "Sinal não encontrado")
    return row


@router.get("/ai/status", response_model=s.AiStatus)
def ai_status(db: Session = Depends(get_db), ai: AnalysisService = Depends(get_ai),
              runner: Runner = Depends(get_runner)) -> s.AiStatus:
    t = ai.totals(db)
    return s.AiStatus(
        enabled=ai.ai.enabled, provider=ai.ai.name, model=ai.ai.model, prompt_version=PROMPT_VERSION,
        breaker_open=ai.ai.breaker_open, max_per_minute=ai.limiter.per_minute,
        analyses=t["analyses"], cost_usd=t["cost_usd"], input_tokens=t["input_tokens"],
        output_tokens=t["output_tokens"], budget_usd=ai.budget.total_usd, remaining_usd=t["remaining_usd"],
        daily_budget_usd=ai.budget.daily_usd, spent_today_usd=t["spent_today_usd"],
        price_configured=ai.prices() is not None, rejected_stored=ai.rejected_count(db),
        rejected_retention_days=ai.retention.days,
        by_model=[s.AiModelUsage(**{k: v for k, v in r.items()}) for r in t["by_model"]],
    )


@router.get("/signals/{public_id}/analysis", response_model=s.AnalysisOut | None)
def analysis_latest(public_id: str, db: Session = Depends(get_db),
                    ai: AnalysisService = Depends(get_ai)) -> s.AnalysisOut | None:
    """Última análise já gravada (não chama a API paga)."""
    row = _signal_or_404(db, public_id)
    a = ai.latest(db, row.id)
    return _analysis_out(a, public_id, True) if a else None


@router.post("/signals/{public_id}/analysis", response_model=s.AnalysisOut)
async def analysis_create(public_id: str, body: s.AnalysisRequest | None = None,
                          db: Session = Depends(get_db), ai: AnalysisService = Depends(get_ai)) -> s.AnalysisOut:
    """Pede explicação à IA. Somente leitura sobre o sinal; falha da IA nunca afeta o motor."""
    row = _signal_or_404(db, public_id)
    try:
        out = await asyncio.to_thread(ai.run, db, row, bool(body and body.refresh))
    except RateLimited:
        raise HTTPException(429, "Limite de análises por minuto atingido; aguarde.") from None
    return _analysis_out(out.row, public_id, out.cached)


@router.get("/signals-blocked", response_model=list[s.BlockOut])
def blocked(limit: int = Query(50, ge=1, le=200), db: Session = Depends(get_db)) -> list[s.BlockOut]:
    rows = db.scalars(select(SignalBlock).order_by(SignalBlock.id.desc()).limit(limit))
    return [s.BlockOut.model_validate(r) for r in rows]


@router.get("/data/status", response_model=s.DataStatusResponse)
def data_status(runner: Runner = Depends(get_runner)) -> s.DataStatusResponse:
    now = runner.provider.now()
    out: list[s.DataStatus] = []
    for sym in runner.provider.symbols():
        d = runner.decision(sym)
        p = runner.provider.provenance(sym)
        out.append(s.DataStatus(
            symbol=sym, stale="DADOS_DESATUALIZADOS" in d.codes, signals_allowed=d.allowed,  # type: ignore[arg-type]
            reasons=[s.GateReason(**r) for r in d.reasons], meta=_meta_from(p) if p else None,
            age_seconds=(now - p.as_of).total_seconds() if p else None,
            max_age_seconds=runner.settings.data_max_age_s,
        ))
    return s.DataStatusResponse(data=out, clock=now)


@router.post("/signals/evaluate", response_model=list[s.EvaluateResponse])
async def evaluate_now(request: Request, runner: Runner = Depends(get_runner)) -> list[s.EvaluateResponse]:
    """Roda o motor sobre os dados atuais (sempre atrás do gate). Não envia ordens."""
    out: list[s.EvaluateResponse] = []
    for sym in runner.provider.symbols():
        res, events = await asyncio.to_thread(runner.evaluate, sym)
        await request.app.state.hub.broadcast(events)
        out.append(s.EvaluateResponse(
            symbol=sym, allowed=res.decision.allowed,  # type: ignore[arg-type]
            reasons=[s.GateReason(**r) for r in res.decision.reasons],
            created=[x.public_id for x in res.created], changed=[x.public_id for x, _ in res.changed]))
    return out


# ---------------- controle do simulador (somente desenvolvimento) ----------------
def _sim(request: Request) -> SimulatedProvider:
    runner = get_runner(request)
    if not runner.settings.sim_controls or not isinstance(runner.provider, SimulatedProvider):
        raise HTTPException(404, "Controles do simulador desabilitados")
    return runner.provider


def _state(request: Request) -> s.SimState:
    p = _sim(request)
    return s.SimState(clock=p.now(), stalled_seconds=p.stalled_for.total_seconds(), exhausted=p.exhausted,
                      controls_enabled=True)


@router.get("/simulation", response_model=s.SimState)
def sim_state(request: Request) -> s.SimState:
    return _state(request)


@router.post("/simulation/advance", response_model=s.SimState)
async def sim_advance(body: s.AdvanceRequest, request: Request) -> s.SimState:
    from app.services.ticker import step

    p = _sim(request)
    if not 1 <= body.bars <= 540:
        raise HTTPException(422, "bars deve estar entre 1 e 540")
    for _ in range(body.bars):
        await step(request.app, advance=True, evaluate=_ == body.bars - 1)
    return s.SimState(clock=p.now(), stalled_seconds=p.stalled_for.total_seconds(), exhausted=p.exhausted,
                      controls_enabled=True)


@router.post("/simulation/stall", response_model=s.SimState)
async def sim_stall(body: s.StallRequest, request: Request) -> s.SimState:
    from app.services.ticker import step

    p = _sim(request)
    p.stall(body.seconds)
    await step(request.app, advance=False, evaluate=True)
    return _state(request)


@router.post("/simulation/reset", response_model=s.SimState)
def sim_reset(request: Request) -> s.SimState:
    _sim(request).reset()
    return _state(request)


# ---------------- WebSocket ----------------
@router.websocket("/ws/stream")
async def stream(ws: WebSocket) -> None:
    runner: Runner = ws.app.state.runner
    origin = ws.headers.get("origin")
    if origin is not None and origin not in runner.settings.cors_origins:
        await ws.close(code=1008)  # origem não autorizada
        return
    hub = ws.app.state.hub
    await hub.connect(ws)
    try:
        await ws.send_json({
            "type": "hello", "serverTime": datetime.now(UTC).isoformat(),
            "mode": runner.provider.mode.value, "symbols": runner.provider.symbols(),
        })
        while True:
            msg = await ws.receive_text()
            if msg == "ping":
                await ws.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        await hub.disconnect(ws)


_ = PARAMS  # (mantém import usado por extensões futuras)
