"""Diário 8.2 (commit 3): filtros, paginação, estatísticas e resumo semanal pela API (PostgreSQL real).

Os números da API são comparados com o domínio puro calculado direto sobre o que o serviço leu do banco.
"""

from __future__ import annotations

import re
from datetime import timedelta, timezone
from decimal import Decimal as D
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic.alias_generators import to_camel
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.journal.digest import DigestParams, weekly_digest
from app.journal.stats import compute_stats
from app.services import journal as svc
from tests.journal_api_helpers import OPS, J, act, closed_op, iso, new_op, pid_of
from tests.journal_helpers import at

DAY = 24 * 60


@pytest.fixture()
def c(make_client) -> TestClient:  # type: ignore[no-untyped-def]
    return make_client()


def err_code(r: Any, status: int) -> str:
    assert r.status_code == status, r.text
    return str(r.json()["error"]["code"])


@pytest.fixture()
def world(c: TestClient) -> dict[str, str]:
    """Semana ISO 2026-W50 (qua 09/12) + uma operação na semana anterior (W49) + operações sem P&L."""
    ids = {
        "A": closed_op(c, "128000", "128100", "ALVO", t0=0),  # WIN COMPRA +40
        "B": closed_op(c, "128000", "128050", "STOP", t0=60, direction="VENDA", strategyLabel="s2"),  # WIN VENDA -20
        "C": closed_op(c, "5500", "5501", "MANUAL", t0=120, symbol="WDO", contracts=1),  # WDO +10
        "H": closed_op(c, "128000", "128100", "ALVO", t0=-7 * DAY),  # semana anterior (W49), +40
    }
    ids["D"] = pid_of(new_op(c, 200))  # PLANEJADA
    ids["E"] = pid_of(new_op(c, 210))  # ABERTA
    act(c, ids["E"], "open", {"entryPrice": "128000", "occurredAt": iso(at(215))})
    ids["F"] = pid_of(new_op(c, 220))  # CANCELADA
    act(c, ids["F"], "cancel", {"reason": "não entrei", "occurredAt": iso(at(225))})
    ids["G"] = pid_of(new_op(c, 230))  # ANULADA
    act(c, ids["G"], "open", {"entryPrice": "128000", "occurredAt": iso(at(235))})
    act(c, ids["G"], "cancel", {"reason": "indevido", "occurredAt": iso(at(236))})
    return ids


def listed(c: TestClient, **params: Any) -> list[str]:
    r = c.get(OPS, params=params | {"sort": "oldest", "limit": 500})
    assert r.status_code == 200, r.text
    return [o["header"]["publicId"] for o in r.json()["data"]]


# ----------------------------------------------------------------------------- listagem e filtros

def test_list_all_pagination_and_sorting(c: TestClient, world: dict[str, str]) -> None:
    allv = listed(c)
    seq = [int(p.rsplit("-", 1)[1]) for p in allv]  # a ordem é a de REGISTRO (número), não a do texto WDO < WIN
    assert len(allv) == 8 and seq == sorted(seq) == list(range(1, 9))
    r = c.get(OPS).json()
    assert r["total"] == 8 and r["limit"] == 100 and r["offset"] == 0
    assert [o["header"]["publicId"] for o in r["data"]] == allv[::-1]  # padrão: mais novas primeiro
    assert all(o["events"] is None for o in r["data"])  # a lista é resumida; a trilha vem no detalhe
    page = c.get(OPS, params={"limit": 3, "offset": 2, "sort": "oldest"}).json()
    assert [o["header"]["publicId"] for o in page["data"]] == allv[2:5] and page["total"] == 8
    assert c.get(OPS, params={"offset": 99}).json()["data"] == []
    for bad in ({"limit": 0}, {"limit": 501}, {"offset": -1}, {"sort": "random"}):
        assert err_code(c.get(OPS, params=bad), 422) == "VALIDATION_ERROR"


