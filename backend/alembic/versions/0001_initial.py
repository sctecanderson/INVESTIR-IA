"""Esquema inicial: snapshots de dados, sinais, trilha de estados e bloqueios.

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

SYMBOLS = "('WIN','WDO')"
STATUSES = "('WATCHING','BUY','SELL','INVALIDATED','EXPIRED')"


def upgrade() -> None:
    op.create_table(
        "data_snapshots",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("symbol", sa.String(8), nullable=False),
        sa.Column("source", sa.String(120), nullable=False),
        sa.Column("mode", sa.String(12), nullable=False),
        sa.Column("quality", sa.String(12), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("validation_issues", JSONB, nullable=False, server_default="[]"),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("symbol", "source", "mode", "as_of", name="uq_snapshot_identity"),
        sa.CheckConstraint(f"symbol IN {SYMBOLS}", name="ck_snapshot_symbol"),
        sa.CheckConstraint("mode IN ('SIMULATED','DELAYED','REALTIME')", name="ck_snapshot_mode"),
        sa.CheckConstraint("quality IN ('DEMO','VALIDATED','UNVERIFIED')", name="ck_snapshot_quality"),
        sa.CheckConstraint("length(source) > 0", name="ck_snapshot_source"),
    )
    op.create_table(
        "signals",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "public_id",
            sa.String(32),
            sa.Computed("'SIM-' || symbol || '-' || lpad(id::text, 5, '0')", persisted=True),
            unique=True,
        ),
        sa.Column("dedupe_key", sa.String(120), nullable=False, unique=True),
        sa.Column("symbol", sa.String(8), nullable=False),
        sa.Column("strategy", sa.String(80), nullable=False),
        sa.Column("strategy_version", sa.String(20), nullable=False),
        sa.Column("model_version", sa.String(40), nullable=False),
        sa.Column("direction", sa.String(8), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reference_price", sa.Numeric(14, 4), nullable=False),
        sa.Column("stop", sa.Numeric(14, 4), nullable=False),
        sa.Column("targets", JSONB, nullable=False),
        sa.Column("risk_reward", sa.Numeric(8, 2), nullable=False),
        sa.Column("confirmation", JSONB, nullable=False),
        sa.Column("invalidation", JSONB, nullable=False),
        sa.Column("score", sa.SmallInteger, nullable=False),
        sa.Column("calibration", sa.String(14), nullable=False, server_default="NAO_CALIBRADO"),
        sa.Column("regime", sa.String(20), nullable=False),
        sa.Column("snapshot_id", sa.Integer, sa.ForeignKey("data_snapshots.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(f"symbol IN {SYMBOLS}", name="ck_signal_symbol"),
        sa.CheckConstraint(f"status IN {STATUSES}", name="ck_signal_status"),
        sa.CheckConstraint("direction IN ('COMPRA','VENDA','NEUTRO')", name="ck_signal_direction"),
        sa.CheckConstraint("score BETWEEN 0 AND 100", name="ck_signal_score"),
        sa.CheckConstraint("calibration IN ('NAO_CALIBRADO','CALIBRADO')", name="ck_signal_calib"),
    )
    op.create_index("ix_signals_symbol_issued", "signals", ["symbol", "issued_at"])
    op.create_index("ix_signals_status", "signals", ["status"])
    op.create_table(
        "signal_state_changes",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("signal_id", sa.Integer, sa.ForeignKey("signals.id"), nullable=False),
        sa.Column("from_status", sa.String(12)),
        sa.Column("to_status", sa.String(12), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("note", sa.Text, nullable=False),
        sa.Column("snapshot_id", sa.Integer, sa.ForeignKey("data_snapshots.id"), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(f"to_status IN {STATUSES}", name="ck_change_to"),
        sa.CheckConstraint(f"from_status IS NULL OR from_status IN {STATUSES}", name="ck_change_from"),
    )
    op.create_index("ix_changes_signal", "signal_state_changes", ["signal_id"])
    op.create_table(
        "signal_blocks",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("symbol", sa.String(8), nullable=False),
        sa.Column("reasons", JSONB, nullable=False),
        sa.Column("source", sa.String(120), nullable=False),
        sa.Column("mode", sa.String(12), nullable=False),
        sa.Column("quality", sa.String(12), nullable=False),
        sa.Column("data_as_of", sa.DateTime(timezone=True)),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="1"),
        sa.CheckConstraint(f"symbol IN {SYMBOLS}", name="ck_block_symbol"),
    )
    op.create_index("ix_blocks_symbol_at", "signal_blocks", ["symbol", "recorded_at"])

    # Trilha de auditoria imutável: a mudança de estado não pode ser editada nem apagada.
    op.execute(
        """
        CREATE FUNCTION forbid_mutation() RETURNS trigger AS $$
        BEGIN
          RAISE EXCEPTION 'tabela % é append-only', TG_TABLE_NAME;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        "CREATE TRIGGER trg_state_changes_immutable BEFORE UPDATE OR DELETE "
        "ON signal_state_changes FOR EACH ROW EXECUTE FUNCTION forbid_mutation();"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_state_changes_immutable ON signal_state_changes")
    op.execute("DROP FUNCTION IF EXISTS forbid_mutation()")
    op.drop_table("signal_blocks")
    op.drop_table("signal_state_changes")
    op.drop_table("signals")
    op.drop_table("data_snapshots")
