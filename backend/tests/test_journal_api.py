"""Diário 8.2 (commit 3): contratos da API, ciclo de vida, idempotência e erros. PostgreSQL real, sem mocks de banco."""

from __future__ import annotations

from decimal import Decimal as D
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from tests.journal_api_helpers import OPS, J, act, closed_op, iso, new_op, pid_of
from tests.journal_helpers import at

LEAK = ("journal_", "psycopg", "sqlalchemy", "select ", "insert ", "traceback", "constraint", "postgres",
        "forbid_mutation", "uq_", "ck_", "fk_")


@pytest.fixture()
def c(make_client) -> TestClient:  # type: ignore[no-untyped-def]
    return make_client()


def rows(engine: Engine) -> tuple[int, int]:
    with engine.connect() as k:
        return (int(k.execute(text("SELECT count(*) FROM journal_trades")).scalar_one()),
                int(k.execute(text("SELECT count(*) FROM journal_events")).scalar_one()))


def assert_error(r: Any, status: int, code: str) -> dict[str, Any]:
    assert r.status_code == status, r.text
    body = r.json()
    assert set(body) == {"error"} and body["error"]["code"] == code, body
    assert isinstance(body["error"]["message"], str) and body["error"]["message"]
    low = r.text.lower()
    assert not [w for w in LEAK if w in low], f"vazamento de detalhe interno: {r.text}"
    return body["error"]  # type: ignore[no-any-return]


# ----------------------------------------------------------------------------- criação e leitura

def test_create_returns_201_with_a_strict_planned_operation(c: TestClient, engine: Engine) -> None:
    r = c.post(OPS, json={"symbol": "WIN", "direction": "COMPRA", "contracts": 2, "plannedEntry": "128000",
                          "plannedStop": 127900, "plannedTargets": ["128100", 128200.5], "strategyLabel": "rompimento",
                          "setupNote": "plano", "registeredAt": iso(at(0))})
    assert r.status_code == 201 and "idempotent-replayed" not in r.headers
    w = r.json()
    assert set(w) == {"operation", "event", "replayed"} and w["replayed"] is False
    op, h = w["operation"], w["operation"]["header"]
    assert op["state"] == "PLANEJADA" and op["allowedEvents"] == ["ABERTA", "CANCELADA", "NOTA"]
    assert op["inPnl"] is False and op["result"] is None and op["entryPrice"] is None
    assert h["publicId"].startswith("DIA-WIN-") and h["mode"] == "SIMULADO"
    assert (h["plannedEntry"], h["plannedStop"], h["plannedTargets"]) == ("128000", "127900", ["128100", "128200.5"])
    assert h["contract"]["homologated"] is False and h["contract"]["status"] == "DEMONSTRACAO_NAO_HOMOLOGADA"
    assert h["contract"]["pointValue"] == "0.2" and h["costs"]["feePerContractPerSide"] == "0"
    assert w["event"]["type"] == "REGISTRADA" and [e["type"] for e in op["events"]] == ["REGISTRADA"]
    assert rows(engine) == (1, 1)


def test_costs_come_from_settings_never_from_the_client(make_client) -> None:  # type: ignore[no-untyped-def]
    c = make_client(journal_fee_per_contract_per_side=D("0.5"), journal_spread_points=D(5),
                    journal_slippage_ticks=D(1))
    pid = closed_op(c)
    op = c.get(f"{OPS}/{pid}").json()
    assert op["header"]["costs"] == {"feePerContractPerSide": "0.5", "spreadPoints": "5", "slippageTicks": "1"}
    assert op["result"]["net"] == "32.00" and op["result"]["costsTotal"] == "8.00"
    r = c.post(OPS, json={"symbol": "WIN", "direction": "COMPRA", "contracts": 1, "costs": {"feePerContractPerSide": "0"}})
    assert_error(r, 422, "VALIDATION_ERROR")