def test_filters_by_symbol_state_direction_reason_strategy(c: TestClient, world: dict[str, str]) -> None:
    w = world
    assert listed(c, symbol="WDO") == [w["C"]]
    assert sorted(listed(c, symbol="WIN")) == sorted(v for k, v in w.items() if k != "C")
    for state, expect in (("PLANEJADA", ["D"]), ("ABERTA", ["E"]), ("CANCELADA", ["F"]), ("ANULADA", ["G"]),
                          ("ENCERRADA", ["A", "B", "C", "H"])):
        assert sorted(listed(c, state=state)) == sorted(w[k] for k in expect), state
    assert listed(c, direction="VENDA") == [w["B"]]
    assert listed(c, exitReason="STOP") == [w["B"]]
    assert sorted(listed(c, exitReason="ALVO")) == sorted([w["A"], w["H"]])
    assert listed(c, strategy="s2") == [w["B"]]
    assert listed(c, symbol="WIN", state="ENCERRADA", direction="COMPRA") == sorted([w["A"], w["H"]])
    assert listed(c, symbol="WDO", state="ABERTA") == []
    for bad in ({"symbol": "PETR4"}, {"state": "XX"}, {"direction": "LONG"}, {"exitReason": "FOO"}):
        assert err_code(c.get(OPS, params=bad), 422) == "VALIDATION_ERROR"


def test_period_filter_uses_exit_time_for_closed_and_registration_for_others(c: TestClient,
                                                                             world: dict[str, str]) -> None:
    w = world
    start, end = iso(at(0)), iso(at(7 * DAY))  # [qua 10:00, +7d): exclui H (saída na semana anterior)
    got = listed(c, start=start, end=end)
    assert sorted(got) == sorted(v for k, v in w.items() if k != "H")
    assert listed(c, end=iso(at(0))) == [w["H"]]  # só H terminou/foi registrada antes de `end`
    assert sorted(listed(c, end=iso(at(140)))) == sorted([w["A"], w["B"], w["C"], w["H"]])  # fim exclusivo
    sp = (at(0) - timedelta(hours=1)).astimezone(timezone(timedelta(hours=3))).isoformat()  # ...+03:00
    assert "+03:00" in sp and w["A"] in listed(c, start=sp)  # offset explícito com "+" é codificado corretamente
    assert w["C"] not in listed(c, end=iso(at(135)))  # C saiu EXATAMENTE em `end`: exclusivo
    assert w["C"] in listed(c, end=iso(at(136))) and w["C"] in listed(c, start=iso(at(135)), end=iso(at(136)))
    assert err_code(c.get(OPS, params={"start": "2026-12-09T10:00:00"}), 422) == "VALIDATION_ERROR"
    assert err_code(c.get(OPS, params={"start": iso(at(5)), "end": iso(at(5))}), 422) == "INVALID_PERIOD"
    assert err_code(c.get(OPS, params={"start": iso(at(9)), "end": iso(at(5))}), 422) == "INVALID_PERIOD"


def test_as_of_reproduces_the_past_over_http(c: TestClient, engine: Engine) -> None:
    pid = pid_of(new_op(c))
    with engine.connect() as k:
        t0 = k.execute(text("SELECT clock_timestamp()")).scalar_one()
    act(c, pid, "open", {"entryPrice": "128000", "occurredAt": iso(at(5))})
    past = iso(t0)
    assert c.get(f"{OPS}/{pid}", params={"asOf": past}).json()["state"] == "PLANEJADA"
    assert c.get(f"{OPS}/{pid}").json()["state"] == "ABERTA"
    assert [o["state"] for o in c.get(OPS, params={"asOf": past}).json()["data"]] == ["PLANEJADA"]
    assert err_code(c.get(f"{OPS}/{pid}", params={"asOf": "2000-01-01T00:00:00Z"}), 404) == "OPERATION_NOT_FOUND"
    assert err_code(c.get(f"{OPS}/{pid}", params={"asOf": "2026-01-01T00:00:00"}), 422) == "VALIDATION_ERROR"


