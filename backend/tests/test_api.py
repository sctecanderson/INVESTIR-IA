from __future__ import annotations

import pytest

from app.data_providers.simulated import SimulatedProvider
from tests.helpers import ScriptedProvider, breakout_session, history_then

V = "/api/v1"


def test_health_reports_db_and_mode(make_client) -> None:  # type: ignore[no-untyped-def]
    r = make_client(SimulatedProvider()).get(f"{V}/health")
    assert r.json() == {"status": "ok", "database": "ok", "dataMode": "SIMULATED", "version": "0.2.0"}


def test_instruments(make_client) -> None:  # type: ignore[no-untyped-def]
    data = make_client(SimulatedProvider()).get(f"{V}/instruments").json()
    assert {i["symbol"] for i in data} == {"WIN", "WDO"}
    assert {i["symbol"]: i["pointValue"] for i in data} == {"WIN": 0.2, "WDO": 10.0}


@pytest.mark.parametrize("tf,minutes", [("1m", 1), ("5m", 5), ("15m", 15), ("60m", 60)])
def test_candles_envelope_and_timeframes(make_client, tf: str, minutes: int) -> None:  # type: ignore[no-untyped-def]
    j = make_client(SimulatedProvider()).get(f"{V}/candles", params={"symbol": "WIN", "timeframe": tf, "limit": 50}).json()
    assert j["meta"]["mode"] == "SIMULATED" and j["meta"]["quality"] == "DEMO" and j["meta"]["source"]
    assert j["meta"]["asOf"].endswith("Z") or "+00:00" in j["meta"]["asOf"]
    cs = j["data"]
    assert 0 < len(cs) <= 50 and all(c["time"] % (minutes * 60) == 0 for c in cs)
    assert all(c["high"] >= max(c["open"], c["close"]) and c["low"] <= min(c["open"], c["close"]) for c in cs)


@pytest.mark.parametrize("params", [{"symbol": "PETR4"}, {"symbol": "WIN", "timeframe": "2m"}, {"symbol": "WIN", "limit": 0}, {}])
def test_candles_validates_input(make_client, params: dict) -> None:  # type: ignore[no-untyped-def,type-arg]
    assert make_client(SimulatedProvider()).get(f"{V}/candles", params=params).status_code == 422


def test_quotes_and_conditions(make_client) -> None:  # type: ignore[no-untyped-def]
    c = make_client(SimulatedProvider())
    q = c.get(f"{V}/quotes").json()
    assert [x["symbol"] for x in q["data"]] == ["WIN", "WDO"] and all(x["priority"] for x in q["data"])
    cond = c.get(f"{V}/market/conditions").json()["data"]
    assert {x["regime"] for x in cond} <= {"TENDENCIA", "LATERALIZACAO", "ALTA_VOLATILIDADE"}


def test_signal_endpoints_shape_and_filters(make_client) -> None:  # type: ignore[no-untyped-def]
    c = make_client(ScriptedProvider({"WIN": history_then("WIN", breakout_session("WIN", 2))}))
    assert c.get(f"{V}/signals").json()["total"] == 0  # nada gerado antes de avaliar
    c.post(f"{V}/signals/evaluate")
    active = c.get(f"{V}/signals").json()
    assert active["total"] >= 1
    s = active["data"][0]
    for k in ("id", "symbol", "direction", "strategy", "status", "timestamp", "referencePrice", "stop", "targets",
              "riskReward", "confirmation", "invalidation", "score", "calibration", "regime", "data",
              "strategyVersion", "modelVersion", "history"):
        assert k in s, k
    assert s["calibration"] == "NAO_CALIBRADO" and s["data"]["mode"] == "SIMULATED"
    assert c.get(f"{V}/signals/{s['id']}").json()["id"] == s["id"]
    hist = c.get(f"{V}/signals/history", params={"symbol": "WIN", "limit": 1}).json()
    assert hist["total"] >= 1 and len(hist["data"]) == 1
    assert c.get(f"{V}/signals/history", params={"status": "EXPIRED"}).json()["total"] == 0
    assert c.get(f"{V}/signals/history", params={"symbol": "WDO"}).json()["total"] == 0
    assert c.get(f"{V}/signals/history", params={"status": "FOO"}).status_code == 422


def test_unknown_signal_is_404(make_client) -> None:  # type: ignore[no-untyped-def]
    assert make_client(SimulatedProvider()).get(f"{V}/signals/SIM-WIN-99999").status_code == 404


def test_no_order_or_broker_routes_exist(make_client) -> None:  # type: ignore[no-untyped-def]
    c = make_client(SimulatedProvider())
    for path in ("orders", "order", "broker", "trade", "execute"):
        assert c.post(f"{V}/{path}").status_code == 404
    paths = " ".join(c.get("/openapi.json").json()["paths"]).lower()
    assert not any(w in paths for w in ("order", "broker", "execute", "trade"))


def test_simulation_controls_disabled_by_default(make_client) -> None:  # type: ignore[no-untyped-def]
    c = make_client(SimulatedProvider(), sim_controls=False)
    assert c.get(f"{V}/simulation").status_code == 404
    assert c.post(f"{V}/simulation/advance", json={"bars": 1}).status_code == 404


def test_simulation_advance_moves_data_and_stall_blocks_signals(make_client) -> None:  # type: ignore[no-untyped-def]
    c = make_client(SimulatedProvider())
    before = c.get(f"{V}/candles", params={"symbol": "WIN", "timeframe": "1m", "limit": 1}).json()
    assert c.post(f"{V}/simulation/advance", json={"bars": 5}).status_code == 200
    after = c.get(f"{V}/candles", params={"symbol": "WIN", "timeframe": "1m", "limit": 1}).json()
    assert after["data"][0]["time"] == before["data"][0]["time"] + 5 * 60
    assert c.get(f"{V}/data/status").json()["data"][0]["signalsAllowed"] is True
    c.post(f"{V}/simulation/stall", json={"seconds": 600})
    st = c.get(f"{V}/data/status").json()["data"][0]
    assert st["stale"] and not st["signalsAllowed"] and st["ageSeconds"] >= 600
    blocked = c.get(f"{V}/signals-blocked").json()
    assert blocked and blocked[0]["reasons"][0]["code"] == "DADOS_DESATUALIZADOS"
    c.post(f"{V}/simulation/advance", json={"bars": 1})  # fluxo retomado
    assert c.get(f"{V}/data/status").json()["data"][0]["signalsAllowed"] is True


def test_simulation_input_validation(make_client) -> None:  # type: ignore[no-untyped-def]
    c = make_client(SimulatedProvider())
    assert c.post(f"{V}/simulation/advance", json={"bars": 0}).status_code == 422
    assert c.post(f"{V}/simulation/stall", json={"seconds": "x"}).status_code == 422


def test_cors_only_allows_configured_origin(make_client) -> None:  # type: ignore[no-untyped-def]
    c = make_client(SimulatedProvider())
    ok = c.get(f"{V}/health", headers={"Origin": "http://localhost:5173"})
    bad = c.get(f"{V}/health", headers={"Origin": "http://evil.example"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "access-control-allow-origin" not in bad.headers
