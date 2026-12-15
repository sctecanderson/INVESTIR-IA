"""Auxiliares dos testes da API do Diário (sem lógica de produto)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi.testclient import TestClient

J = "/api/v1/journal"
OPS = f"{J}/operations"


def iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def new_op(c: TestClient, minutes: float = 0, key: str | None = None, **kw: Any) -> dict[str, Any]:
    from tests.journal_helpers import at

    body = {"symbol": "WIN", "direction": "COMPRA", "contracts": 2, "registeredAt": iso(at(minutes))} | kw
    r = c.post(OPS, json=body, headers={"Idempotency-Key": key} if key else {})
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def act(c: TestClient, pid: str, action: str, body: dict[str, Any], key: str | None = None, ok: bool = True) -> Any:
    r = c.post(f"{OPS}/{pid}/{action}", json=body, headers={"Idempotency-Key": key} if key else {})
    if ok:
        assert r.status_code in (200, 201), r.text
    return r


def pid_of(w: dict[str, Any]) -> str:
    return str(w["operation"]["header"]["publicId"])


def closed_op(c: TestClient, entry: str = "128000", exit_: str = "128100", reason: str = "ALVO", t0: float = 0,
              **kw: Any) -> str:
    """Operação completa REGISTRADA → ABERTA (t0+5) → ENCERRADA (t0+15)."""
    from tests.journal_helpers import at

    pid = pid_of(new_op(c, t0, **kw))
    act(c, pid, "open", {"entryPrice": entry, "occurredAt": iso(at(t0 + 5))})
    act(c, pid, "close", {"exitPrice": exit_, "exitReason": reason, "occurredAt": iso(at(t0 + 15))})
    return pid
