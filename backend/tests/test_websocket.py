from __future__ import annotations

import pytest
from starlette.websockets import WebSocketDisconnect

from app.data_providers.simulated import SimulatedProvider
from tests.helpers import ScriptedProvider, breakout_session, history_then

WS = "/api/v1/ws/stream"
OK_ORIGIN = {"origin": "http://localhost:5173"}


def drain_until(ws, kind: str, limit: int = 20):  # type: ignore[no-untyped-def]
    for _ in range(limit):
        m = ws.receive_json()
        if m["type"] == kind:
            return m
    raise AssertionError(f"mensagem {kind!r} não chegou")


def test_hello_and_ping(make_client) -> None:  # type: ignore[no-untyped-def]
    c = make_client(SimulatedProvider())
    with c.websocket_connect(WS, headers=OK_ORIGIN) as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello" and hello["mode"] == "SIMULATED" and hello["symbols"] == ["WIN", "WDO"]
        ws.send_text("ping")
        assert ws.receive_json() == {"type": "pong"}


def test_rejects_unauthorized_origin(make_client) -> None:  # type: ignore[no-untyped-def]
    c = make_client(SimulatedProvider())
    with pytest.raises(WebSocketDisconnect) as e, c.websocket_connect(WS, headers={"origin": "http://evil.example"}):
        pass
    assert e.value.code == 1008


def test_tick_stream_follows_simulator(make_client) -> None:  # type: ignore[no-untyped-def]
    c = make_client(SimulatedProvider())
    with c.websocket_connect(WS, headers=OK_ORIGIN) as ws:
        ws.receive_json()
        c.post("/api/v1/simulation/advance", json={"bars": 1})
        tick = drain_until(ws, "tick")
        assert tick["symbol"] in ("WIN", "WDO") and tick["meta"]["mode"] == "SIMULATED"
        assert {"time", "open", "high", "low", "close", "volume"} <= set(tick["candle"])
        status = drain_until(ws, "data_status")
        assert all(s["signalsAllowed"] for s in status["status"])


def test_signal_event_is_pushed_when_engine_creates_signal(make_client) -> None:  # type: ignore[no-untyped-def]
    c = make_client(ScriptedProvider({"WIN": history_then("WIN", breakout_session("WIN", 2))}))
    with c.websocket_connect(WS, headers=OK_ORIGIN) as ws:
        ws.receive_json()
        c.post("/api/v1/signals/evaluate")
        ev = drain_until(ws, "signal")
        assert ev["action"] == "created" and ev["signal"]["status"] in ("BUY", "WATCHING")
        assert ev["signal"]["data"]["mode"] == "SIMULATED" and ev["signal"]["calibration"] == "NAO_CALIBRADO"


def test_blocked_event_when_data_stalls(make_client) -> None:  # type: ignore[no-untyped-def]
    c = make_client(SimulatedProvider())
    with c.websocket_connect(WS, headers=OK_ORIGIN) as ws:
        ws.receive_json()
        c.post("/api/v1/simulation/stall", json={"seconds": 900})
        blocked = drain_until(ws, "blocked")
        assert blocked["reasons"][0]["code"] == "DADOS_DESATUALIZADOS"
        status = drain_until(ws, "data_status")
        assert not any(s["signalsAllowed"] for s in status["status"])


def test_broadcast_survives_dead_client(make_client) -> None:  # type: ignore[no-untyped-def]
    c = make_client(SimulatedProvider())
    with c.websocket_connect(WS, headers=OK_ORIGIN) as a:
        a.receive_json()
        with c.websocket_connect(WS, headers=OK_ORIGIN) as b:
            b.receive_json()
        c.post("/api/v1/simulation/advance", json={"bars": 1})
        assert drain_until(a, "tick")["type"] == "tick"
    assert c.app.state.hub.count == 0  # type: ignore[attr-defined]
