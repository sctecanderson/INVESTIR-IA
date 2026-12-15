from datetime import UTC, datetime

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.db.models import DataSnapshot, Signal, SignalStateChange
from tests.conftest import ROOT, _alembic

NOW = datetime(2026, 12, 7, 15, tzinfo=UTC)


def snapshot(db: Session) -> DataSnapshot:
    s = DataSnapshot(symbol="WIN", source="t", mode="SIMULATED", quality="DEMO", as_of=NOW)
    db.add(s)
    db.flush()
    return s


def signal(snap: DataSnapshot, key: str = "WIN|x|2026-12-07", **kw: object) -> Signal:
    base: dict[str, object] = {
        "dedupe_key": key, "symbol": "WIN", "strategy": "x", "strategy_version": "1.0.0", "model_version": "m",
        "direction": "COMPRA", "status": "BUY", "issued_at": NOW, "expires_at": NOW, "reference_price": 128000, "stop": 127900,
        "targets": [128100.0], "risk_reward": 1.5, "confirmation": ["a"], "invalidation": ["b"], "score": 50,
        "regime": "TENDENCIA", "snapshot_id": snap.id,
    }
    return Signal(**(base | kw))


def test_expected_tables_and_public_id(db: Session, engine: Engine) -> None:
    assert {"data_snapshots", "signals", "signal_state_changes", "signal_blocks"} <= set(inspect(engine).get_table_names())
    s = signal(snapshot(db))
    db.add(s)
    db.commit()
    db.refresh(s)
    assert s.public_id == f"SIM-WIN-{s.id:05d}"


@pytest.mark.parametrize("field,value", [("status", "FOO"), ("direction", "LONG"), ("score", 101), ("symbol", "PETR4")])
def test_check_constraints_reject_invalid_values(db: Session, field: str, value: object) -> None:
    db.add(signal(snapshot(db), **{field: value}))
    with pytest.raises(IntegrityError):
        db.commit()


def test_dedupe_key_unique(db: Session) -> None:
    snap = snapshot(db)
    db.add(signal(snap))
    db.commit()
    db.add(signal(snap))
    with pytest.raises(IntegrityError):
        db.commit()


def test_snapshot_requires_origin(db: Session) -> None:
    db.add(DataSnapshot(symbol="WIN", source="", mode="SIMULATED", quality="DEMO", as_of=NOW))
    with pytest.raises(IntegrityError):
        db.commit()


def test_state_changes_are_append_only(db: Session) -> None:
    snap = snapshot(db)
    s = signal(snap)
    db.add(s)
    db.flush()
    ch = SignalStateChange(signal_id=s.id, from_status=None, to_status="BUY", changed_at=NOW, note="n", snapshot_id=snap.id)
    db.add(ch)
    db.commit()
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("UPDATE signal_state_changes SET note = 'adulterado'"))
    db.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("DELETE FROM signal_state_changes"))
    db.rollback()


def test_migration_roundtrip_and_no_drift(db_url: str, engine: Engine) -> None:
    cfg: Config = _alembic(db_url)
    command.downgrade(cfg, "base")
    assert "signals" not in inspect(engine).get_table_names()
    command.upgrade(cfg, "head")
    assert "signals" in inspect(engine).get_table_names()
    command.check(cfg)  # modelos e migração coincidem
    assert (ROOT / "alembic" / "versions" / "0001_initial.py").exists()