# ----------------------------------------------------------------------------- estatísticas

def camel(d: dict[str, Any]) -> dict[str, Any]:
    return {to_camel(k): v for k, v in d.items()}


def test_stats_equal_the_domain_computed_on_the_persisted_history(c: TestClient, world: dict[str, str],
                                                                  db: Session) -> None:
    body = c.get(f"{J}/stats").json()
    expected = camel(compute_stats(svc.load_views(db), 30).to_dict())
    assert body["stats"] == expected and body["mode"] == "SIMULADO"
    s = body["stats"]
    assert (s["n"], s["wins"], s["losses"], s["netTotal"]) == (4, 3, 1, "70.00")
    assert D(s["hitRate"]) == D("0.75") and s["smallSample"] is True and s["minSample"] == 30
    # fora do P&L, contados à parte
    assert (s["open"], s["planned"], s["cancelled"], s["annulled"]) == (1, 1, 1, 1)
    assert "descritiv" in s["disclaimer"].lower() or "não" in s["disclaimer"].lower()
    assert body["breakdown"] is None and body["groupBy"] is None
    assert body["filters"] == {"symbol": None, "direction": None, "exitReason": None, "strategy": None,
                               "start": None, "end": None, "asOf": None}


def test_stats_filters_period_and_min_sample(make_client) -> None:  # type: ignore[no-untyped-def]
    c = make_client(journal_min_sample=2)
    for i in range(3):
        closed_op(c, "128000", "128100", "ALVO", t0=i * 60)
    closed_op(c, "128000", "128100", "ALVO", t0=-7 * DAY)
    allv = c.get(f"{J}/stats").json()["stats"]
    assert allv["n"] == 4 and allv["smallSample"] is False and allv["minSample"] == 2
    week = c.get(f"{J}/stats", params={"start": iso(at(0)), "end": iso(at(7 * DAY))}).json()
    assert week["stats"]["n"] == 3 and week["filters"]["start"] is not None
    assert c.get(f"{J}/stats", params={"symbol": "WDO"}).json()["stats"]["n"] == 0
    assert err_code(c.get(f"{J}/stats", params={"start": iso(at(9)), "end": iso(at(1))}), 422) == "INVALID_PERIOD"


@pytest.mark.parametrize("group,keys", [
    ("symbol", {"WDO", "WIN"}), ("direction", {"COMPRA", "VENDA"}), ("exitReason", {"ALVO", "STOP", "MANUAL"}),
    ("strategy", {"s2", "SEM_VALOR"}),
])
def test_stats_breakdown(c: TestClient, world: dict[str, str], group: str, keys: set[str]) -> None:
    body = c.get(f"{J}/stats", params={"groupBy": group}).json()
    got = body["breakdown"]
    assert body["groupBy"] == group and keys <= set(got)
    assert sum(g["n"] for g in got.values()) == 4  # só as encerradas somam; nada se perde nem se duplica
    assert sum(D(g["netTotal"]) for g in got.values()) == D("70.00")


def test_stats_reject_unknown_group(c: TestClient) -> None:
    assert err_code(c.get(f"{J}/stats", params={"groupBy": "hora"}), 422) == "VALIDATION_ERROR"


def test_stats_on_empty_journal(c: TestClient) -> None:
    s = c.get(f"{J}/stats").json()["stats"]
    assert s["n"] == 0 and s["hitRate"] is None and s["expectancy"] is None and s["netTotal"] == "0"
    assert s["distribution"] is None and s["smallSample"] is True


def test_corrections_flow_into_stats(c: TestClient, world: dict[str, str]) -> None:
    before = c.get(f"{J}/stats").json()["stats"]
    detail = c.get(f"{OPS}/{world['A']}").json()
    close_ev = next(e for e in detail["events"] if e["type"] == "ENCERRADA")["id"]
    act(c, world["A"], "corrections", {"eventId": close_ev, "reason": "saída errada", "exitPrice": "128200",
                                       "occurredAt": iso(at(30))})
    after = c.get(f"{J}/stats").json()["stats"]
    assert D(after["netTotal"]) - D(before["netTotal"]) == D("40.00") and after["corrected"] == 1