def test_full_lifecycle_matches_the_domain_and_keeps_the_trail(c: TestClient, engine: Engine) -> None:
    pid = pid_of(new_op(c, plannedEntry="128000", plannedStop="127900"))
    o = act(c, pid, "open", {"entryPrice": "128000", "occurredAt": iso(at(5))}).json()["operation"]
    assert o["state"] == "ABERTA" and o["allowedEvents"] == ["ENCERRADA", "CANCELADA", "NOTA", "CORRIGIDA"]
    act(c, pid, "notes", {"text": "  conferido  ", "occurredAt": iso(at(7))})
    cl = act(c, pid, "close", {"exitPrice": "128100", "exitReason": "ALVO", "occurredAt": iso(at(15))}).json()
    op = cl["operation"]
    assert cl["event"]["type"] == "ENCERRADA" and op["state"] == "ENCERRADA" and op["inPnl"] is True
    assert op["result"] == {"gross": "40.00", "fees": "0.00", "executionCost": "0.00", "costsTotal": "0.00",
                            "net": "40.00", "grossPoints": "100", "initialRisk": "40.00", "rMultiple": "1.00",
                            "calcVersion": "1"}
    assert op["notes"] == ["conferido"] and op["exitReason"] == "ALVO"
    opened = next(e for e in op["events"] if e["type"] == "ABERTA")
    fix = act(c, pid, "corrections", {"eventId": opened["id"], "reason": "entrada errada", "entryPrice": "127990",
                                      "occurredAt": iso(at(20))}).json()["operation"]
    assert fix["entryPrice"] == "127990" and fix["corrections"] == 1 and fix["result"]["net"] == "44.00"
    detail = c.get(f"{OPS}/{pid}").json()
    types = [e["type"] for e in detail["events"]]
    assert types == ["REGISTRADA", "ABERTA", "NOTA", "ENCERRADA", "CORRIGIDA"]
    by_type = {e["type"]: e for e in detail["events"]}
    assert by_type["ABERTA"]["payload"] == {"entryPrice": "128000"}  # camelCase na API; no banco segue snake_case
    assert by_type["ENCERRADA"]["payload"] == {"exitPrice": "128100", "exitReason": "ALVO"}
    assert by_type["CORRIGIDA"]["payload"] == {"entryPrice": "127990"} and by_type["CORRIGIDA"]["reason"] == "entrada errada"
    assert by_type["NOTA"]["payload"] == {"text": "conferido"}
    assert detail["events"][-1]["corrects"] == opened["id"]
    with engine.connect() as k:  # o evento original segue intacto no banco
        assert k.execute(text("SELECT payload FROM journal_events WHERE type='ABERTA'")).scalar_one() == {
            "entry_price": "128000"}


def test_cancel_and_void(c: TestClient) -> None:
    p = pid_of(new_op(c))
    r = act(c, p, "cancel", {"reason": "não entrei"}, ok=False)
    assert r.status_code == 201 and r.json()["operation"]["state"] == "CANCELADA"
    assert r.json()["operation"]["closeReason"] == "não entrei" and r.json()["operation"]["inPnl"] is False
    o = pid_of(new_op(c, 30))
    act(c, o, "open", {"entryPrice": "128000", "occurredAt": iso(at(35))})
    a = act(c, o, "cancel", {"reason": "lançamento indevido", "occurredAt": iso(at(36))}).json()["operation"]
    assert a["state"] == "ANULADA" and a["inPnl"] is False


def test_get_unknown_and_malformed_ids(c: TestClient) -> None:
    assert_error(c.get(f"{OPS}/DIA-WIN-99999"), 404, "OPERATION_NOT_FOUND")
    assert_error(c.post(f"{OPS}/DIA-WIN-99999/open", json={"entryPrice": "1"}), 404, "OPERATION_NOT_FOUND")
    for bad in ("1", "DIA-PETR4-00001", "SIM-WIN-00001", "dia-win-00001", "DIA-WIN-1"):
        assert_error(c.get(f"{OPS}/{bad}"), 422, "VALIDATION_ERROR")


