"""Diário 8.2 (commit 3): integridade pela API: concorrência real, erros sem vazamento, isolamento e cabeçalho imutável."""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, text
from sqlalchemy.exc import IntegrityError, OperationalError

from app.services import journal as svc
from tests.conftest import ROOT
from tests.journal_api_helpers import OPS, J, act, closed_op, iso, new_op, pid_of
from tests.journal_helpers import at

APP = Path(__file__).resolve().parents[1] / "app"
SECRET = "SEGREDO-INTERNO select * from journal_events where password=hunter2"
N = 8


@pytest.fixture()
def c(make_client) -> TestClient:  # type: ignore[no-untyped-def]
    return make_client()


def count(engine: Engine, table: str = "journal_events", where: str = "true") -> int:
    with engine.connect() as k:
        return int(k.execute(text(f"SELECT count(*) FROM {table} WHERE {where}")).scalar_one())


def opened(c: TestClient) -> str:
    pid = pid_of(new_op(c))
    act(c, pid, "open", {"entryPrice": "128000", "occurredAt": iso(at(5))})
    return pid


def parallel(c: TestClient, calls: list[Any]) -> list[Any]:
    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return list(pool.map(lambda f: f(), calls, timeout=60))


# ----------------------------------------------------------------------------- concorrência real (HTTP → PostgreSQL)

def test_simultaneous_closes_over_http_only_one_wins(c: TestClient, engine: Engine) -> None:
    pid = opened(c)
    body = {"exitReason": "ALVO", "occurredAt": iso(at(15))}
    res = parallel(c, [lambda i=i: c.post(f"{OPS}/{pid}/close", json=body | {"exitPrice": str(128100 + i)},
                                          headers={"Idempotency-Key": f"k{i}"}) for i in range(N)])
    codes = sorted(r.status_code for r in res)
    assert codes == [201] + [409] * (N - 1), codes
    assert {r.json()["error"]["code"] for r in res if r.status_code == 409} == {"INVALID_TRANSITION"}
    assert count(engine, where="type = 'ENCERRADA'") == 1
    assert c.get(f"{OPS}/{pid}").json()["state"] == "ENCERRADA"


def test_same_key_in_parallel_yields_one_event_and_replays(c: TestClient, engine: Engine) -> None:
    pid = opened(c)
    body = {"exitPrice": "128100", "exitReason": "ALVO", "occurredAt": iso(at(15))}
    res = parallel(c, [lambda: c.post(f"{OPS}/{pid}/close", json=body, headers={"Idempotency-Key": "same"})
                       for _ in range(N)])
    assert sorted(r.status_code for r in res) == [200] * (N - 1) + [201]
    assert len({r.json()["event"]["id"] for r in res}) == 1
    assert sum(r.headers.get("Idempotent-Replayed") == "true" for r in res) == N - 1
    assert count(engine, where="type = 'ENCERRADA'") == 1


def test_parallel_creates_with_same_key_make_one_operation(c: TestClient, engine: Engine) -> None:
    body = {"symbol": "WIN", "direction": "COMPRA", "contracts": 1, "registeredAt": iso(at(0))}
    res = parallel(c, [lambda: c.post(OPS, json=body, headers={"Idempotency-Key": "once"}) for _ in range(N)])
    assert sorted(r.status_code for r in res) == [200] * (N - 1) + [201]
    assert len({pid_of(r.json()) for r in res}) == 1
    assert count(engine, "journal_trades") == 1 and count(engine) == 1


def test_close_and_cancel_race_leaves_a_single_terminal(c: TestClient, engine: Engine) -> None:
    pid = opened(c)
    calls = []
    for i in range(N):
        if i % 2:
            calls.append(lambda: c.post(f"{OPS}/{pid}/cancel", json={"reason": "indevido", "occurredAt": iso(at(15))}))
        else:
            calls.append(lambda: c.post(f"{OPS}/{pid}/close", json={"exitPrice": "128100", "exitReason": "ALVO",
                                                                    "occurredAt": iso(at(15))}))
    res = parallel(c, calls)
    assert sorted(r.status_code for r in res) == [201] + [409] * (N - 1)
    assert count(engine, where="type IN ('ENCERRADA','CANCELADA')") == 1


def test_parallel_notes_are_all_kept(c: TestClient, engine: Engine) -> None:
    pid = opened(c)
    res = parallel(c, [lambda i=i: c.post(f"{OPS}/{pid}/notes", json={"text": f"n{i}", "occurredAt": iso(at(7))})
                       for i in range(N)])
    assert all(r.status_code == 201 for r in res)
    assert sorted(c.get(f"{OPS}/{pid}").json()["notes"]) == sorted(f"n{i}" for i in range(N))


# ----------------------------------------------------------------------------- falhas sem detalhes internos