# ----------------------------------------------------------------------------- resumo semanal

def test_weekly_digest_matches_the_domain(c: TestClient, world: dict[str, str], db: Session) -> None:
    r = c.get(f"{J}/digest/weekly", params={"week": "2026-W50"})
    assert r.status_code == 200, r.text
    body = r.json()
    dom = weekly_digest(svc.load_views(db), 2026, 50, DigestParams(revenge_window_minutes=15)).to_dict()
    assert body["week"] == "2026-W50" and body["mode"] == "SIMULADO"
    assert body["stats"] == camel(dom["stats"]) and body["previousStats"] == camel(dom["previous_stats"])
    assert (body["netDelta"], body["bestTrade"], body["worstTrade"]) == (dom["net_delta"], dom["best_trade"],
                                                                        dom["worst_trade"])
    assert body["summaryLines"] == dom["summary_lines"] and body["patternsSuppressed"] is True
    assert (body["openAtWeekEnd"], body["annulledInWeek"], body["cancelledInWeek"]) == (1, 1, 1)
    assert body["stats"]["n"] == 3 and body["stats"]["netTotal"] == "30.00"
    assert body["previousStats"]["n"] == 1 and body["netDelta"] == "-10.00"  # 30,00 − 40,00 da semana anterior
    assert len(body["daily"]) == 7 and sum(d["n"] for d in body["daily"]) == 3
    assert body["start"].startswith("2026-12-07") and body["end"].startswith("2026-12-14")
    assert body["bestTrade"]["id"] == world["A"] and body["worstTrade"]["id"] == world["B"]
    assert "descritiv" in body["disclaimer"].lower() or "não" in body["disclaimer"].lower()


def test_weekly_digest_symbol_filter_previous_week_and_default(c: TestClient, world: dict[str, str]) -> None:
    wdo = c.get(f"{J}/digest/weekly", params={"week": "2026-W50", "symbol": "WDO"}).json()
    assert wdo["stats"]["n"] == 1 and wdo["stats"]["netTotal"] == "10.00"
    prev = c.get(f"{J}/digest/weekly", params={"week": "2026-W49"}).json()
    assert prev["stats"]["n"] == 1 and prev["previousStats"]["n"] == 0 and prev["netDelta"] == "40.00"
    cur = c.get(f"{J}/digest/weekly").json()
    assert re.fullmatch(r"\d{4}-W\d{2}", cur["week"])


@pytest.mark.parametrize("week,status,code", [
    ("2026-W54", 422, "VALIDATION_ERROR"), ("2026-W00", 422, "VALIDATION_ERROR"), ("2026W50", 422, "VALIDATION_ERROR"),
    ("26-W50", 422, "VALIDATION_ERROR"), ("2025-W53", 422, "INVALID_INPUT"),  # 2025 só tem 52 semanas ISO
])
def test_weekly_digest_rejects_bad_weeks(c: TestClient, week: str, status: int, code: str) -> None:
    assert err_code(c.get(f"{J}/digest/weekly", params={"week": week}), status) == code


def test_read_endpoints_never_write(c: TestClient, world: dict[str, str], engine: Engine) -> None:
    with engine.connect() as k:
        before = k.execute(text("SELECT (SELECT count(*) FROM journal_events), (SELECT count(*) FROM journal_trades)")).one()
    for url in (OPS, f"{OPS}/{world['A']}", f"{J}/stats", f"{J}/stats?groupBy=symbol", f"{J}/digest/weekly?week=2026-W50"):
        assert c.get(url).status_code == 200
    with engine.connect() as k:
        after = k.execute(text("SELECT (SELECT count(*) FROM journal_events), (SELECT count(*) FROM journal_trades)")).one()
    assert before == after
