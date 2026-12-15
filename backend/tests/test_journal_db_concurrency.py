"""Diário 8.2 (commit 2): concorrência REAL no PostgreSQL — várias conexões em threads, sem mocks.

Cada thread usa a sua própria sessão/conexão. Uma `Barrier` solta todas ao mesmo tempo.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.journal import JournalInputError, TransitionError
from app.services import journal as svc
from tests.journal_helpers import at

N = 8


def run_parallel(engine: Engine, jobs: list[Callable[[Session], Any]]) -> list[Any]:
    """Executa cada job numa sessão própria, todos liberados juntos. Devolve resultado ou a exceção de cada um."""
    factory = sessionmaker(engine, expire_on_commit=False)
    barrier = threading.Barrier(len(jobs))

    def worker(job: Callable[[Session], Any]) -> Any:
        with factory() as s:
            barrier.wait(timeout=10)
            try:
                return job(s)
            except Exception as exc:
                return exc

    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        return list(pool.map(worker, jobs, timeout=60))


def new_open_trade(db: Session) -> str:
    pid = svc.create_trade(db, symbol="WIN", direction="COMPRA", contracts=1, registered_at=at(0), now=at(1)
                           ).view.header.public_id
    svc.open_trade(db, pid, "128000", occurred_at=at(5), now=at(6))
    return pid


def events(engine: Engine, pid: str, *types: str) -> list[tuple[int, str]]:
    with engine.connect() as c:
        rows = c.execute(text(
            "SELECT e.id, e.type FROM journal_events e JOIN journal_trades t ON t.id = e.trade_id "
            "WHERE t.public_id = :p AND e.type = ANY(:ty) ORDER BY e.id"), {"p": pid, "ty": list(types)}).all()
    return [(r.id, r.type) for r in rows]


def test_simultaneous_closes_only_one_wins(db: Session, engine: Engine) -> None:
    pid = new_open_trade(db)
    jobs = [lambda s, i=i: svc.close_trade(s, pid, str(128100 + i), "ALVO", occurred_at=at(15), now=at(16),
                                           request_id=f"c{i}") for i in range(N)]
    res = run_parallel(engine, jobs)
    wins = [r for r in res if isinstance(r, svc.Outcome)]
    losses = [r for r in res if isinstance(r, Exception)]
    assert len(wins) == 1 and len(losses) == N - 1
    assert all(isinstance(e, TransitionError) for e in losses)
    assert len(events(engine, pid, "ENCERRADA")) == 1
    final = svc.get_trade(db, pid)
    assert final.state == "ENCERRADA" and final.exit_price == wins[0].view.exit_price  # consistente com quem venceu


def test_same_request_id_in_parallel_yields_one_event(db: Session, engine: Engine) -> None:
    pid = new_open_trade(db)
    jobs = [lambda s: svc.close_trade(s, pid, "128100", "ALVO", occurred_at=at(15), now=at(16), request_id="dup")
            for _ in range(N)]
    res = run_parallel(engine, jobs)
    assert all(isinstance(r, svc.Outcome) for r in res), res
    assert len({r.event.id for r in res}) == 1  # todos enxergam o MESMO evento
    assert sum(not r.replayed for r in res) == 1 and sum(r.replayed for r in res) == N - 1
    assert len(events(engine, pid, "ENCERRADA")) == 1


def test_same_request_id_different_content_in_parallel_conflicts(db: Session, engine: Engine) -> None:
    pid = new_open_trade(db)
    jobs = [lambda s, i=i: svc.close_trade(s, pid, str(128100 + i % 2), "ALVO", occurred_at=at(15), now=at(16),
                                           request_id="dup") for i in range(N)]
    res = run_parallel(engine, jobs)
    assert sum(isinstance(r, svc.Outcome) for r in res) + sum(isinstance(r, svc.IdempotencyConflict) for r in res) == N
    assert any(isinstance(r, svc.IdempotencyConflict) for r in res)
    assert len(events(engine, pid, "ENCERRADA")) == 1


@pytest.mark.parametrize("round_", range(4))
def test_close_and_cancel_race_leaves_one_terminal(db: Session, engine: Engine, round_: int) -> None:
    pid = new_open_trade(db)
    jobs: list[Callable[[Session], Any]] = []
    for i in range(N):
        if i % 2:
            jobs.append(lambda s: svc.cancel_trade(s, pid, "lançamento indevido", occurred_at=at(15), now=at(16)))
        else:
            jobs.append(lambda s: svc.close_trade(s, pid, "128100", "ALVO", occurred_at=at(15), now=at(16)))
    res = run_parallel(engine, jobs)
    assert sum(isinstance(r, svc.Outcome) for r in res) == 1
    assert all(isinstance(r, TransitionError) for r in res if isinstance(r, Exception))
    assert len(events(engine, pid, "ENCERRADA", "CANCELADA")) == 1
    assert svc.get_trade(db, pid).state in ("ENCERRADA", "ANULADA")


def test_simultaneous_creates_with_same_request_id_make_one_trade(db: Session, engine: Engine) -> None:
    jobs = [lambda s: svc.create_trade(s, symbol="WIN", direction="COMPRA", contracts=1, registered_at=at(0),
                                       now=at(1), request_id="criar-1") for _ in range(N)]
    res = run_parallel(engine, jobs)
    assert all(isinstance(r, svc.Outcome) for r in res), res
    assert len({r.view.header.public_id for r in res}) == 1
    assert sum(not r.replayed for r in res) == 1
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM journal_trades")).scalar_one() == 1
        assert c.execute(text("SELECT count(*) FROM journal_events")).scalar_one() == 1


def test_parallel_creates_in_different_trades_do_not_interfere(db: Session, engine: Engine) -> None:
    jobs = [lambda s: new_open_trade(s) for _ in range(N)]
    res = run_parallel(engine, jobs)
    assert all(isinstance(r, str) for r in res), res
    assert len(set(res)) == N
    views = svc.load_views(db)
    assert len(views) == N and all(v.state == "ABERTA" for v in views)
    with engine.connect() as c:
        ids = c.execute(text("SELECT id FROM journal_events ORDER BY id")).scalars().all()
    assert len(ids) == len(set(ids)) == 2 * N


def test_parallel_notes_on_one_trade_are_all_kept_in_order(db: Session, engine: Engine) -> None:
    pid = new_open_trade(db)
    jobs = [lambda s, i=i: svc.add_note(s, pid, f"nota {i}", occurred_at=at(7), now=at(8)) for i in range(N)]
    res = run_parallel(engine, jobs)
    assert all(isinstance(r, svc.Outcome) for r in res), res
    v = svc.get_trade(db, pid)
    assert sorted(v.notes) == sorted(f"nota {i}" for i in range(N))
    ids = [e.id for e in v.events]
    assert ids == sorted(ids) and len(v.events) == 2 + N


def test_write_waits_for_the_trade_lock_and_then_validates_against_new_history(db: Session, engine: Engine) -> None:
    """Uma transação segura o lock da operação; a escrita concorrente espera e só então valida."""
    pid = new_open_trade(db)
    holder = sessionmaker(engine)()
    holder.execute(text("SELECT id FROM journal_trades WHERE public_id = :p FOR UPDATE"), {"p": pid})
    started = threading.Event()

    def contender() -> Any:
        with sessionmaker(engine, expire_on_commit=False)() as s:
            started.set()
            try:
                return svc.close_trade(s, pid, "128100", "ALVO", occurred_at=at(15), now=at(16))
            except Exception as exc:
                return exc

    with ThreadPoolExecutor(max_workers=1) as pool:
        fut = pool.submit(contender)
        assert started.wait(5)
        with pytest.raises(TimeoutError):  # bloqueada enquanto o lock existe
            fut.result(timeout=0.8)
        holder.rollback()
        holder.close()
        out = fut.result(timeout=10)
    assert isinstance(out, svc.Outcome) and out.view.state == "ENCERRADA"


def test_failed_parallel_validation_does_not_poison_other_writers(db: Session, engine: Engine) -> None:
    pid = new_open_trade(db)
    jobs: list[Callable[[Session], Any]] = [
        lambda s: svc.close_trade(s, pid, "-1", "ALVO", occurred_at=at(15), now=at(16)),  # inválida
        lambda s: svc.close_trade(s, pid, "128100", "ALVO", occurred_at=at(15), now=at(16)),
        lambda s: svc.add_note(s, pid, "ok", occurred_at=at(7), now=at(20)),
    ]
    res = run_parallel(engine, jobs)
    assert isinstance(res[0], JournalInputError)
    assert isinstance(res[1], svc.Outcome) and isinstance(res[2], svc.Outcome)