@pytest.mark.parametrize("exc,status,code", [
    (IntegrityError("INSERT INTO journal_events ...", {"p": 1}, Exception("duplicate key uq_journal_one_terminal " + SECRET)),
     409, "CONFLICT"),
    (OperationalError("SELECT 1", {}, Exception("connection refused host=db.internal " + SECRET)), 503,
     "DATABASE_UNAVAILABLE"),
    (RuntimeError(SECRET), 500, "INTERNAL_ERROR"),
    (ZeroDivisionError(SECRET), 500, "INTERNAL_ERROR"),
])
def test_unexpected_failures_are_generic_and_leak_nothing(c: TestClient, monkeypatch: pytest.MonkeyPatch,
                                                          exc: Exception, status: int, code: str) -> None:
    def boom(*a: Any, **k: Any) -> None:
        raise exc

    for name in ("create_trade", "open_trade", "close_trade", "cancel_trade", "correct_event", "add_note", "get_trade",
                 "load_views"):
        monkeypatch.setattr(svc, name, boom)
    pid = "DIA-WIN-00001"
    calls = [
        c.post(OPS, json={"symbol": "WIN", "direction": "COMPRA", "contracts": 1}),
        c.post(f"{OPS}/{pid}/open", json={"entryPrice": "1"}),
        c.post(f"{OPS}/{pid}/close", json={"exitPrice": "1", "exitReason": "ALVO"}),
        c.post(f"{OPS}/{pid}/cancel", json={"reason": "x"}),
        c.post(f"{OPS}/{pid}/corrections", json={"eventId": 1, "reason": "x", "entryPrice": "1"}),
        c.post(f"{OPS}/{pid}/notes", json={"text": "x"}),
        c.get(f"{OPS}/{pid}"), c.get(OPS), c.get(f"{J}/stats"), c.get(f"{J}/digest/weekly"),
    ]
    for r in calls:
        assert r.status_code == status, r.text
        body = r.json()
        assert set(body) == {"error"} and body["error"]["code"] == code
        low = r.text.lower()
        for leaked in ("segredo", "hunter2", "select", "insert", "journal_", "uq_", "psycopg", "traceback",
                       "duplicate", "connection refused", "db.internal"):
            assert leaked not in low, f"vazou {leaked!r}: {r.text}"