# ----------------------------------------------------------------------------- idempotência

@pytest.mark.parametrize("action,body", [
    ("open", {"entryPrice": "128000", "occurredAt": iso(at(5))}),
    ("notes", {"text": "x", "occurredAt": iso(at(5))}),
    ("cancel", {"reason": "r", "occurredAt": iso(at(5))}),
])
def test_event_endpoints_are_idempotent(c: TestClient, engine: Engine, action: str, body: dict[str, Any]) -> None:
    pid = pid_of(new_op(c))
    first = act(c, pid, action, body, key="k-1")
    again = act(c, pid, action, body, key="k-1")
    assert first.status_code == 201 and again.status_code == 200
    assert again.headers["Idempotent-Replayed"] == "true" and again.json()["replayed"] is True
    assert again.json()["event"]["id"] == first.json()["event"]["id"]
    assert rows(engine) == (1, 2)


def test_create_and_close_and_correct_are_idempotent(c: TestClient, engine: Engine) -> None:
    body = {"symbol": "WDO", "direction": "VENDA", "contracts": 1, "registeredAt": iso(at(0))}
    a = c.post(OPS, json=body, headers={"Idempotency-Key": "create-1"})
    b = c.post(OPS, json=body, headers={"Idempotency-Key": "create-1"})
    assert (a.status_code, b.status_code) == (201, 200) and pid_of(a.json()) == pid_of(b.json())
    pid = pid_of(a.json())
    act(c, pid, "open", {"entryPrice": "5500", "occurredAt": iso(at(5))})
    cl = {"exitPrice": "5490", "exitReason": "ALVO", "occurredAt": iso(at(15))}
    assert act(c, pid, "close", cl, key="close-1").status_code == 201
    assert act(c, pid, "close", cl, key="close-1").status_code == 200
    oid = c.get(f"{OPS}/{pid}").json()["events"][1]["id"]
    fx = {"eventId": oid, "reason": "ajuste", "entryPrice": "5501", "occurredAt": iso(at(20))}
    assert act(c, pid, "corrections", fx, key="fix-1").status_code == 201
    assert act(c, pid, "corrections", fx, key="fix-1").status_code == 200
    assert rows(engine) == (1, 4)  # REGISTRADA, ABERTA, ENCERRADA, CORRIGIDA


def test_reusing_a_key_with_other_content_is_409_and_writes_nothing(c: TestClient, engine: Engine) -> None:
    pid = pid_of(new_op(c, key="c-1"))
    act(c, pid, "open", {"entryPrice": "128000", "occurredAt": iso(at(5))}, key="o-1")
    n = rows(engine)
    err = assert_error(act(c, pid, "open", {"entryPrice": "128001", "occurredAt": iso(at(5))}, key="o-1", ok=False),
                       409, "IDEMPOTENCY_CONFLICT")
    assert "o-1" in err["message"]
    assert_error(c.post(OPS, json={"symbol": "WIN", "direction": "COMPRA", "contracts": 9},
                        headers={"Idempotency-Key": "c-1"}), 409, "IDEMPOTENCY_CONFLICT")
    assert_error(act(c, pid, "notes", {"text": "x"}, key="o-1", ok=False), 409, "IDEMPOTENCY_CONFLICT")
    assert rows(engine) == n


@pytest.mark.parametrize("key", ["", "k" * 81])
def test_invalid_idempotency_key_is_422(c: TestClient, engine: Engine, key: str) -> None:
    r = c.post(OPS, json={"symbol": "WIN", "direction": "COMPRA", "contracts": 1}, headers={"Idempotency-Key": key})
    assert_error(r, 422, "VALIDATION_ERROR")
    assert rows(engine) == (0, 0)
    ok = c.post(OPS, json={"symbol": "WIN", "direction": "COMPRA", "contracts": 1},
                headers={"Idempotency-Key": "k" * 80})
    assert ok.status_code == 201


# ----------------------------------------------------------------------------- validação de entrada

