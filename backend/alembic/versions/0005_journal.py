"""Diário de Operações (etapa 8.2, commit 2): persistência append-only.

`journal_trades` guarda o CABEÇALHO imutável (o plano no momento do registro) e `journal_events` a trilha de
eventos. O estado nunca é gravado: é projetado dos eventos. Ambas as tabelas usam `forbid_mutation()` (criada na
0001): UPDATE e DELETE são recusados pelo banco, para qualquer cliente.

Garantias que o banco dá sozinho (sem depender do serviço):
- um único REGISTRADA, um único ABERTA e um único evento terminal (ENCERRADA ou CANCELADA) por operação;
- CORRIGIDA só aponta para evento da MESMA operação (FK composta);
- cabeçalho sem evento REGISTRADA é recusado no COMMIT (constraint trigger adiado);
- evento fora de ordem (sem REGISTRADA; ENCERRADA sem ABERTA) é recusado na inserção;
- idempotência: (trade_id, request_id) único; request_id único na criação.

TRUNCATE não é bloqueado (como nas demais tabelas append-only do projeto): é operação administrativa.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

EVENT_TYPES = ("REGISTRADA", "ABERTA", "ENCERRADA", "CANCELADA", "CORRIGIDA", "NOTA")


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


def upgrade() -> None:
    op.create_table(
        "journal_trades",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "public_id",
            sa.String(32),
            sa.Computed("'DIA-' || symbol || '-' || lpad(id::text, 5, '0')", persisted=True),
            nullable=False,
        ),
        sa.Column("symbol", sa.String(8), nullable=False),
        sa.Column("direction", sa.String(8), nullable=False),
        sa.Column("contracts", sa.Integer, nullable=False),
        sa.Column("planned_entry", sa.Numeric(14, 4), nullable=True),
        sa.Column("planned_stop", sa.Numeric(14, 4), nullable=True),
        sa.Column("planned_targets", JSONB, nullable=False),
        sa.Column("signal_public_id", sa.String(32), sa.ForeignKey("signals.public_id"), nullable=True),
        sa.Column("diverges_from_signal", sa.Boolean, nullable=False),
        sa.Column("strategy_label", sa.Text, nullable=True),
        sa.Column("setup_note", sa.Text, nullable=True),
        sa.Column("spec", JSONB, nullable=False),
        sa.Column("costs", JSONB, nullable=False),
        sa.Column("mode", sa.String(12), nullable=False, server_default="SIMULADO"),
        sa.Column("request_id", sa.String(80), nullable=True),
        sa.Column("request_hash", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("clock_timestamp()")),
        sa.UniqueConstraint("public_id", name="uq_journal_trades_public_id"),
        sa.UniqueConstraint("request_id", name="uq_journal_trades_request_id"),
        sa.CheckConstraint(_in("symbol", ("WIN", "WDO")), name="ck_journal_trade_symbol"),
        sa.CheckConstraint(_in("direction", ("COMPRA", "VENDA")), name="ck_journal_trade_direction"),
        sa.CheckConstraint("contracts BETWEEN 1 AND 10000", name="ck_journal_trade_contracts"),
        sa.CheckConstraint("mode = 'SIMULADO'", name="ck_journal_trade_mode"),
        sa.CheckConstraint("planned_entry IS NULL OR planned_entry > 0", name="ck_journal_trade_entry"),
        sa.CheckConstraint("planned_stop IS NULL OR planned_stop > 0", name="ck_journal_trade_stop"),
        sa.CheckConstraint("strategy_label IS NULL OR char_length(strategy_label) <= 500", name="ck_journal_trade_label"),
        sa.CheckConstraint("setup_note IS NULL OR char_length(setup_note) <= 500", name="ck_journal_trade_note"),
        sa.CheckConstraint(
            "(request_id IS NULL) = (request_hash IS NULL)", name="ck_journal_trade_request_pair"
        ),
    )
    op.create_index("ix_journal_trades_symbol", "journal_trades", ["symbol"])

    op.create_table(
        "journal_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("trade_id", sa.Integer, sa.ForeignKey("journal_trades.id"), nullable=False),
        sa.Column("type", sa.String(12), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("clock_timestamp()")),
        sa.Column("payload", JSONB, nullable=False),
        sa.Column("corrects_event_id", sa.Integer, nullable=True),
        sa.Column("reason", sa.Text, nullable=True),
        sa.Column("request_id", sa.String(80), nullable=True),
        sa.Column("request_hash", sa.String(64), nullable=True),
        sa.Column("result_snapshot", JSONB, nullable=True),
        sa.UniqueConstraint("trade_id", "id", name="uq_journal_events_trade_id_id"),
        sa.ForeignKeyConstraint(
            ["trade_id", "corrects_event_id"],
            ["journal_events.trade_id", "journal_events.id"],
            name="fk_journal_event_corrects_same_trade",
        ),
        sa.CheckConstraint(_in("type", EVENT_TYPES), name="ck_journal_event_type"),
        sa.CheckConstraint(
            "(type = 'CORRIGIDA') = (corrects_event_id IS NOT NULL)", name="ck_journal_event_corrects"
        ),
        sa.CheckConstraint("reason IS NULL OR char_length(reason) <= 500", name="ck_journal_event_reason"),
        sa.CheckConstraint("(request_id IS NULL) = (request_hash IS NULL)", name="ck_journal_event_request_pair"),
    )
    op.create_index("ix_journal_events_trade", "journal_events", ["trade_id", "id"])
    op.create_index(
        "uq_journal_event_request", "journal_events", ["trade_id", "request_id"], unique=True,
        postgresql_where=sa.text("request_id IS NOT NULL"),
    )
    op.create_index(
        "uq_journal_one_registered", "journal_events", ["trade_id"], unique=True,
        postgresql_where=sa.text("type = 'REGISTRADA'"),
    )
    op.create_index(
        "uq_journal_one_opened", "journal_events", ["trade_id"], unique=True,
        postgresql_where=sa.text("type = 'ABERTA'"),
    )
    op.create_index(
        "uq_journal_one_terminal", "journal_events", ["trade_id"], unique=True,
        postgresql_where=sa.text("type IN ('ENCERRADA', 'CANCELADA')"),
    )

    # imutabilidade: o mesmo mecanismo das demais tabelas append-only (forbid_mutation vem da 0001)
    for table in ("journal_trades", "journal_events"):
        op.execute(
            f"CREATE TRIGGER trg_{table}_immutable BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION forbid_mutation();"
        )

    # ordem mínima dos eventos, garantida no banco
    op.execute(
        """
        CREATE FUNCTION journal_event_guard() RETURNS trigger AS $$
        BEGIN
          IF NEW.type <> 'REGISTRADA' AND NOT EXISTS (
            SELECT 1 FROM journal_events WHERE trade_id = NEW.trade_id AND type = 'REGISTRADA') THEN
            RAISE EXCEPTION 'journal_events: % exige evento REGISTRADA anterior', NEW.type;
          END IF;
          IF NEW.type = 'ENCERRADA' AND NOT EXISTS (
            SELECT 1 FROM journal_events WHERE trade_id = NEW.trade_id AND type = 'ABERTA') THEN
            RAISE EXCEPTION 'journal_events: ENCERRADA exige evento ABERTA anterior';
          END IF;
          RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        "CREATE TRIGGER trg_journal_event_guard BEFORE INSERT ON journal_events "
        "FOR EACH ROW EXECUTE FUNCTION journal_event_guard();"
    )
    # integridade cabeçalho × histórico: toda operação precisa ter REGISTRADA até o COMMIT
    op.execute(
        """
        CREATE FUNCTION journal_trade_needs_history() RETURNS trigger AS $$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM journal_events WHERE trade_id = NEW.id AND type = 'REGISTRADA') THEN
            RAISE EXCEPTION 'journal_trades: operação % sem evento REGISTRADA', NEW.id;
          END IF;
          RETURN NULL;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER trg_journal_trade_needs_history AFTER INSERT ON journal_trades "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION journal_trade_needs_history();"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_journal_trade_needs_history ON journal_trades")
    op.execute("DROP FUNCTION IF EXISTS journal_trade_needs_history()")
    op.execute("DROP TRIGGER IF EXISTS trg_journal_event_guard ON journal_events")
    op.execute("DROP FUNCTION IF EXISTS journal_event_guard()")
    op.execute("DROP TRIGGER IF EXISTS trg_journal_events_immutable ON journal_events")
    op.execute("DROP TRIGGER IF EXISTS trg_journal_trades_immutable ON journal_trades")
    op.drop_table("journal_events")
    op.drop_table("journal_trades")
