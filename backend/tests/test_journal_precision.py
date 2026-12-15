"""Diário 8.2 (follow-up): precisão decimal. No máximo 4 casas, validado ANTES de qualquer INSERT, sem arredondar.

Vale para a criação (entrada, stop e alvos planejados) e para os eventos (ABERTA, ENCERRADA e CORRIGIDA).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal as D
from typing import Any

import pytest
from sqlalchemy import Engine, event, text
from sqlalchemy.orm import Session

from app.journal import JournalInputError
from app.services import journal as svc
from tests.journal_helpers import at

# valor informado -> valor exato esperado (Decimal) depois de gravado
VALID: list[tuple[Any, D]] = [
    ("128000", D(128000)), ("128000.5", D("128000.5")), ("128000.0001", D("128000.0001")),
    ("128000.00", D(128000)), ("128000.0000", D(128000)), ("128000.00000", D(128000)),  # zeros à direita: mesmo valor
    ("0.0002", D("0.0002")), ("1", D(1)), (5000.25, D("5000.25")), (128000, D(128000)),
    (128000.5, D("128000.5")), (D("127999.9999"), D("127999.9999")), ("9999999999.9999", D("9999999999.9999")),
]
INVALID: list[Any] = [
    "128000.00001", "128000.00005", "128000.12345", "0.00001", "1e-5", "1E-5", "9999999999.99999",
    0.1 + 0.2,  # 0.30000000000000004: seria arredondado em silêncio se não fosse recusado
    D("128000.12345"), D("0.00005"),
    "10000000000", "1e10", "99999999999.5",  # fora de NUMERIC(14,4)
    "1e30", "1E+28", "1e999999999", "9" * 40, "1e-999999999",  # expoentes extremos: recusa limpa, nunca InvalidOperation
    "-1", "0", "0.0000", "NaN", "Infinity", "-Infinity", "", "abc", True, False, [], {},
]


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


def inserts(stmts: list[str]) -> list[str]:
    return [s for s in stmts if re.match(r"\s*INSERT\b", s, re.IGNORECASE)]


def counts(engine: Engine) -> tuple[int, int]:
    with engine.connect() as c:
        return (int(c.execute(text("SELECT count(*) FROM journal_trades")).scalar_one()),
                int(c.execute(text("SELECT count(*) FROM journal_events")).scalar_one()))


def create(db: Session, **kw: Any) -> svc.Outcome:
    base: dict[str, Any] = {"symbol": "WIN", "direction": "COMPRA", "contracts": 1, "registered_at": at(0),
                            "now": at(1)}
    return svc.create_trade(db, **(base | kw))


def planned(db: Session, field: str, value: Any) -> svc.Outcome:
    """Cria a operação colocando `value` no campo testado, com o resto consistente com ele."""
    if field == "planned_entry":
        return create(db, planned_entry=value)
    if field == "planned_stop":
        return create(db, planned_entry="9999999999", planned_stop=value)  # compra: stop abaixo da entrada
    return create(db, planned_entry="0.0001", planned_targets=[value])  # compra: alvo acima da entrada


def raw_numeric(engine: Engine, column: str) -> D | None:
    with engine.connect() as c:
        return c.execute(text(f"SELECT {column} FROM journal_trades")).scalar_one()  # type: ignore[no-any-return]


# ----------------------------------------------------------------------------- criação

EDGE = D(9999999999)  # só cabe como entrada: stop/alvo precisam ficar do lado certo dela
CREATE_CASES = [(f, v, e) for f in ("planned_entry", "planned_stop", "planned_targets") for v, e in VALID
                if f == "planned_entry" or e < EDGE]


@pytest.mark.parametrize("field,value,exact", CREATE_CASES, ids=[f"{f}={v!r}" for f, v, _ in CREATE_CASES])
def test_creation_accepts_up_to_four_decimals_and_stores_the_exact_value(
        db: Session, engine: Engine, field: str, value: Any, exact: D) -> None:
    out = planned(db, field, value)
    h = out.view.header
    got = {"planned_entry": h.planned_entry, "planned_stop": h.planned_stop}.get(field)
    if field == "planned_targets":
        assert h.planned_targets == (exact,)
        with engine.connect() as c:
            assert c.execute(text("SELECT planned_targets FROM journal_trades")).scalar_one() == [format(exact.normalize(), "f")]
    else:
        assert got == exact  # o que o domínio devolve
        column = "planned_entry" if field == "planned_entry" else "planned_stop"
        assert raw_numeric(engine, column) == exact  # e o que está no banco, bit a bit (sem arredondamento)
    assert svc.get_trade(db, h.public_id).header == h


@pytest.mark.parametrize("field", ["planned_entry", "planned_stop", "planned_targets"])
@pytest.mark.parametrize("value", INVALID, ids=[repr(v) for v in INVALID])
def test_creation_rejects_before_any_insert(db: Session, engine: Engine, field: str, value: Any) -> None:
    with sql_log(engine) as stmts, pytest.raises(JournalInputError):
        planned(db, field, value)
    assert inserts(stmts) == [], "nada pode ser gravado antes de a validação recusar"
    assert counts(engine) == (0, 0)


def test_rounding_would_have_been_silent_in_the_database_itself(engine: Engine) -> None:
    """Por que a validação existe: o NUMERIC(14,4) do PostgreSQL arredondaria sem avisar."""
    with engine.connect() as c:
        assert c.execute(text("SELECT CAST('128000.12345' AS numeric(14,4))")).scalar_one() == D("128000.1235")
        assert c.execute(text("SELECT CAST('0.00005' AS numeric(14,4))")).scalar_one() == D("0.0001")


# ----------------------------------------------------------------------------- eventos

def planned_trade(db: Session) -> str:
    return create(db).view.header.public_id


def open_trade_(db: Session) -> str:
    pid = planned_trade(db)
    svc.open_trade(db, pid, "128000", occurred_at=at(5), now=at(6))
    return pid


def closed_trade_(db: Session) -> str:
    pid = open_trade_(db)
    svc.close_trade(db, pid, "128100", "ALVO", occurred_at=at(15), now=at(16))
    return pid


def do_open(db: Session, v: Any) -> svc.Outcome:
    return svc.open_trade(db, planned_trade(db), v, occurred_at=at(5), now=at(6))


def do_close(db: Session, v: Any) -> svc.Outcome:
    return svc.close_trade(db, open_trade_(db), v, "ALVO", occurred_at=at(15), now=at(16))


def do_correct_exit(db: Session, v: Any) -> svc.Outcome:
    pid = closed_trade_(db)
    cid = svc.get_trade(db, pid).events[2].id
    assert cid is not None
    return svc.correct_event(db, pid, cid, reason="ajuste", exit_price=v, occurred_at=at(30), now=at(31))


def do_correct_entry(db: Session, v: Any) -> svc.Outcome:
    pid = closed_trade_(db)
    oid = svc.get_trade(db, pid).events[1].id
    assert oid is not None
    return svc.correct_event(db, pid, oid, reason="ajuste", entry_price=v, occurred_at=at(30), now=at(31))


ACTIONS = {"ABERTA": do_open, "ENCERRADA": do_close, "CORRIGIDA(saida)": do_correct_exit,
           "CORRIGIDA(entrada)": do_correct_entry}


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("value,exact", VALID, ids=[repr(v) for v, _ in VALID])
def test_events_accept_up_to_four_decimals_and_keep_the_exact_value(
        db: Session, engine: Engine, action: str, value: Any, exact: D) -> None:
    out = ACTIONS[action](db, value)
    price = {"ABERTA": out.view.entry_price, "ENCERRADA": out.view.exit_price,
             "CORRIGIDA(saida)": out.view.exit_price, "CORRIGIDA(entrada)": out.view.entry_price}[action]
    assert price == exact
    key = "entry_price" if action in ("ABERTA", "CORRIGIDA(entrada)") else "exit_price"
    assert D(out.event.payload[key]) == exact  # texto Decimal exato no payload (nunca float)
    assert out.event.payload[key] == format(exact.normalize(), "f")
    again = svc.get_trade(db, out.view.header.public_id)
    assert again == out.view  # releitura do banco reproduz o mesmo preço


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("value", INVALID, ids=[repr(v) for v in INVALID])
def test_events_reject_before_any_insert(db: Session, engine: Engine, action: str, value: Any) -> None:
    # prepara o cenário sem o evento testado, depois mede só a tentativa inválida
    prep = {"ABERTA": planned_trade, "ENCERRADA": open_trade_, "CORRIGIDA(saida)": closed_trade_,
            "CORRIGIDA(entrada)": closed_trade_}[action](db)
    before = counts(engine)
    ev = svc.get_trade(db, prep).events
    with sql_log(engine) as stmts, pytest.raises(JournalInputError):
        if action == "ABERTA":
            svc.open_trade(db, prep, value, occurred_at=at(5), now=at(6))
        elif action == "ENCERRADA":
            svc.close_trade(db, prep, value, "ALVO", occurred_at=at(15), now=at(16))
        elif action == "CORRIGIDA(saida)":
            svc.correct_event(db, prep, ev[2].id or 0, reason="x", exit_price=value, occurred_at=at(30), now=at(31))
        else:
            svc.correct_event(db, prep, ev[1].id or 0, reason="x", entry_price=value, occurred_at=at(30), now=at(31))
    assert inserts(stmts) == []
    assert counts(engine) == before
    assert svc.get_trade(db, prep).events == ev  # histórico idêntico


def test_decimal_input_types_are_all_handled_without_float_noise(db: Session) -> None:
    """str, int, Decimal e float "curto" são equivalentes; o float é lido pela representação mais curta."""
    values = ["128000.1", 128000.1, D("128000.1")]
    prices = []
    for v in values:
        out = do_open(db, v)
        prices.append(out.view.entry_price)
    assert prices == [D("128000.1")] * 3


def test_boundaries_are_exact(db: Session) -> None:
    assert do_open(db, "9999999999.9999").view.entry_price == D("9999999999.9999")
    assert do_open(db, "0.0001").view.entry_price == D("0.0001")
    for bad in ("10000000000", "9999999999.99995", "0.00009", "0.00005"):
        with pytest.raises(JournalInputError):
            do_open(db, bad)


def test_four_decimals_error_message_names_the_field(db: Session) -> None:
    with pytest.raises(JournalInputError, match="entry_price.*4 casas"):
        do_open(db, "1.23456")
    with pytest.raises(JournalInputError, match="planned_stop.*4 casas"):
        create(db, planned_entry="200000", planned_stop="100.12345")