BASE = {"symbol": "WIN", "direction": "COMPRA", "contracts": 1}
BAD_CREATE: list[tuple[str, dict[str, Any]]] = [
    ("symbol", {"symbol": "PETR4"}), ("direction", {"direction": "LONG"}), ("contracts0", {"contracts": 0}),
    ("contracts_big", {"contracts": 10_001}), ("contracts_str", {"contracts": "3"}),
    ("contracts_bool", {"contracts": True}), ("contracts_float", {"contracts": 1.5}),
    ("snake_case", {"planned_entry": "1"}), ("extra", {"leverage": 10}), ("costs", {"costs": {}}),
    ("price_bool", {"plannedEntry": True}), ("price_list", {"plannedEntry": [1]}), ("price_long", {"plannedEntry": "1" * 41}),
    ("targets_many", {"plannedTargets": ["1"] * 11}), ("label_long", {"strategyLabel": "x" * 501}),
    ("note_long", {"setupNote": "x" * 501}), ("signal_fmt", {"signalId": "WIN-1"}),
    ("naive_dt", {"registeredAt": "2026-12-09T10:00:00"}), ("dt_garbage", {"registeredAt": "ontem"}),
    ("header_field", {"mode": "REAL"}), ("state_field", {"state": "ENCERRADA"}),
]


@pytest.mark.parametrize("name,patch", BAD_CREATE, ids=[n for n, _ in BAD_CREATE])
def test_create_rejects_invalid_contracts_without_writing(c: TestClient, engine: Engine, name: str,
                                                          patch: dict[str, Any]) -> None:
    err = assert_error(c.post(OPS, json=BASE | patch), 422, "VALIDATION_ERROR")
    assert err["details"] and all({"field", "message"} <= set(d) for d in err["details"])
    assert rows(engine) == (0, 0)


@pytest.mark.parametrize("patch", [
    {"plannedEntry": "128000.00001"}, {"plannedEntry": "0"}, {"plannedEntry": "-5"}, {"plannedEntry": "abc"},
    {"plannedEntry": "1e30"}, {"plannedEntry": 0.1 + 0.2}, {"plannedEntry": "128000", "plannedStop": "128100"},
    {"plannedEntry": "128000", "plannedTargets": ["127000"]}, {"signalId": "SIM-WIN-99999"},
    {"registeredAt": "2999-01-01T00:00:00Z"},
])
def test_create_rejects_domain_violations_with_422_and_no_write(c: TestClient, engine: Engine,
                                                                patch: dict[str, Any]) -> None:
    assert_error(c.post(OPS, json=BASE | patch), 422, "INVALID_INPUT")
    assert rows(engine) == (0, 0)


def test_malformed_bodies(c: TestClient) -> None:
    assert_error(c.post(OPS, content="{não é json", headers={"Content-Type": "application/json"}), 422,
                 "VALIDATION_ERROR")
    assert_error(c.post(OPS), 422, "VALIDATION_ERROR")
    assert_error(c.post(OPS, json=[1, 2]), 422, "VALIDATION_ERROR")
    assert_error(c.post(OPS, json={}), 422, "VALIDATION_ERROR")


@pytest.mark.parametrize("action,body", [
    ("open", {}), ("open", {"entryPrice": True}), ("open", {"entryPrice": "1", "x": 1}),
    ("open", {"entryPrice": "1", "occurredAt": "2026-12-09T10:00:00"}),
    ("close", {"exitPrice": "1"}), ("close", {"exitPrice": "1", "exitReason": "QUALQUER"}),
    ("close", {"exitReason": "ALVO"}),
    ("cancel", {}), ("cancel", {"reason": "   "}), ("cancel", {"reason": "x" * 501}),
    ("notes", {"text": ""}), ("notes", {"text": "x" * 501}), ("notes", {"text": 5}),
    ("corrections", {"eventId": 1, "reason": "x"}), ("corrections", {"reason": "x", "entryPrice": "1"}),
    ("corrections", {"eventId": 0, "reason": "x", "entryPrice": "1"}),
    ("corrections", {"eventId": "1", "reason": "x", "entryPrice": "1"}),
    ("corrections", {"eventId": 1, "reason": "", "entryPrice": "1"}),
    ("corrections", {"eventId": 1, "reason": "x", "contracts": 9}),
])
def test_event_bodies_are_validated_before_the_service(c: TestClient, engine: Engine, action: str,
                                                       body: dict[str, Any]) -> None:
    pid = pid_of(new_op(c))
    n = rows(engine)
    assert_error(act(c, pid, action, body, ok=False), 422, "VALIDATION_ERROR")
    assert rows(engine) == n


