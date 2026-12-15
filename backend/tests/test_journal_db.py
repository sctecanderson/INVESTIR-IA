"""Diário 8.2 (commit 2): persistência no PostgreSQL REAL — ciclo de vida, correções, validação, idempotência, rollback.

Nada aqui usa mock no lugar do banco. Falhas são injetadas só para provar o rollback.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from decimal import Decimal as D
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.journal import Event, JournalCosts, JournalInputError, TransitionError, project
from app.journal.numbers import money
from app.services import journal as svc
from app.services.journal import IdempotencyConflict, TradeNotFound
from app.services.journal_risk import to_closed_trades
from tests.journal_helpers import at
from tests.test_database import signal, snapshot

COSTS = JournalCosts(D("0.50"), D(5), D(1))  # custos não nulos para provar o snapshot e o líquido


def count(engine: Engine, table: str = "journal_events") -> int:
    with engine.connect() as c:
        return int(c.execute(text(f"SELECT count(*) FROM {table}")).scalar_one())


def make(db: Session, **kw: Any) -> svc.Outcome:
    base: dict[str, Any] = {"symbol": "WIN", "direction": "COMPRA", "contracts": 2, "registered_at": at(0),
                            "now": at(1)}
    return svc.create_trade(db, **(base | kw))


def full(db: Session, **kw: Any) -> svc.Outcome:
    """REGISTRADA → ABERTA → ENCERRADA."""
    t = make(db, **kw)
    svc.open_trade(db, t.view.header.public_id, "128000", occurred_at=at(5), now=at(6))
    return svc.close_trade(db, t.view.header.public_id, "128100", "ALVO", occurred_at=at(15), now=at(16))


# ----------------------------------------------------------------------------- criação e leitura

def test_create_and_read_back(db: Session, engine: Engine) -> None:
    out = make(db, planned_entry="128000", planned_stop="127900", planned_targets=["128100", "128200"],
               strategy_label="rompimento", setup_note="teste", costs=COSTS)
    v = out.view
    assert re.fullmatch(r"DIA-WIN-\d{5}", v.header.public_id)
    assert v.state == "PLANEJADA" and not out.replayed and out.event.type == "REGISTRADA"
    with Session(engine) as fresh:  # outra sessão: o que foi gravado, não o que está em memória
        again = svc.get_trade(fresh, v.header.public_id)
        by_id = svc.get_trade(fresh, int(v.header.public_id.split("-")[-1]))
    assert again == v and by_id == v
    h = again.header
    assert (h.symbol, h.direction, h.contracts) == ("WIN", "COMPRA", 2)
    assert (h.planned_entry, h.planned_stop, h.planned_targets) == (D(128000), D(127900), (D(128100), D(128200)))
    assert h.costs == COSTS and h.spec.homologated is False
    assert (h.strategy_label, h.setup_note) == ("rompimento", "teste")
    with engine.connect() as c:
        row = c.execute(text("SELECT mode, spec, costs FROM journal_trades")).one()
    assert row.mode == "SIMULADO" and row.spec["status"] == "DEMONSTRACAO_NAO_HOMOLOGADA"
    assert row.costs == COSTS.snapshot()


def test_unknown_trade_raises(db: Session) -> None:
    with pytest.raises(TradeNotFound):
        svc.get_trade(db, 999)
    with pytest.raises(TradeNotFound):
        svc.get_trade(db, "DIA-WIN-99999")
    with pytest.raises(TradeNotFound):
        svc.open_trade(db, 999, "128000", now=at(1))


def test_full_lifecycle_matches_in_memory_projection(db: Session, engine: Engine) -> None:
    out = full(db, costs=COSTS)
    v = svc.get_trade(db, out.view.header.public_id)
    assert v.state == "ENCERRADA" and v.in_pnl
    # o MESMO histórico, projetado em memória pelo domínio, dá exatamente o mesmo resultado
    mem = project(v.header, list(v.events))
    assert mem == v
    r = v.result
    assert r is not None
    assert r.gross == D("40.00") and r.fees == D("2.00") and r.execution_cost == D("6.00")  # 100 pts*0,20*2; 2*0,5*2; (5+10)*0,2*2
    assert r.net == r.gross - r.costs_total == D("32.00")
    with engine.connect() as c:
        snap = c.execute(text("SELECT result_snapshot FROM journal_events WHERE type='ENCERRADA'")).scalar_one()
    assert snap == r.to_dict()


def test_events_recorded_in_order_with_audit_fields(db: Session, engine: Engine) -> None:
    out = full(db)
    svc.add_note(db, out.view.header.public_id, "  revisado  ", occurred_at=at(20), now=at(21))
    v = svc.get_trade(db, out.view.header.public_id)
    assert [e.type for e in v.events] == ["REGISTRADA", "ABERTA", "ENCERRADA", "NOTA"]
    ids = [e.id for e in v.events]
    assert ids == sorted(ids) and len(set(ids)) == 4
    assert all(e.recorded_at is not None for e in v.events)
    assert v.notes == ("revisado",)
    assert v.events[1].payload == {"entry_price": "128000"}  # Decimal como texto, sem float
    assert v.events[2].payload == {"exit_price": "128100", "exit_reason": "ALVO"}


def test_correction_appends_and_keeps_original_event(db: Session, engine: Engine) -> None:
    out = full(db)
    pid = out.view.header.public_id
    opened_id, closed_id = out.view.events[1].id, out.view.events[2].id
    assert opened_id is not None and closed_id is not None
    before = out.view.result
    assert before is not None and before.net == D("40.00")
    svc.correct_event(db, pid, closed_id, reason="preço digitado errado", exit_price="128050", occurred_at=at(30),
                      now=at(31))
    svc.correct_event(db, pid, opened_id, reason="entrada errada", entry_price="127990", occurred_at=at(32), now=at(33))
    v = svc.get_trade(db, pid)
    assert v.corrections == 2 and v.state == "ENCERRADA"
    assert v.exit_price == D(128050) and v.entry_price == D(127990)
    assert v.result is not None and v.result.net == D("24.00")  # (128050 − 127990) pts × R$ 0,20 × 2
    with engine.connect() as c:
        rows = c.execute(text("SELECT id, type, payload, result_snapshot FROM journal_events ORDER BY id")).all()
    assert [r.type for r in rows] == ["REGISTRADA", "ABERTA", "ENCERRADA", "CORRIGIDA", "CORRIGIDA"]
    assert rows[1].payload == {"entry_price": "128000"}  # originais intactos
    assert rows[2].payload == {"exit_price": "128100", "exit_reason": "ALVO"}
    assert rows[2].result_snapshot == before.to_dict()  # resultado antigo preservado na trilha
    assert rows[3].result_snapshot is not None and rows[3].result_snapshot != rows[2].result_snapshot
    with engine.connect() as c:
        pointers = c.execute(text("SELECT corrects_event_id FROM journal_events WHERE type='CORRIGIDA' ORDER BY id")).scalars().all()
    assert pointers == [closed_id, opened_id]


def test_correction_needs_reason_and_valid_target(db: Session, engine: Engine) -> None:
    out = full(db)
    pid, cid = out.view.header.public_id, out.view.events[2].id
    assert cid is not None
    n = count(engine)
    with pytest.raises(JournalInputError):
        svc.correct_event(db, pid, cid, reason="  ", exit_price="128050", now=at(40), occurred_at=at(30))
    with pytest.raises(JournalInputError):  # evento inexistente
        svc.correct_event(db, pid, 99999, reason="x", exit_price="128050", now=at(40), occurred_at=at(30))
    with pytest.raises(JournalInputError):  # aponta REGISTRADA (não corrigível)
        svc.correct_event(db, pid, out.view.events[0].id or 0, reason="x", exit_price="128050", now=at(40),
                          occurred_at=at(30))
    with pytest.raises(JournalInputError):  # campo que não pertence ao evento corrigido
        svc.correct_event(db, pid, cid, reason="x", entry_price="1", now=at(40), occurred_at=at(30))
    assert count(engine) == n


def test_cancel_planned_and_void_open(db: Session, engine: Engine) -> None:
    p = make(db)
    c = svc.cancel_trade(db, p.view.header.public_id, "não entrei", occurred_at=at(3), now=at(4))
    assert c.view.state == "CANCELADA" and not c.view.in_pnl and c.view.close_reason == "não entrei"
    o = make(db)
    svc.open_trade(db, o.view.header.public_id, "128000", occurred_at=at(5), now=at(6))
    a = svc.cancel_trade(db, o.view.header.public_id, "lançamento indevido", occurred_at=at(7), now=at(8))
    assert a.view.state == "ANULADA" and not a.view.in_pnl
    n = count(engine)
    with pytest.raises(JournalInputError):  # justificativa obrigatória
        svc.cancel_trade(db, make(db).view.header.public_id, " ", now=at(9), occurred_at=at(3))
    assert count(engine) == n + 1  # só o REGISTRADA da operação recém-criada
    with pytest.raises(TransitionError):  # terminal não aceita mais nada
        svc.open_trade(db, p.view.header.public_id, "128000", occurred_at=at(10), now=at(11))


@pytest.mark.parametrize("step", ["close_planned", "open_twice", "close_twice", "future", "exit_before_entry",
                                  "bad_reason", "non_positive"])
def test_invalid_events_write_nothing(db: Session, engine: Engine, step: str) -> None:
    t = make(db)
    pid = t.view.header.public_id
    if step == "close_planned":
        action = lambda: svc.close_trade(db, pid, "128100", "ALVO", occurred_at=at(5), now=at(6))
        err: type[Exception] = TransitionError
    else:
        svc.open_trade(db, pid, "128000", occurred_at=at(5), now=at(6))
        err = JournalInputError
        action = {
            "open_twice": lambda: svc.open_trade(db, pid, "128000", occurred_at=at(7), now=at(8)),
            "close_twice": lambda: (svc.close_trade(db, pid, "128100", "ALVO", occurred_at=at(7), now=at(8)),
                                    svc.close_trade(db, pid, "128100", "ALVO", occurred_at=at(9), now=at(10))),
            "future": lambda: svc.close_trade(db, pid, "128100", "ALVO", occurred_at=at(99), now=at(10)),
            "exit_before_entry": lambda: svc.close_trade(db, pid, "128100", "ALVO", occurred_at=at(2), now=at(10)),
            "bad_reason": lambda: svc.close_trade(db, pid, "128100", "QUALQUER", occurred_at=at(7), now=at(8)),
            "non_positive": lambda: svc.close_trade(db, pid, "0", "ALVO", occurred_at=at(7), now=at(8)),
        }[step]
    n = count(engine)
    with pytest.raises(err):
        action()
    # close_twice grava o primeiro fechamento (válido) e recusa só o segundo
    assert count(engine) == n + (1 if step == "close_twice" else 0)
    assert svc.get_trade(db, pid).state == ("ENCERRADA" if step == "close_twice" else
                                            "PLANEJADA" if step == "close_planned" else "ABERTA")


@pytest.mark.parametrize("kw", [
    {"symbol": "PETR4"}, {"direction": "LONG"}, {"contracts": 0}, {"contracts": 10_001}, {"contracts": True},
    {"contracts": 1.5}, {"planned_entry": "128000.12345"}, {"planned_entry": "0"}, {"planned_entry": "abc"},
    {"planned_entry": "1e12"}, {"planned_entry": "128000", "planned_stop": "128100"},
    {"planned_entry": "128000", "planned_targets": ["127900"]}, {"strategy_label": "x" * 501},
    {"setup_note": "x" * 501}, {"request_id": ""}, {"request_id": "r" * 81}, {"signal_id": "SIM-WIN-99999"},
])
def test_invalid_creation_writes_nothing(db: Session, engine: Engine, kw: dict[str, Any]) -> None:
    with pytest.raises((JournalInputError, ValueError)):
        make(db, **kw)
    assert count(engine, "journal_trades") == 0 and count(engine) == 0


def test_event_payload_must_follow_contract(db: Session, engine: Engine) -> None:
    pid = make(db).view.header.public_id
    n = count(engine)
    with pytest.raises(JournalInputError):
        svc.append_event(db, pid, "ABERTA", payload={"entry_price": "128000", "extra": 1}, now=at(5),
                         occurred_at=at(4))
    with pytest.raises(JournalInputError):
        svc.append_event(db, pid, "ABERTA", payload={"entry_price": "128000.00001"}, now=at(5), occurred_at=at(4))
    with pytest.raises(JournalInputError):
        svc.append_event(db, pid, "REGISTRADA", now=at(5))  # só a criação registra
    with pytest.raises(JournalInputError):
        svc.append_event(db, pid, "FOO", now=at(5))
    with pytest.raises(JournalInputError):  # só CORRIGIDA aponta evento
        svc.append_event(db, pid, "NOTA", payload={"text": "x"}, corrects=1, now=at(5))
    with pytest.raises(JournalInputError):
        svc.add_note(db, pid, "   ", now=at(5), occurred_at=at(4))
    with pytest.raises(JournalInputError):
        svc.add_note(db, pid, "x" * 501, now=at(5), occurred_at=at(4))
    assert count(engine) == n


# ----------------------------------------------------------------------------- listagem, as_of e ponte

def test_list_filters_and_order(db: Session) -> None:
    a = make(db)  # WIN, PLANEJADA
    b = make(db, symbol="WDO")
    c = full(db)  # WIN, ENCERRADA
    ids = [v.header.public_id for v in svc.load_views(db)]
    assert ids == [a.view.header.public_id, b.view.header.public_id, c.view.header.public_id]
    assert [v.header.symbol for v in svc.load_views(db, symbol="WDO")] == ["WDO"]
    assert [v.header.public_id for v in svc.load_views(db, state="ENCERRADA")] == [c.view.header.public_id]
    assert svc.list_trades(db, state="ABERTA") == []
    assert re.fullmatch(r"DIA-WDO-\d{5}", b.view.header.public_id)


def test_as_of_reproduces_past_state(db: Session, engine: Engine) -> None:
    t = make(db)
    pid = t.view.header.public_id

    def tick() -> datetime:
        with engine.connect() as c:
            return c.execute(text("SELECT clock_timestamp()")).scalar_one()

    t0 = tick()
    svc.open_trade(db, pid, "128000", occurred_at=at(5), now=at(6))
    t1 = tick()
    svc.close_trade(db, pid, "128100", "ALVO", occurred_at=at(15), now=at(16))
    t2 = tick()
    assert svc.get_trade(db, pid, as_of=t0).state == "PLANEJADA"
    assert svc.get_trade(db, pid, as_of=t1).state == "ABERTA"
    assert svc.get_trade(db, pid, as_of=t2).state == "ENCERRADA"
    assert svc.get_trade(db, pid, as_of=t1) == svc.get_trade(db, pid, as_of=t1)  # reprodutível
    assert [v.state for v in svc.load_views(db, as_of=t1)] == ["ABERTA"]
    with pytest.raises(TradeNotFound):
        svc.get_trade(db, pid, as_of=datetime(2000, 1, 1, tzinfo=UTC))
    assert svc.load_views(db, as_of=datetime(2000, 1, 1, tzinfo=UTC)) == []


def test_bridge_to_risk_closed_trades_reads_persisted_history(db: Session) -> None:
    full(db)
    make(db)  # PLANEJADA: não entra
    x = make(db)
    svc.cancel_trade(db, x.view.header.public_id, "não entrei", occurred_at=at(3), now=at(4))
    closed = to_closed_trades(svc.load_views(db))
    assert len(closed) == 1 and closed[0].pnl == D("8.00") * 5 and closed[0].stopped_out is False


# ----------------------------------------------------------------------------- vínculo com sinal

def test_signal_link_is_read_only_and_flags_divergence(db: Session, engine: Engine) -> None:
    s = signal(snapshot(db))
    db.add(s)
    db.commit()
    db.refresh(s)
    with engine.connect() as c:
        before = (c.execute(text("SELECT * FROM signals ORDER BY id")).all(),
                  c.execute(text("SELECT * FROM signal_state_changes ORDER BY id")).all())
    ok = make(db, signal_id=s.public_id)
    assert ok.view.header.signal_id == s.public_id and not ok.view.header.diverges_from_signal
    div = make(db, signal_id=s.public_id, direction="VENDA")
    assert div.view.header.diverges_from_signal and "DIVERGE_DO_SINAL" in div.view.warnings
    full(db, signal_id=s.public_id)
    with pytest.raises(JournalInputError, match="WIN"):  # símbolo diferente do sinal
        make(db, signal_id=s.public_id, symbol="WDO")
    with engine.connect() as c:
        after = (c.execute(text("SELECT * FROM signals ORDER BY id")).all(),
                 c.execute(text("SELECT * FROM signal_state_changes ORDER BY id")).all())
    assert before == after  # o Diário nunca altera sinais nem seus estados


# ----------------------------------------------------------------------------- idempotência

def test_create_is_idempotent_by_request_id(db: Session, engine: Engine) -> None:
    a = make(db, request_id="req-1", planned_entry="128000")
    b = make(db, request_id="req-1", planned_entry="128000.0")  # mesmo conteúdo, escrita diferente
    assert not a.replayed and b.replayed
    assert a.view.header.public_id == b.view.header.public_id
    assert count(engine, "journal_trades") == 1 and count(engine) == 1
    with pytest.raises(IdempotencyConflict):
        make(db, request_id="req-1", planned_entry="128001")
    with pytest.raises(IdempotencyConflict):
        make(db, request_id="req-1", planned_entry="128000", contracts=3)
    assert count(engine, "journal_trades") == 1 and count(engine) == 1
    assert make(db, request_id="req-2").view.header.public_id != a.view.header.public_id


def test_event_is_idempotent_by_request_id(db: Session, engine: Engine) -> None:
    pid = make(db).view.header.public_id
    a = svc.open_trade(db, pid, "128000", occurred_at=at(5), request_id="o1", now=at(6))
    b = svc.open_trade(db, pid, "128000.00", occurred_at=at(5), request_id="o1", now=at(60))
    assert not a.replayed and b.replayed and a.event.id == b.event.id
    assert count(engine) == 2
    # a repetição devolve a operação ATUAL, mesmo com eventos posteriores
    svc.close_trade(db, pid, "128100", "ALVO", occurred_at=at(15), request_id="c1", now=at(16))
    again = svc.open_trade(db, pid, "128000", occurred_at=at(5), request_id="o1", now=at(60))
    assert again.replayed and again.view.state == "ENCERRADA" and count(engine) == 3
    with pytest.raises(IdempotencyConflict):
        svc.open_trade(db, pid, "128001", occurred_at=at(5), request_id="o1", now=at(60))
    with pytest.raises(IdempotencyConflict):  # mesmo id, tipo de evento diferente
        svc.add_note(db, pid, "x", request_id="o1", now=at(60))
    assert count(engine) == 3


def test_request_id_is_scoped_per_trade(db: Session) -> None:
    a, b = make(db).view.header.public_id, make(db).view.header.public_id
    x = svc.open_trade(db, a, "128000", occurred_at=at(5), request_id="same", now=at(6))
    y = svc.open_trade(db, b, "128000", occurred_at=at(5), request_id="same", now=at(6))
    assert not x.replayed and not y.replayed and x.event.id != y.event.id


def test_server_clock_default_is_not_part_of_the_hash(db: Session) -> None:
    pid = make(db, registered_at=None, now=None).view.header.public_id
    a = svc.add_note(db, pid, "nota", request_id="n1")
    b = svc.add_note(db, pid, "nota", request_id="n1")  # relógio diferente, mesmo pedido
    assert b.replayed and a.event.id == b.event.id


# ----------------------------------------------------------------------------- rollback

def test_failure_after_trade_insert_leaves_no_residue(db: Session, engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a: Any, **k: Any) -> None:
        raise RuntimeError("falha injetada")

    monkeypatch.setattr(svc, "_event_row", boom)
    with pytest.raises(RuntimeError, match="injetada"):
        make(db)
    assert count(engine, "journal_trades") == 0 and count(engine) == 0
    monkeypatch.undo()
    assert make(db).view.state == "PLANEJADA"  # a sessão continua utilizável


def test_failure_on_commit_rolls_back_event(db: Session, engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    pid = make(db).view.header.public_id
    n = count(engine)

    def boom(self: Session) -> None:
        raise RuntimeError("commit falhou")

    monkeypatch.setattr(Session, "commit", boom)
    with pytest.raises(RuntimeError, match="commit falhou"):
        svc.open_trade(db, pid, "128000", occurred_at=at(5), now=at(6))
    with pytest.raises(RuntimeError, match="commit falhou"):
        make(db)
    monkeypatch.undo()
    assert count(engine) == n and count(engine, "journal_trades") == 1
    assert svc.get_trade(db, pid).state == "PLANEJADA"
    assert svc.open_trade(db, pid, "128000", occurred_at=at(5), now=at(6)).view.state == "ABERTA"


def test_domain_rejection_after_lock_releases_the_lock(db: Session, engine: Engine) -> None:
    pid = make(db).view.header.public_id
    with pytest.raises(TransitionError):
        svc.close_trade(db, pid, "128100", "ALVO", occurred_at=at(5), now=at(6))
    # outra conexão consegue travar a mesma operação: o lock não ficou preso
    with Session(engine) as other:
        other.execute(text("SET LOCAL lock_timeout = '1s'"))
        other.execute(text("SELECT id FROM journal_trades WHERE public_id = :p FOR UPDATE"), {"p": pid})
        other.rollback()


# ----------------------------------------------------------------------------- cabeçalho × histórico

def test_header_and_history_agree_after_every_step(db: Session) -> None:
    out = make(db, planned_entry="128000", planned_stop="127900", costs=COSTS)
    pid = out.view.header.public_id
    steps = [
        lambda: svc.open_trade(db, pid, "128010", occurred_at=at(5), now=at(6)),
        lambda: svc.add_note(db, pid, "n", occurred_at=at(7), now=at(8)),
        lambda: svc.close_trade(db, pid, "127900", "STOP", occurred_at=at(15), now=at(16)),
    ]
    for step in steps:
        v = step().view
        assert svc.get_trade(db, pid) == v  # o que voltou da escrita é o que o banco reproduz
        assert project(v.header, list(v.events)) == v
        assert v.events[0].type == "REGISTRADA" and v.registered_at == v.events[0].occurred_at
    assert v.state == "ENCERRADA" and v.exit_reason == "STOP" and v.result is not None
    assert v.result.initial_risk == money(D(110) * D("0.2") * 2)
    assert isinstance(v.events[0], Event) and v.header.public_id == pid
