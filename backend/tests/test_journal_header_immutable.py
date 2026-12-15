"""Diário 8.2 (follow-up): o cabeçalho NUNCA muda depois da criação.

Toda mudança de estado e toda correção vivem só na trilha de eventos. Prova em três frentes: o conteúdo bruto do
cabeçalho no banco, o SQL realmente emitido e a forma do próprio modelo (sem coluna de estado).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from sqlalchemy import Engine, event, text
from sqlalchemy.orm import Session

from app.db.models import JournalTrade
from app.journal import JournalInputError, TransitionError
from app.services import journal as svc
from tests.journal_helpers import at

HEADER_COLUMNS = {
    "id", "public_id", "symbol", "direction", "contracts", "planned_entry", "planned_stop", "planned_targets",
    "signal_public_id", "diverges_from_signal", "strategy_label", "setup_note", "spec", "costs", "mode",
    "request_id", "request_hash", "created_at",
}


def header_rows(engine: Engine) -> list[tuple[Any, ...]]:
    """Todas as colunas de todas as linhas do cabeçalho, exatamente como estão no banco."""
    with engine.connect() as c:
        return [tuple(r) for r in c.execute(text("SELECT * FROM journal_trades ORDER BY id")).all()]


def n_events(engine: Engine) -> int:
    with engine.connect() as c:
        return int(c.execute(text("SELECT count(*) FROM journal_events")).scalar_one())


@contextmanager
def sql_log(engine: Engine) -> Iterator[list[str]]:
    stmts: list[str] = []

    def cap(conn, cursor, statement, params, context, executemany):  # type: ignore[no-untyped-def]
        stmts.append(statement)

    event.listen(engine, "before_cursor_execute", cap)
    try:
        yield stmts
    finally:
        event.remove(engine, "before_cursor_execute", cap)


def new(db: Session, **kw: Any) -> svc.Outcome:
    base: dict[str, Any] = {"symbol": "WIN", "direction": "COMPRA", "contracts": 3, "registered_at": at(0), "now": at(1),
                            "planned_entry": "128000", "planned_stop": "127900", "planned_targets": ["128100"],
                            "strategy_label": "rompimento", "setup_note": "nota do plano"}
    return svc.create_trade(db, **(base | kw))


def test_model_has_no_state_or_mutable_columns() -> None:
    cols = {c.name for c in JournalTrade.__table__.columns}
    assert cols == HEADER_COLUMNS, f"colunas inesperadas no cabeçalho: {cols ^ HEADER_COLUMNS}"
    assert not {c for c in cols if re.search(r"state|status|estado|closed|exit|pnl|result|updated", c)}


def test_every_service_operation_leaves_the_header_untouched(db: Session, engine: Engine) -> None:
    out = new(db, request_id="criar-1")
    pid = out.view.header.public_id
    frozen = header_rows(engine)
    assert len(frozen) == 1
    ids: dict[str, int] = {}

    def step(name: str, fn: Callable[[], svc.Outcome], *, grows: bool = True) -> None:
        before = n_events(engine)
        res = fn()
        assert header_rows(engine) == frozen, f"{name} alterou o cabeçalho"
        assert n_events(engine) == before + (1 if grows else 0), f"{name}: contagem de eventos"
        assert res.view.header == out.view.header, f"{name}: cabeçalho projetado mudou"
        assert svc.get_trade(db, pid).header == out.view.header

    step("abrir", lambda: svc.open_trade(db, pid, "128010", occurred_at=at(5), now=at(6), request_id="a"))
    ids["aberta"] = svc.get_trade(db, pid).events[1].id or 0
    step("nota", lambda: svc.add_note(db, pid, "observação", occurred_at=at(7), now=at(8)))
    step("corrigir entrada", lambda: svc.correct_event(db, pid, ids["aberta"], reason="entrada errada",
                                                       entry_price="128005", occurred_at=at(9), now=at(10)))
    step("repetir abertura (idempotente)",
         lambda: svc.open_trade(db, pid, "128010", occurred_at=at(5), now=at(60), request_id="a"), grows=False)
    step("encerrar", lambda: svc.close_trade(db, pid, "128100", "ALVO", occurred_at=at(15), now=at(16)))
    ids["encerrada"] = svc.get_trade(db, pid).events[-1].id or 0
    step("corrigir saída", lambda: svc.correct_event(db, pid, ids["encerrada"], reason="saída errada",
                                                     exit_price="128090", exit_reason="MANUAL",
                                                     occurred_at=at(20), now=at(21)))
    step("repetir criação (idempotente)", lambda: new(db, request_id="criar-1"), grows=False)
    # a projeção mudou (trilha), o cabeçalho não
    v = svc.get_trade(db, pid)
    assert v.state == "ENCERRADA" and v.entry_price != v.header.planned_entry and v.corrections == 2
    assert v.header.planned_entry == out.view.header.planned_entry and v.header.contracts == 3


@pytest.mark.parametrize("path", ["cancelar_planejada", "anular_aberta"])
def test_cancel_paths_do_not_touch_the_header(db: Session, engine: Engine, path: str) -> None:
    pid = new(db).view.header.public_id
    if path == "anular_aberta":
        svc.open_trade(db, pid, "128000", occurred_at=at(5), now=at(6))
    frozen = header_rows(engine)
    out = svc.cancel_trade(db, pid, "motivo", occurred_at=at(7), now=at(8))
    assert out.view.state == ("CANCELADA" if path == "cancelar_planejada" else "ANULADA")
    assert header_rows(engine) == frozen


def test_rejected_and_failed_operations_do_not_touch_the_header(db: Session, engine: Engine) -> None:
    pid = new(db, request_id="c").view.header.public_id
    frozen, events = header_rows(engine), n_events(engine)
    attempts: list[tuple[type[Exception], Callable[[], object]]] = [
        (TransitionError, lambda: svc.close_trade(db, pid, "128100", "ALVO", occurred_at=at(5), now=at(6))),
        (JournalInputError, lambda: svc.open_trade(db, pid, "128000.00001", occurred_at=at(5), now=at(6))),
        (JournalInputError, lambda: svc.cancel_trade(db, pid, " ", occurred_at=at(5), now=at(6))),
        (svc.IdempotencyConflict, lambda: new(db, request_id="c", contracts=9)),
        (JournalInputError, lambda: svc.append_event(db, pid, "ABERTA", payload={"contracts": 99}, now=at(6))),
        (JournalInputError, lambda: svc.append_event(db, pid, "ABERTA", payload={"entry_price": "1",
                                                                                 "planned_stop": "1"}, now=at(6))),
    ]
    for err, call in attempts:
        with pytest.raises(err):
            call()
        assert header_rows(engine) == frozen and n_events(engine) == events


def test_no_header_field_is_accepted_as_an_event_payload(db: Session, engine: Engine) -> None:
    """Campos do cabeçalho não passam por evento algum. O payload é VÁLIDO em tudo o mais, para que só a lista de
    campos aceitos do serviço possa recusá-lo (não o domínio por falta de preço)."""
    pid = new(db).view.header.public_id
    svc.open_trade(db, pid, "128000", occurred_at=at(5), now=at(6))
    oid = svc.get_trade(db, pid).events[1].id or 0
    valid = {"ABERTA": {"entry_price": "128000"}, "ENCERRADA": {"exit_price": "128100", "exit_reason": "ALVO"},
             "NOTA": {"text": "ok"}, "CORRIGIDA": {"entry_price": "128001"}}
    frozen, events = header_rows(engine), n_events(engine)
    for field in ("contracts", "direction", "symbol", "planned_entry", "planned_stop", "planned_targets",
                  "strategy_label", "setup_note", "spec", "costs", "mode", "public_id", "signal_public_id"):
        for type_, payload in valid.items():
            extra = {"corrects": oid, "reason": "x"} if type_ == "CORRIGIDA" else {}
            with pytest.raises(JournalInputError, match="campos não aceitos"):
                svc.append_event(db, pid, type_, payload=payload | {field: 1}, occurred_at=at(7), now=at(8), **extra)
    assert header_rows(engine) == frozen and n_events(engine) == events
    # controle: o mesmo payload sem o campo extra é aceito (o teste não passa por outro motivo)
    assert svc.add_note(db, pid, "ok", occurred_at=at(7), now=at(8)).view.notes == ("ok",)


def test_the_service_emits_no_update_delete_or_second_insert_on_the_header(db: Session, engine: Engine) -> None:
    pid = new(db).view.header.public_id  # a criação é o ÚNICO momento em que o cabeçalho é escrito
    with sql_log(engine) as stmts:
        svc.open_trade(db, pid, "128000", occurred_at=at(5), now=at(6))
        svc.add_note(db, pid, "n", occurred_at=at(7), now=at(8))
        oid = svc.get_trade(db, pid).events[1].id or 0
        svc.correct_event(db, pid, oid, reason="x", entry_price="128001", occurred_at=at(9), now=at(10))
        svc.close_trade(db, pid, "128100", "ALVO", occurred_at=at(15), now=at(16))
        svc.load_views(db)
    flat = [s.replace("FOR UPDATE", "") for s in stmts]
    assert not [s for s in flat if re.search(r"\b(UPDATE|DELETE|TRUNCATE)\b", s, re.IGNORECASE)]
    assert not [s for s in flat if re.match(r"\s*INSERT INTO journal_trades", s, re.IGNORECASE)]
    assert len([s for s in flat if re.match(r"\s*INSERT INTO journal_events", s, re.IGNORECASE)]) == 4


def test_orm_objects_loaded_by_the_service_are_never_dirty(db: Session) -> None:
    pid = new(db).view.header.public_id
    svc.open_trade(db, pid, "128000", occurred_at=at(5), now=at(6))
    assert not db.dirty and not db.new and not db.deleted
    row = db.query(JournalTrade).one()
    assert row.public_id == pid and not db.is_modified(row)


def test_header_rows_of_other_trades_are_also_untouched(db: Session, engine: Engine) -> None:
    a, b = new(db).view.header.public_id, new(db, direction="VENDA", planned_stop="128100",
                                                 planned_targets=["127900"]).view.header.public_id
    frozen = header_rows(engine)
    svc.open_trade(db, a, "128000", occurred_at=at(5), now=at(6))
    svc.cancel_trade(db, b, "não entrei", occurred_at=at(5), now=at(6))
    svc.close_trade(db, a, "127950", "STOP", occurred_at=at(15), now=at(16))
    assert header_rows(engine) == frozen and len(frozen) == 2
