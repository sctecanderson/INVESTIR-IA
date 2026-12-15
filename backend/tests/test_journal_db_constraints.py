"""Diário 8.2 (commit 2): garantias do PRÓPRIO banco, sem passar pelo serviço (SQL cru e ORM).

Mostram que append-only, unicidade e integridade valem para qualquer cliente, mesmo com um bug no serviço.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.db.models import JournalEvent, JournalTrade
from app.services import journal as svc
from tests.journal_helpers import at

TRADE = ("INSERT INTO journal_trades (symbol, direction, contracts, planned_targets, diverges_from_signal, spec, costs) "
         "VALUES (:symbol, :direction, :contracts, CAST('[]' AS jsonb), false, CAST('{}' AS jsonb), "
         "CAST('{}' AS jsonb)) RETURNING id")
EVENT = ("INSERT INTO journal_events (trade_id, type, occurred_at, payload, corrects_event_id, reason, request_id, "
         "request_hash) VALUES (:t, :ty, now(), CAST('{}' AS jsonb), :c, :r, :rid, :rh) RETURNING id")


def trade(conn: Any, **kw: Any) -> int:
    base = {"symbol": "WIN", "direction": "COMPRA", "contracts": 1}
    return int(conn.execute(text(TRADE), base | kw).scalar_one())


def event(conn: Any, t: int, ty: str, *, c: int | None = None, r: str | None = None, rid: str | None = None) -> int:
    return int(conn.execute(text(EVENT), {"t": t, "ty": ty, "c": c, "r": r, "rid": rid,
                                          "rh": "h" if rid else None}).scalar_one())


def registered(conn: Any, **kw: Any) -> int:
    t = trade(conn, **kw)
    event(conn, t, "REGISTRADA")
    return t


def opened(conn: Any) -> int:
    t = registered(conn)
    event(conn, t, "ABERTA")
    return t


# ----------------------------------------------------------------------------- append-only

def test_update_and_delete_of_events_are_refused(db: Session, engine: Engine) -> None:
    svc.create_trade(db, symbol="WIN", direction="COMPRA", contracts=1, registered_at=at(0), now=at(1))
    for sql in ("UPDATE journal_events SET reason = 'x'", "UPDATE journal_events SET payload = '{}'::jsonb",
                "UPDATE journal_events SET type = 'NOTA'", "UPDATE journal_events SET trade_id = trade_id",
                "DELETE FROM journal_events"):
        with pytest.raises(DBAPIError, match="append-only"), engine.begin() as c:
            c.execute(text(sql))
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM journal_events")).scalar_one() == 1
        assert c.execute(text("SELECT type, reason FROM journal_events")).one() == ("REGISTRADA", None)


def test_update_and_delete_of_trade_headers_are_refused(db: Session, engine: Engine) -> None:
    svc.create_trade(db, symbol="WIN", direction="COMPRA", contracts=1, registered_at=at(0), now=at(1))
    for sql in ("UPDATE journal_trades SET contracts = 99", "UPDATE journal_trades SET direction = 'VENDA'",
                "UPDATE journal_trades SET spec = '{}'::jsonb", "DELETE FROM journal_trades"):
        with pytest.raises(DBAPIError, match="append-only"), engine.begin() as c:
            c.execute(text(sql))
    with engine.connect() as c:
        assert c.execute(text("SELECT contracts, direction FROM journal_trades")).one() == (1, "COMPRA")


def test_orm_cannot_update_or_delete_either(db: Session) -> None:
    svc.create_trade(db, symbol="WIN", direction="COMPRA", contracts=1, registered_at=at(0), now=at(1))
    ev = db.query(JournalEvent).one()
    ev.reason = "alterado"
    with pytest.raises(DBAPIError, match="append-only"):
        db.commit()
    db.rollback()
    db.delete(db.query(JournalEvent).one())
    with pytest.raises(DBAPIError, match="append-only"):
        db.commit()
    db.rollback()
    tr = db.query(JournalTrade).one()
    tr.contracts = 50
    with pytest.raises(DBAPIError, match="append-only"):
        db.commit()
    db.rollback()
    db.delete(db.query(JournalTrade).one())
    with pytest.raises(DBAPIError, match="append-only"):
        db.commit()
    db.rollback()
    assert db.query(JournalEvent).count() == 1 and db.query(JournalTrade).one().contracts == 1


def test_row_lock_is_still_allowed_because_only_update_and_delete_are_blocked(db: Session) -> None:
    t = svc.create_trade(db, symbol="WIN", direction="COMPRA", contracts=1, registered_at=at(0), now=at(1))
    assert db.execute(text("SELECT id FROM journal_trades WHERE public_id = :p FOR UPDATE"),
                      {"p": t.view.header.public_id}).scalar_one()
    db.rollback()


# ----------------------------------------------------------------------------- unicidade por operação

@pytest.mark.parametrize("first,second", [
    (["REGISTRADA"], "REGISTRADA"),
    (["REGISTRADA", "ABERTA"], "ABERTA"),
    (["REGISTRADA", "ABERTA", "ENCERRADA"], "ENCERRADA"),
    (["REGISTRADA", "ABERTA", "ENCERRADA"], "CANCELADA"),
    (["REGISTRADA", "CANCELADA"], "CANCELADA"),
    (["REGISTRADA", "ABERTA", "CANCELADA"], "ENCERRADA"),
])
def test_database_refuses_duplicate_milestones(engine: Engine, first: list[str], second: str) -> None:
    with engine.begin() as c:
        t = trade(c)
        for ty in first:
            event(c, t, ty)
    with pytest.raises(IntegrityError, match="uq_journal_one"), engine.begin() as c:
        event(c, t, second)
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM journal_events WHERE trade_id = :t"),
                         {"t": t}).scalar_one() == len(first)


def test_notes_and_corrections_may_repeat(engine: Engine) -> None:
    with engine.begin() as c:
        t = opened(c)
        event(c, t, "NOTA")
        event(c, t, "NOTA")
        ab = c.execute(text("SELECT id FROM journal_events WHERE type='ABERTA'")).scalar_one()
        event(c, t, "CORRIGIDA", c=ab, r="a")
        event(c, t, "CORRIGIDA", c=ab, r="b")


def test_request_id_is_unique_per_trade_only(engine: Engine) -> None:
    with engine.begin() as c:
        a, b = registered(c), registered(c)
        event(c, a, "NOTA", rid="r")
        event(c, b, "NOTA", rid="r")  # outra operação: permitido
    with pytest.raises(IntegrityError, match="uq_journal_event_request"), engine.begin() as c:
        event(c, a, "NOTA", rid="r")
    with engine.begin() as c:
        event(c, a, "NOTA")  # sem request_id pode repetir
        event(c, a, "NOTA")


def test_trade_request_id_is_unique(engine: Engine) -> None:
    ins = ("INSERT INTO journal_trades (symbol, direction, contracts, planned_targets, diverges_from_signal, spec, "
           "costs, request_id, request_hash) VALUES ('WIN','COMPRA',1,'[]','false','{}','{}', 'x', 'h')")
    with engine.begin() as c:
        c.execute(text(ins))
        event(c, c.execute(text("SELECT max(id) FROM journal_trades")).scalar_one(), "REGISTRADA")
    with pytest.raises(IntegrityError, match="uq_journal_trades_request_id"), engine.begin() as c:
        c.execute(text(ins))


# ----------------------------------------------------------------------------- integridade cabeçalho × histórico

def test_trade_without_history_is_refused_at_commit(engine: Engine) -> None:
    with pytest.raises(DBAPIError, match="sem evento REGISTRADA"), engine.begin() as c:
        trade(c)
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM journal_trades")).scalar_one() == 0


def test_trade_and_registered_event_in_same_transaction_is_fine(engine: Engine) -> None:
    with engine.begin() as c:
        registered(c)
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM journal_trades")).scalar_one() == 1


def test_event_before_registration_is_refused(engine: Engine) -> None:
    with pytest.raises(DBAPIError, match="exige evento REGISTRADA"), engine.begin() as c:
        t = trade(c)
        event(c, t, "ABERTA")
        event(c, t, "REGISTRADA")


def test_close_without_open_is_refused(engine: Engine) -> None:
    with engine.begin() as c:
        t = registered(c)
    with pytest.raises(DBAPIError, match="ENCERRADA exige evento ABERTA"), engine.begin() as c:
        event(c, t, "ENCERRADA")


def test_event_for_unknown_trade_is_refused(engine: Engine) -> None:
    with pytest.raises(IntegrityError), engine.begin() as c:
        event(c, 424242, "REGISTRADA")


# ----------------------------------------------------------------------------- correções

def test_correction_must_point_to_an_event_of_the_same_trade(engine: Engine) -> None:
    with engine.begin() as c:
        a, b = opened(c), opened(c)
        ab_a = c.execute(text("SELECT id FROM journal_events WHERE trade_id=:t AND type='ABERTA'"), {"t": a}).scalar_one()
    with pytest.raises(IntegrityError, match="fk_journal_event_corrects_same_trade"), engine.begin() as c:
        event(c, b, "CORRIGIDA", c=ab_a, r="x")  # evento de OUTRA operação
    with engine.begin() as c:
        event(c, a, "CORRIGIDA", c=ab_a, r="x")  # da mesma: aceito


def test_corrects_pointer_rules(engine: Engine) -> None:
    with engine.begin() as c:
        t = opened(c)
        ab = c.execute(text("SELECT id FROM journal_events WHERE type='ABERTA'")).scalar_one()
    with pytest.raises(IntegrityError, match="ck_journal_event_corrects"), engine.begin() as c:
        event(c, t, "CORRIGIDA", c=None, r="x")  # CORRIGIDA sem alvo
    with pytest.raises(IntegrityError, match="ck_journal_event_corrects"), engine.begin() as c:
        event(c, t, "NOTA", c=ab)  # alvo em evento que não é correção
    with pytest.raises(IntegrityError, match="fk_journal_event_corrects_same_trade"), engine.begin() as c:
        event(c, t, "CORRIGIDA", c=99999, r="x")  # alvo inexistente


# ----------------------------------------------------------------------------- CHECKs e FKs

@pytest.mark.parametrize("kw,name", [
    ({"symbol": "PETR4"}, "ck_journal_trade_symbol"), ({"direction": "LONG"}, "ck_journal_trade_direction"),
    ({"contracts": 0}, "ck_journal_trade_contracts"), ({"contracts": 10_001}, "ck_journal_trade_contracts"),
])
def test_trade_check_constraints(engine: Engine, kw: dict[str, Any], name: str) -> None:
    with pytest.raises(IntegrityError, match=name), engine.begin() as c:
        registered(c, **kw)


@pytest.mark.parametrize("sql,name", [
    ("UPDATE_MODE", "ck_journal_trade_mode"),
    ("ENTRY", "ck_journal_trade_entry"),
    ("LABEL", "ck_journal_trade_label"),
    ("PAIR", "ck_journal_trade_request_pair"),
])
def test_trade_other_checks(engine: Engine, sql: str, name: str) -> None:
    extra = {"UPDATE_MODE": ("mode", "'REAL'"), "ENTRY": ("planned_entry", "-1"),
             "LABEL": ("strategy_label", "repeat('x', 501)"), "PAIR": ("request_id", "'sem-hash'")}[sql]
    stmt = (f"INSERT INTO journal_trades (symbol, direction, contracts, planned_targets, diverges_from_signal, spec, "
            f"costs, {extra[0]}) VALUES ('WIN','COMPRA',1,'[]','false','{{}}','{{}}', {extra[1]})")
    with pytest.raises(IntegrityError, match=name), engine.begin() as c:
        c.execute(text(stmt))


def test_event_check_constraints(engine: Engine) -> None:
    with engine.begin() as c:
        t = registered(c)
    with pytest.raises(IntegrityError, match="ck_journal_event_type"), engine.begin() as c:
        event(c, t, "EXECUTADA")
    with pytest.raises(IntegrityError, match="ck_journal_event_reason"), engine.begin() as c:
        event(c, t, "NOTA", r="x" * 501)
    with pytest.raises(IntegrityError, match="ck_journal_event_request_pair"), engine.begin() as c:
        c.execute(text("INSERT INTO journal_events (trade_id,type,occurred_at,payload,request_id) "
                       "VALUES (:t,'NOTA',now(),'{}','sem-hash')"), {"t": t})


def test_signal_link_must_exist(engine: Engine) -> None:
    with pytest.raises(IntegrityError, match="signal_public_id"), engine.begin() as c:
        c.execute(text("INSERT INTO journal_trades (symbol, direction, contracts, planned_targets, "
                       "diverges_from_signal, spec, costs, signal_public_id) VALUES "
                       "('WIN','COMPRA',1,'[]','false','{}','{}','SIM-WIN-99999')"))
