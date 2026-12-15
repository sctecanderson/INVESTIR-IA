"""Diário 8.2 (follow-up do commit 2): TRUNCATE bloqueado em journal_trades e journal_events (migração 0006).

A exceção é controlada: só em banco cujo nome termina em `_test` E dentro de uma transação que ligou
`SET LOCAL journal.allow_truncate = 'on'`. Nada na aplicação usa esse caminho.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.services import journal as svc
from tests.conftest import ROOT
from tests.journal_helpers import at

APP = Path(__file__).resolve().parents[1] / "app"
GUC = "journal.allow_truncate"


def seed(db: Session) -> str:
    return svc.create_trade(db, symbol="WIN", direction="COMPRA", contracts=1, registered_at=at(0),
                            now=at(1)).view.header.public_id


def rows(engine: Engine) -> tuple[int, int]:
    with engine.connect() as c:
        return (int(c.execute(text("SELECT count(*) FROM journal_trades")).scalar_one()),
                int(c.execute(text("SELECT count(*) FROM journal_events")).scalar_one()))


@pytest.mark.parametrize("sql", [
    "TRUNCATE journal_events",
    "TRUNCATE journal_trades",  # recusado pelo PostgreSQL (FK de journal_events) ou pelo guard
    "TRUNCATE journal_trades, journal_events",
    "TRUNCATE journal_events RESTART IDENTITY",
    "TRUNCATE journal_trades RESTART IDENTITY CASCADE",
    "TRUNCATE signals CASCADE",  # alcança journal_trades pela FK: também bloqueado
    "TRUNCATE data_snapshots CASCADE",  # cascata mais longa (snapshots → signals → journal_trades)
])
def test_truncate_is_blocked_in_the_normal_environment(db: Session, engine: Engine, sql: str) -> None:
    seed(db)
    with pytest.raises(DBAPIError, match="append-only|foreign key"), engine.begin() as c:
        c.execute(text(sql))
    assert rows(engine) == (1, 1)


def test_the_guc_alone_does_not_help_when_the_database_is_not_a_test_database(db: Session, engine: Engine) -> None:
    """Prova do 'e': a variável é ignorada em banco que não termina em `_test` (dev/produção).

    O papel de teste não pode criar bancos; então, dentro de UMA transação que é revertida (DDL é transacional no
    PostgreSQL), o predicado do nome passa a responder "não é banco de teste" e o trigger REAL decide.
    """
    seed(db)
    with engine.connect() as c:
        assert c.execute(text("SELECT journal_is_test_database()")).scalar_one() is True
        assert c.execute(text("SELECT current_database() LIKE '%\\_test'")).scalar_one() is True
    with engine.connect() as c:
        tx = c.begin()
        c.execute(text("CREATE OR REPLACE FUNCTION journal_is_test_database() RETURNS boolean "
                       "AS 'SELECT false' LANGUAGE sql"))
        c.execute(text(f"SET LOCAL {GUC} = 'on'"))
        with pytest.raises(DBAPIError, match="append-only"):
            c.execute(text("TRUNCATE journal_events, journal_trades RESTART IDENTITY CASCADE"))
        tx.rollback()
    with engine.connect() as c:  # tudo voltou: predicado original e dados intactos
        assert c.execute(text("SELECT journal_is_test_database()")).scalar_one() is True
    assert rows(engine) == (1, 1)


@pytest.mark.parametrize("value", ["off", "true", "1", "ON ", ""])
def test_only_the_exact_value_on_unlocks_it(db: Session, engine: Engine, value: str) -> None:
    seed(db)
    with pytest.raises(DBAPIError, match="append-only"), engine.begin() as c:
        c.execute(text(f"SET LOCAL {GUC} = '{value}'"))
        c.execute(text("TRUNCATE journal_events, journal_trades"))
    assert rows(engine) == (1, 1)


def test_controlled_cleanup_works_and_does_not_leak_to_the_next_transaction(db: Session, engine: Engine) -> None:
    seed(db)
    with engine.begin() as c:  # exatamente o que a fixture de testes faz
        c.execute(text(f"SET LOCAL {GUC} = 'on'"))
        c.execute(text("TRUNCATE journal_events, journal_trades RESTART IDENTITY CASCADE"))
    assert rows(engine) == (0, 0)
    seed(db)
    # SET LOCAL acabou com a transação anterior
    with pytest.raises(DBAPIError, match="append-only"), engine.begin() as c:
        c.execute(text("TRUNCATE journal_events, journal_trades"))
    with engine.connect() as c:
        assert (c.execute(text(f"SELECT coalesce(current_setting('{GUC}', true), '')")).scalar_one() or "") == ""
    assert rows(engine) == (1, 1)


def test_set_session_level_is_the_caller_s_explicit_choice_but_still_needs_the_test_database(
        db: Session, engine: Engine) -> None:
    """Fora de SET LOCAL (SET de sessão) o efeito persiste na conexão; documentado e coberto pela trava do nome."""
    seed(db)
    with engine.connect() as c:
        c.execute(text(f"SET {GUC} = 'on'"))
        c.execute(text("TRUNCATE journal_events, journal_trades"))
        c.execute(text(f"RESET {GUC}"))
        c.commit()
    assert rows(engine) == (0, 0)


def test_row_level_protection_is_unchanged_by_the_truncate_guard(db: Session, engine: Engine) -> None:
    seed(db)
    for sql in ("UPDATE journal_events SET reason = 'x'", "DELETE FROM journal_events",
                "UPDATE journal_trades SET contracts = 9", "DELETE FROM journal_trades"):
        with pytest.raises(DBAPIError, match="append-only"), engine.begin() as c:
            c.execute(text(f"SET LOCAL {GUC} = 'on'"))  # a variável NÃO libera UPDATE/DELETE
            c.execute(text(sql))
    assert rows(engine) == (1, 1)


def test_other_tables_are_not_affected_by_the_guard(db: Session, engine: Engine) -> None:
    with engine.begin() as c:
        c.execute(text(f"SET LOCAL {GUC} = 'on'"))
        c.execute(text("TRUNCATE journal_events, journal_trades, ai_rejected_outputs, ai_analyses, "
                       "signal_state_changes, signal_blocks, signals, data_snapshots RESTART IDENTITY CASCADE"))
    with engine.begin() as c:  # tabelas sem o guard continuam truncáveis (a proteção é específica do Diário)
        c.execute(text("TRUNCATE signal_blocks"))


def test_truncate_triggers_are_statement_level_and_exist_on_both_tables(engine: Engine) -> None:
    with engine.connect() as c:
        got = c.execute(text(
            "SELECT tgrelid::regclass::text AS tbl, tgname, "
            "(tgtype & 1) = 0 AS statement_level, (tgtype & 32) <> 0 AS on_truncate, (tgtype & 2) <> 0 AS before "
            "FROM pg_trigger WHERE tgname LIKE 'trg_journal_%_no_truncate' ORDER BY 1")).all()
    assert [(g.tbl, g.statement_level, g.on_truncate, g.before) for g in got] == [
        ("journal_events", True, True, True), ("journal_trades", True, True, True)]


def test_application_code_never_uses_the_truncate_escape_hatch() -> None:
    """Só a fixture de testes liga a variável: nada em `app/` nem em migrações a menciona além da própria guarda."""
    for f in APP.rglob("*.py"):
        assert GUC not in f.read_text(), f"{f} usa {GUC}"
    users = [p for p in (ROOT / "tests").glob("*.py") if GUC in p.read_text() and p.name != Path(__file__).name]
    assert [p.name for p in users] == ["conftest.py"]
    assert not re.search(r"TRUNCATE", (APP / "services" / "journal.py").read_text(), re.IGNORECASE)