@pytest.mark.parametrize("action,body,code", [
    ("close", {"exitPrice": "128100", "exitReason": "ALVO"}, "INVALID_TRANSITION"),  # PLANEJADA
    ("open", {"entryPrice": "128000.12345"}, "INVALID_INPUT"),
    ("open", {"entryPrice": "1e30"}, "INVALID_INPUT"),
    ("open", {"entryPrice": "128000", "occurredAt": "2999-01-01T00:00:00Z"}, "INVALID_INPUT"),
    ("corrections", {"eventId": 1, "reason": "x", "entryPrice": "1"}, "INVALID_TRANSITION"),
])
def test_domain_rules_become_409_or_422(c: TestClient, engine: Engine, action: str, body: dict[str, Any],
                                        code: str) -> None:
    pid = pid_of(new_op(c))
    n = rows(engine)
    r = act(c, pid, action, body, ok=False)
    assert_error(r, 409 if code == "INVALID_TRANSITION" else 422, code)
    assert rows(engine) == n


def test_terminal_and_double_transitions_are_409(c: TestClient, engine: Engine) -> None:
    pid = closed_op(c)
    n = rows(engine)
    for action, body in (("open", {"entryPrice": "1"}), ("close", {"exitPrice": "1", "exitReason": "ALVO"}),
                         ("cancel", {"reason": "x"})):
        assert_error(act(c, pid, action, body, ok=False), 409, "INVALID_TRANSITION")
    assert rows(engine) == n
    # correção apontando REGISTRADA (não corrigível) e evento inexistente
    assert_error(act(c, pid, "corrections", {"eventId": 99999, "reason": "x", "exitPrice": "1"}, ok=False), 422,
                 "INVALID_INPUT")


# ----------------------------------------------------------------------------- superfície: só GET e POST

def test_api_has_no_mutating_verbs_and_no_order_or_broker_surface(c: TestClient) -> None:
    spec = c.get("/openapi.json").json()["paths"]
    mine = {p: set(v) for p, v in spec.items() if p.startswith(J)}
    assert mine and all(m <= {"get", "post"} for m in mine.values())
    assert not any(w in p.lower() for p in mine for w in ("order", "broker", "execute", "trade"))
    pid = pid_of(new_op(c))
    for verb in ("put", "patch", "delete"):
        for url in (f"{OPS}/{pid}", OPS, f"{OPS}/{pid}/open"):
            assert_error(getattr(c, verb)(url), 405, "METHOD_NOT_ALLOWED")
    assert_error(c.get(f"{OPS}/{pid}/open"), 405, "METHOD_NOT_ALLOWED")
    assert_error(c.get(f"{J}/nada"), 404, "NOT_FOUND")
    assert c.get(f"{OPS}/{pid}").status_code == 200  # nada foi apagado


def test_rest_of_the_api_keeps_its_original_error_format(c: TestClient) -> None:
    r = c.get("/api/v1/signals/SIM-WIN-99999")
    assert r.status_code == 404 and r.json() == {"detail": "Sinal não encontrado"}
    r = c.get("/api/v1/signals/history", params={"status": "FOO"})
    assert r.status_code == 422 and isinstance(r.json()["detail"], list)
    assert c.get("/api/v1/nao-existe").json() == {"detail": "Not Found"}
