"""Diário 8.2 (commit 2): isolamento da persistência e da migração 0005, no PostgreSQL real.

O Diário só ESCREVE em `journal_*`, nunca importa o Risk Engine/IA/rede/quant e o Risk Engine não conhece o Diário.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, event, inspect, text
from sqlalchemy.orm import Session

from app.risk import RiskParams, daily_loss_status
from app.services import journal as svc
from app.services.journal_risk import to_closed_trades
from tests.conftest import ROOT, _alembic
from tests.journal_helpers import at
from tests.test_database import signal, snapshot

APP = Path(__file__).resolve().parents[1] / "app"
SERVICE = APP / "services" / "journal.py"


def _imports(path: Path) -> list[str]:
    out: list[str] = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            out += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.append(node.module)
    return out


# ----------------------------------------------------------------------------- isolamento estático e de runtime

def test_service_imports_nothing_forbidden() -> None:
    forbidden = ("app.risk", "app.ai", "app.quant", "app.guards", "app.api", "app.engine", "httpx", "requests",
                 "socket", "urllib", "anthropic", "openai", "aiohttp", "websockets")
    mods = _imports(SERVICE)
    assert mods, "o serviço deve ter imports"
    for mod in mods:
        assert not any(mod == f or mod.startswith(f + ".") for f in forbidden), f"journal.py importa {mod}"
        top = mod.split(".")[0]
        if top == "app":
            assert mod in {"app.backtest", "app.config", "app.db.models", "app.journal", "app.journal.numbers"} or \
                mod.startswith(("app.backtest.", "app.journal.")), f"import inesperado: {mod}"


def test_risk_engine_sources_do_not_know_the_journal() -> None:
    for f in (APP / "risk").rglob("*.py"):
        assert not re.search(r"journal|di[aá]rio de opera", f.read_text(), re.IGNORECASE), f.name


def _fresh_python(code: str) -> subprocess.CompletedProcess[str]:
    boot = f"import sys; sys.path.insert(0, {str(ROOT)!r})\n"
    return subprocess.run([sys.executable, "-I", "-c", boot + code], capture_output=True, text=True, cwd=ROOT, check=False,
                          timeout=60)


def test_importing_risk_never_loads_the_journal() -> None:
    r = _fresh_python("import sys, app.risk\n"
                      "bad=[m for m in sys.modules if m.startswith('app.journal') or m=='app.services.journal']\n"
                      "assert not bad, bad")
    assert r.returncode == 0, r.stderr


def test_importing_the_journal_service_never_loads_risk_ai_or_network() -> None:
    r = _fresh_python("import sys, app.services.journal\n"
                      "bad=[m for m in sys.modules if m=='app.risk' or m.startswith(('app.risk.','app.ai','app.quant',"
                      "'anthropic','openai','httpx','requests'))]\nassert not bad, bad")
    assert r.returncode == 0, r.stderr


# ----------------------------------------------------------------------------- só escreve em journal_*

def test_service_only_writes_to_journal_tables_and_never_updates_or_deletes(db: Session, engine: Engine) -> None:
    s = signal(snapshot(db))
    db.add(s)
    db.commit()
    db.refresh(s)
    stmts: list[str] = []

    @event.listens_for(engine, "before_cursor_execute")
    def capture(conn, cursor, statement, params, context, executemany):  # type: ignore[no-untyped-def]
        stmts.append(statement)

    try:
        a = svc.create_trade(db, symbol="WIN", direction="COMPRA", contracts=1, signal_id=s.public_id,
                             registered_at=at(0), now=at(1), request_id="r")
        pid = a.view.header.public_id
        svc.create_trade(db, symbol="WIN", direction="COMPRA", contracts=1, signal_id=s.public_id,
                         registered_at=at(0), now=at(1), request_id="r")  # repetição
        svc.open_trade(db, pid, "128000", occurred_at=at(5), now=at(6))
        svc.add_note(db, pid, "n", occurred_at=at(7), now=at(8))
        svc.close_trade(db, pid, "128100", "ALVO", occurred_at=at(15), now=at(16))
        opened_id = svc.get_trade(db, pid).events[1].id
        assert opened_id is not None
        svc.correct_event(db, pid, opened_id, reason="ajuste", entry_price="127990", occurred_at=at(30), now=at(31))
        svc.load_views(db)
        svc.get_trade(db, pid)
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    writes = [q for q in stmts if re.match(r"\s*(INSERT|UPDATE|DELETE|TRUNCATE|ALTER|DROP|CREATE)\b", q, re.IGNORECASE)]
    assert writes, "esperava INSERTs"
    for q in writes:
        assert re.match(r"\s*INSERT INTO journal_(trades|events)\b", q, re.IGNORECASE), f"escrita fora do Diário: {q[:80]}"
    # nenhum UPDATE/DELETE de verdade (FOR UPDATE é só lock de linha)
    assert not [q for q in stmts if re.search(r"\b(UPDATE|DELETE)\b", q.replace("FOR UPDATE", ""), re.IGNORECASE)]


def test_journal_does_not_change_signals_or_risk_inputs(db: Session, engine: Engine) -> None:
    """Escrever no Diário não altera sinais; o Risk só vê o histórico que a ponte entrega explicitamente."""
    now = at(600)
    params = RiskParams()
    before = daily_loss_status(to_closed_trades(svc.load_views(db)), now, params)
    out = svc.create_trade(db, symbol="WIN", direction="COMPRA", contracts=1, registered_at=at(0), now=at(1))
    pid = out.view.header.public_id
    svc.open_trade(db, pid, "128000", occurred_at=at(5), now=at(6))
    mid = daily_loss_status(to_closed_trades(svc.load_views(db)), now, params)
    assert mid == before  # operação aberta não é P&L
    svc.close_trade(db, pid, "127000", "STOP", occurred_at=at(15), now=at(16))
    after = daily_loss_status(to_closed_trades(svc.load_views(db)), now, params)
    assert after != before  # só depois de ENCERRADA, e só pela ponte, o Risk enxerga a perda
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM signals")).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM signal_state_changes")).scalar_one() == 0


# ----------------------------------------------------------------------------- migração 0005

def test_alembic_has_a_single_head_at_0006() -> None:
    script = ScriptDirectory(str(ROOT / "alembic"))
    assert script.get_heads() == ["0006"]
    assert script.get_revision("0005").down_revision == "0004"
    assert script.get_revision("0006").down_revision == "0005"


def _objects(engine: Engine) -> dict[str, set[str]]:
    with engine.connect() as c:
        funcs = set(c.execute(text("SELECT proname FROM pg_proc WHERE proname LIKE 'journal%' "
                                   "OR proname = 'forbid_mutation'")).scalars())
        trgs = set(c.execute(text("SELECT tgname FROM pg_trigger WHERE NOT tgisinternal")).scalars())
    return {"tables": {t for t in inspect(engine).get_table_names() if t.startswith("journal")},
            "functions": funcs, "triggers": trgs}


def test_migration_0005_upgrade_downgrade_roundtrip(db_url: str, engine: Engine) -> None:
    cfg = _alembic(db_url)
    try:
        command.downgrade(cfg, "0004")
        gone = _objects(engine)
        assert gone["tables"] == set()
        assert not {f for f in gone["functions"] if f.startswith("journal")}
        assert "forbid_mutation" in gone["functions"]  # criada na 0001, usada por outras tabelas
        assert not {t for t in gone["triggers"] if "journal" in t}
        assert {"trg_ai_analyses_immutable", "trg_state_changes_immutable"} <= gone["triggers"]
    finally:
        command.upgrade(cfg, "head")
    now = _objects(engine)
    assert now["tables"] == {"journal_trades", "journal_events"}
    assert {"journal_event_guard", "journal_trade_needs_history", "journal_forbid_truncate",
            "forbid_mutation"} <= now["functions"]
    assert {"trg_journal_trades_immutable", "trg_journal_events_immutable", "trg_journal_event_guard",
            "trg_journal_trade_needs_history", "trg_journal_trades_no_truncate",
            "trg_journal_events_no_truncate"} <= now["triggers"]
    with engine.connect() as c:
        assert c.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0006"


def test_schema_has_the_partial_unique_indexes_and_composite_fk(engine: Engine) -> None:
    insp = inspect(engine)
    names = {i["name"] for i in insp.get_indexes("journal_events")}
    assert {"uq_journal_one_registered", "uq_journal_one_opened", "uq_journal_one_terminal",
            "uq_journal_event_request", "ix_journal_events_trade"} <= names
    fk = [f for f in insp.get_foreign_keys("journal_events") if f["name"] == "fk_journal_event_corrects_same_trade"]
    assert fk and fk[0]["constrained_columns"] == ["trade_id", "corrects_event_id"]
    assert fk[0]["referred_table"] == "journal_events"
    gen = insp.get_columns("journal_trades")
    assert next(c for c in gen if c["name"] == "public_id")["computed"]["persisted"] is True


def test_prior_append_only_tables_keep_their_guards(db: Session, engine: Engine) -> None:
    """A 0005 não enfraquece nada anterior: ai_analyses e signal_state_changes seguem imutáveis."""
    with engine.connect() as c:
        trg = set(c.execute(text("SELECT tgname FROM pg_trigger WHERE NOT tgisinternal")).scalars())
    assert {"trg_state_changes_immutable", "trg_ai_analyses_immutable", "trg_ai_rejected_guard"} <= trg


@pytest.mark.parametrize("sym", ["WIN", "WDO"])
def test_public_id_format_per_symbol(db: Session, sym: str) -> None:
    out = svc.create_trade(db, symbol=sym, direction="VENDA", contracts=1, registered_at=at(0), now=at(1))
    assert re.fullmatch(rf"DIA-{sym}-\d{{5}}", out.view.header.public_id)
    assert datetime.now(UTC) > out.event.recorded_at  # horário de gravação é do servidor
