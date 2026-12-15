"""Integração motor + gate + PostgreSQL: criação, promoção, invalidação, expiração e bloqueio."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Signal, SignalBlock, SignalStateChange
from app.domain.provenance import DataQuality
from tests.helpers import BASE, TICK, ScriptedProvider, breakout_session, flat_session, history_then


def provider(today_builder: Callable[[], list]) -> ScriptedProvider:  # type: ignore[type-arg]
    return ScriptedProvider({"WIN": history_then("WIN", today_builder())})


def evaluate(c: TestClient) -> dict[str, dict]:  # type: ignore[type-arg]
    r = c.post("/api/v1/signals/evaluate")
    assert r.status_code == 200
    return {x["symbol"]: x for x in r.json()}


def test_breakout_creates_persisted_signal_with_provenance_and_audit_trail(make_client, db: Session) -> None:  # type: ignore[no-untyped-def]
    c = make_client(provider(lambda: breakout_session("WIN", 2)))
    res = evaluate(c)["WIN"]
    assert res["allowed"] is True and res["created"]
    sig = db.scalars(select(Signal).where(Signal.strategy.like("Rompimento%"))).one()
    assert (sig.status, sig.direction) == ("BUY", "COMPRA")
    assert sig.snapshot.source == "Roteiro de teste" and sig.snapshot.mode == "SIMULATED"
    assert sig.model_version.startswith("quant-score") and sig.strategy_version == "1.3.0"
    assert sig.calibration == "NAO_CALIBRADO"
    ch = db.scalars(select(SignalStateChange).where(SignalStateChange.signal_id == sig.id)).all()
    assert [(x.from_status, x.to_status) for x in ch] == [(None, "BUY")]


def test_reevaluating_same_data_is_idempotent(make_client, db: Session) -> None:  # type: ignore[no-untyped-def]
    c = make_client(provider(lambda: breakout_session("WIN", 2)))
    evaluate(c)
    n = len(db.scalars(select(Signal)).all())
    again = evaluate(c)["WIN"]
    assert again["created"] == [] and again["changed"] == []
    assert len(db.scalars(select(Signal)).all()) == n


def test_watching_is_promoted_to_buy_with_recorded_transition(make_client, db: Session) -> None:  # type: ignore[no-untyped-def]
    # só uma barra de rompimento sem volume → WATCHING; depois barras com volume → BUY
    full = breakout_session("WIN", 2)
    first = [dict(x) for x in full[:35]]
    for x in first[30:]:
        x["volume"] = 1000.0  # rompe a faixa, mas SEM volume → apenas observação
    p = provider(lambda: first)  # type: ignore[arg-type,return-value]
    c = make_client(p)
    evaluate(c)
    row = db.scalars(select(Signal).where(Signal.strategy.like("Rompimento%"))).one()
    assert row.status == "WATCHING" and row.direction == "NEUTRO"
    p.extend("WIN", full[35:])
    evaluate(c)
    db.expire_all()
    row = db.scalars(select(Signal).where(Signal.strategy.like("Rompimento%"))).one()
    assert row.status == "BUY"
    trail = [(x.from_status, x.to_status) for x in row.changes]
    assert trail == [(None, "WATCHING"), ("WATCHING", "BUY")]


def test_stop_breach_invalidates(make_client, db: Session) -> None:  # type: ignore[no-untyped-def]
    p = provider(lambda: breakout_session("WIN", 2))
    c = make_client(p)
    evaluate(c)
    last = p.candles_1m("WIN")[-1]
    drop = []
    price = last["close"]
    for k in range(6):
        o, price = price, price - 200
        drop.append({"time": last["time"] + 60 * (k + 1), "open": o, "high": o + 5, "low": price - 5, "close": price, "volume": 3000.0})
    p.extend("WIN", drop)
    evaluate(c)
    db.expire_all()
    row = db.scalars(select(Signal).where(Signal.strategy.like("Rompimento%"))).one()
    assert row.status == "INVALIDATED"
    assert row.changes[-1].to_status == "INVALIDATED"


def test_signal_expires_after_ttl(make_client, db: Session) -> None:  # type: ignore[no-untyped-def]
    p = provider(lambda: breakout_session("WIN", 2))
    c = make_client(p, signal_ttl_min=10)
    evaluate(c)
    last = p.candles_1m("WIN")[-1]
    hold = [{"time": last["time"] + 60 * (k + 1), "open": last["close"], "high": last["close"] + 5,
             "low": last["close"] - 5, "close": last["close"], "volume": 1000.0} for k in range(20)]
    p.extend("WIN", hold)
    evaluate(c)
    db.expire_all()
    assert db.scalars(select(Signal).where(Signal.strategy.like("Rompimento%"))).one().status == "EXPIRED"


def test_stale_data_blocks_generation_and_is_audited(make_client, db: Session) -> None:  # type: ignore[no-untyped-def]
    p = provider(lambda: breakout_session("WIN", 2))
    p.skew = timedelta(minutes=10)  # fonte parada: relógio avançou, dados não
    c = make_client(p)
    res = evaluate(c)["WIN"]
    assert res["allowed"] is False and res["created"] == []
    assert "DADOS_DESATUALIZADOS" in [r["code"] for r in res["reasons"]]
    assert db.scalars(select(Signal)).all() == []
    blk = db.scalars(select(SignalBlock)).all()
    assert len(blk) == 1 and blk[0].symbol == "WIN"
    evaluate(c)  # repetição agrega em `attempts`, não polui a auditoria
    db.expire_all()
    blk = db.scalars(select(SignalBlock)).all()
    assert len(blk) == 1 and blk[0].attempts == 2
    status = c.get("/api/v1/data/status").json()["data"][0]
    assert status["stale"] is True and status["signalsAllowed"] is False


def test_unverified_quality_blocks(make_client, db: Session) -> None:  # type: ignore[no-untyped-def]
    p = provider(lambda: breakout_session("WIN", 2))
    p.quality_override = DataQuality.UNVERIFIED
    c = make_client(p)
    res = evaluate(c)["WIN"]
    assert not res["allowed"] and "QUALIDADE_NAO_VERIFICADA" in [r["code"] for r in res["reasons"]]
    assert db.scalars(select(Signal)).all() == []


def test_corrupt_series_blocks(make_client, db: Session) -> None:  # type: ignore[no-untyped-def]
    p = provider(lambda: breakout_session("WIN", 2))
    p._c["WIN"][-3]["high"] = p._c["WIN"][-3]["low"] - 50  # OHLC incoerente
    c = make_client(p)
    res = evaluate(c)["WIN"]
    codes = [r["code"] for r in res["reasons"]]
    assert not res["allowed"] and "SERIE_INVALIDA" in codes
    assert db.scalars(select(Signal)).all() == []


def test_recovery_after_stall_allows_signals_again(make_client, db: Session) -> None:  # type: ignore[no-untyped-def]
    p = provider(lambda: breakout_session("WIN", 2))
    p.skew = timedelta(minutes=10)
    c = make_client(p)
    assert evaluate(c)["WIN"]["allowed"] is False
    p.skew = timedelta(0)
    assert evaluate(c)["WIN"]["allowed"] is True
    assert db.scalars(select(Signal)).all()


def test_both_symbols_independent(make_client, db: Session) -> None:  # type: ignore[no-untyped-def]
    p = ScriptedProvider({"WIN": history_then("WIN", breakout_session("WIN", 2)),
                          "WDO": history_then("WDO", flat_session("WDO", 2, 45))})
    c = make_client(p)
    res = evaluate(c)
    assert res["WIN"]["allowed"] and res["WDO"]["allowed"]
    assert {s.symbol for s in db.scalars(select(Signal))} >= {"WIN"}
    _ = (BASE, TICK)