def test_server_log_keeps_the_detail_that_the_client_never_sees(c: TestClient, monkeypatch: pytest.MonkeyPatch,
                                                                caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.setattr(svc, "get_trade", lambda *a, **k: (_ for _ in ()).throw(RuntimeError(SECRET)))
    with caplog.at_level("ERROR", logger="app.journal.api"):
        r = c.get(f"{OPS}/DIA-WIN-00001")
    assert r.status_code == 500 and "SEGREDO" not in r.text
    assert any("SEGREDO" in (rec.exc_text or "") or "SEGREDO" in caplog.text for rec in caplog.records)


def test_service_failures_roll_back_and_the_api_keeps_working(c: TestClient, engine: Engine,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    pid = opened(c)
    n = count(engine)
    real = svc._event_row

    def fail_once(*a: Any, **k: Any) -> Any:
        monkeypatch.setattr(svc, "_event_row", real)  # só a primeira chamada falha
        raise RuntimeError("falha injetada")

    monkeypatch.setattr(svc, "_event_row", fail_once)
    r = c.post(f"{OPS}/{pid}/notes", json={"text": "x", "occurredAt": iso(at(7))})
    assert r.status_code == 500 and count(engine) == n  # nada ficou gravado
    assert c.post(f"{OPS}/{pid}/notes", json={"text": "x", "occurredAt": iso(at(7))}).status_code == 201
    assert count(engine) == n + 1


# ----------------------------------------------------------------------------- cabeçalho imutável e escrita só em journal_*

def test_header_never_changes_through_the_api(c: TestClient, engine: Engine) -> None:
    pid = pid_of(new_op(c, plannedEntry="128000", plannedStop="127900", strategyLabel="s", setupNote="n"))
    with engine.connect() as k:
        frozen = [tuple(r) for r in k.execute(text("SELECT * FROM journal_trades")).all()]
    act(c, pid, "open", {"entryPrice": "128010", "occurredAt": iso(at(5))})
    act(c, pid, "notes", {"text": "x", "occurredAt": iso(at(6))})
    oid = c.get(f"{OPS}/{pid}").json()["events"][1]["id"]
    act(c, pid, "corrections", {"eventId": oid, "reason": "r", "entryPrice": "128005", "occurredAt": iso(at(7))})
    act(c, pid, "close", {"exitPrice": "128100", "exitReason": "ALVO", "occurredAt": iso(at(15))})
    for bad in ({"contracts": 99}, {"plannedEntry": "1"}, {"symbol": "WDO"}):
        assert c.post(f"{OPS}/{pid}/notes", json={"text": "x"} | bad).status_code == 422
    assert c.post(f"{OPS}/{pid}/open", json={"entryPrice": "1"}).status_code == 409
    with engine.connect() as k:
        assert [tuple(r) for r in k.execute(text("SELECT * FROM journal_trades")).all()] == frozen
    h = c.get(f"{OPS}/{pid}").json()["header"]
    assert (h["plannedEntry"], h["contracts"], h["strategyLabel"]) == ("128000", 2, "s")


def test_api_writes_only_journal_tables_and_never_updates_or_deletes(make_client, engine: Engine) -> None:  # type: ignore[no-untyped-def]
    c = make_client()
    stmts: list[str] = []

    def cap(conn, cursor, statement, params, context, executemany):  # type: ignore[no-untyped-def]
        stmts.append(statement)

    runner = c.app.state.runner  # type: ignore[attr-defined]
    eng = runner.sessions.kw["bind"]
    event.listen(eng, "before_cursor_execute", cap)
    try:
        pid = closed_op(c)
        c.get(OPS), c.get(f"{J}/stats"), c.get(f"{J}/digest/weekly")
        act(c, pid, "notes", {"text": "x", "occurredAt": iso(at(20))})
    finally:
        event.remove(eng, "before_cursor_execute", cap)
    assert stmts
    flat = [s.replace("FOR UPDATE", "") for s in stmts]
    assert not [s for s in flat if re.search(r"\b(UPDATE|DELETE|TRUNCATE|ALTER|DROP)\b", s, re.IGNORECASE)]
    writes = [s for s in flat if re.match(r"\s*INSERT\b", s, re.IGNORECASE)]
    assert writes and all(re.match(r"\s*INSERT INTO journal_(trades|events)\b", s, re.IGNORECASE) for s in writes)


# ----------------------------------------------------------------------------- isolamento

JOURNAL_API = ("journal_routes.py", "journal_schemas.py", "journal_errors.py")
FORBIDDEN = ("app.risk", "app.ai", "app.quant", "app.guards", "app.backtest", "app.data_providers", "app.db",
             "httpx", "requests", "socket", "urllib", "anthropic", "openai", "aiohttp")


def _imports(path: Path) -> list[str]:
    out: list[str] = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            out += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            out += [f"{node.module}.{a.name}" for a in node.names]  # `from app.services import journal` → app.services.journal
    return out


def test_journal_api_depends_only_on_service_domain_and_http_layer() -> None:
    for name in JOURNAL_API:
        for mod in _imports(APP / "api" / name):
            assert not any(mod == f or mod.startswith(f + ".") for f in FORBIDDEN), f"{name} importa {mod}"
            if mod.startswith("app."):
                assert mod.startswith(("app.api", "app.journal", "app.config", "app.services.journal",
                                       "app.services.runner")), f"{name} importa {mod}"


def test_routes_never_touch_the_database_directly() -> None:
    src = (APP / "api" / "journal_routes.py").read_text()
    assert not re.search(r"\.(commit|rollback|add|execute|flush|delete|merge)\(", src)
    assert "session.add" not in src and "INSERT" not in src and "UPDATE " not in src and "DELETE " not in src
    for name in JOURNAL_API:
        assert not re.search(r"place_order|send_order|submit_order|broker|/orders", (APP / "api" / name).read_text(),
                             re.IGNORECASE)


def test_risk_engine_and_domain_do_not_know_the_api() -> None:
    for pkg in ("risk", "journal", "backtest", "quant", "ai"):
        for f in (APP / pkg).rglob("*.py"):
            assert "journal_routes" not in f.read_text() and "app.api" not in f.read_text(), f
    code = "\n".join([
        f"import sys; sys.path.insert(0, {str(ROOT)!r})",
        "import app.risk, app.journal",
        "bad=[m for m in sys.modules if m.startswith('app.api') or m.startswith('fastapi')]",
        "assert not bad, bad",
    ])
    r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, cwd=ROOT, check=False,
                       timeout=60)
    assert r.returncode == 0, r.stderr


# ----------------------------------------------------------------------------- CORS para o frontend

def test_cors_allows_post_with_idempotency_key_and_exposes_the_replay_header(make_client) -> None:  # type: ignore[no-untyped-def]
    c = make_client()
    origin = "http://localhost:5173"
    pre = c.options(OPS, headers={"Origin": origin, "Access-Control-Request-Method": "POST",
                                  "Access-Control-Request-Headers": "content-type,idempotency-key"})
    assert pre.status_code == 200 and "idempotency-key" in pre.headers["access-control-allow-headers"].lower()
    assert "POST" in pre.headers["access-control-allow-methods"]
    bad = c.options(OPS, headers={"Origin": origin, "Access-Control-Request-Method": "DELETE"})
    assert bad.status_code == 400  # DELETE/PUT/PATCH nem são oferecidos ao navegador
    body = {"symbol": "WIN", "direction": "COMPRA", "contracts": 1, "registeredAt": iso(at(0))}
    c.post(OPS, json=body, headers={"Idempotency-Key": "cors-1", "Origin": origin})
    r = c.post(OPS, json=body, headers={"Idempotency-Key": "cors-1", "Origin": origin})
    assert r.headers["access-control-expose-headers"] == "Idempotent-Replayed"
    assert r.headers["Idempotent-Replayed"] == "true"
