"""Persistência e ciclo de vida de sinais. Só atua com dados aprovados pelo gate."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import DataSnapshot, Signal, SignalBlock, SignalStateChange
from app.domain.provenance import DataProvenance
from app.guards.gate import GateDecision, evaluate_gate
from app.guards.validation import Issue
from app.quant.engine import MODEL_VERSION, SignalDraft, evaluate
from app.quant.indicators import Candle

OPEN = ("WATCHING", "BUY", "SELL")


@dataclass
class ProcessResult:
    decision: GateDecision
    created: list[Signal] = field(default_factory=list)
    changed: list[tuple[Signal, SignalStateChange]] = field(default_factory=list)


def get_or_create_snapshot(db: Session, symbol: str, p: DataProvenance, issues: list[Issue]) -> DataSnapshot:
    row = db.scalar(
        select(DataSnapshot).where(
            DataSnapshot.symbol == symbol, DataSnapshot.source == p.source,
            DataSnapshot.mode == p.mode.value, DataSnapshot.as_of == p.as_of,
        )
    )
    if row:
        return row
    row = DataSnapshot(
        symbol=symbol, source=p.source, mode=p.mode.value, quality=p.quality.value,
        as_of=p.as_of, validation_issues=[i.as_dict() for i in issues],
    )
    db.add(row)
    db.flush()
    return row


def _record_block(db: Session, symbol: str, p: DataProvenance | None, d: GateDecision, now: datetime) -> None:
    """Auditoria de bloqueios; agrupa repetições idênticas em `attempts`."""
    last = db.scalar(select(SignalBlock).where(SignalBlock.symbol == symbol).order_by(SignalBlock.id.desc()).limit(1))
    codes = sorted(d.codes)
    if last and sorted(r["code"] for r in last.reasons) == codes and (p is None or last.data_as_of == p.as_of):
        last.attempts += 1
        last.evaluated_at = now
        return
    db.add(SignalBlock(
        symbol=symbol, reasons=d.reasons, source=p.source if p else "(ausente)",
        mode=p.mode.value if p else "SIMULATED", quality=p.quality.value if p else "UNVERIFIED",
        data_as_of=p.as_of if p else None, evaluated_at=now,
    ))


def process(
    db: Session, symbol: str, candles_5m: list[Candle], provenance: DataProvenance | None,
    issues: list[Issue], now: datetime, max_age: timedelta, ttl: timedelta,
) -> ProcessResult:
    """Gate → ciclo de vida dos sinais abertos → novos sinais. Tudo numa transação."""
    decision = evaluate_gate(provenance, issues, len(candles_5m), now, max_age)
    result = ProcessResult(decision)
    if not decision.allowed or provenance is None:
        _record_block(db, symbol, provenance, decision, now)
        db.commit()
        return result

    snap = get_or_create_snapshot(db, symbol, provenance, issues)
    last = candles_5m[-1]
    as_of = provenance.as_of

    # 1) sinais abertos: invalidação por stop e expiração por tempo
    for sig in db.scalars(select(Signal).where(Signal.symbol == symbol, Signal.status.in_(OPEN))):
        stop = float(sig.stop)
        hit = sig.direction == "COMPRA" and last["close"] < stop or sig.direction == "VENDA" and last["close"] > stop
        if hit:
            prev = sig.status
            sig.status = "INVALIDATED"
            ch = SignalStateChange(signal_id=sig.id, from_status=prev, to_status="INVALIDATED", changed_at=as_of,
                                   note="Preço fechou além do stop técnico", snapshot_id=snap.id)
            db.add(ch)
            result.changed.append((sig, ch))
        elif as_of >= sig.expires_at:
            prev = sig.status
            sig.status = "EXPIRED"
            ch = SignalStateChange(signal_id=sig.id, from_status=prev, to_status="EXPIRED", changed_at=as_of,
                                   note="Janela de validade encerrada", snapshot_id=snap.id)
            db.add(ch)
            result.changed.append((sig, ch))

    # 2) novos sinais / promoções
    for d in evaluate(symbol, candles_5m):
        key = f"{d.symbol}|{d.strategy}|{d.session}"
        existing = db.scalar(select(Signal).where(Signal.dedupe_key == key))
        if existing is None:
            sig = _new_signal(d, key, snap, ttl)
            db.add(sig)
            db.flush()
            ch = SignalStateChange(signal_id=sig.id, from_status=None, to_status=d.status,
                                   changed_at=d.issued_at, note=d.note or "Setup identificado", snapshot_id=snap.id)
            db.add(ch)
            result.created.append(sig)
        elif existing.status == "WATCHING" and d.status in ("BUY", "SELL"):
            _apply(existing, d, snap)
            ch = SignalStateChange(signal_id=existing.id, from_status="WATCHING", to_status=d.status,
                                   changed_at=d.issued_at, note=d.note, snapshot_id=snap.id)
            db.add(ch)
            result.changed.append((existing, ch))
    db.commit()
    for s in result.created:
        db.refresh(s)
    return result


def _apply(sig: Signal, d: SignalDraft, snap: DataSnapshot) -> None:
    sig.status, sig.direction = d.status, d.direction
    sig.reference_price, sig.stop = Decimal(str(d.reference_price)), Decimal(str(d.stop))
    sig.targets, sig.risk_reward = d.targets, Decimal(str(d.risk_reward))
    sig.confirmation, sig.invalidation = d.confirmation, d.invalidation
    sig.score, sig.regime, sig.snapshot_id = d.score, d.regime, snap.id


def _new_signal(d: SignalDraft, key: str, snap: DataSnapshot, ttl: timedelta) -> Signal:
    return Signal(
        dedupe_key=key, symbol=d.symbol, strategy=d.strategy, strategy_version=d.strategy_version,
        model_version=MODEL_VERSION, direction=d.direction, status=d.status, issued_at=d.issued_at,
        expires_at=d.issued_at + ttl, reference_price=Decimal(str(d.reference_price)),
        stop=Decimal(str(d.stop)), targets=d.targets, risk_reward=Decimal(str(d.risk_reward)),
        confirmation=d.confirmation, invalidation=d.invalidation, score=d.score,
        calibration="NAO_CALIBRADO", regime=d.regime, snapshot_id=snap.id,
    )
