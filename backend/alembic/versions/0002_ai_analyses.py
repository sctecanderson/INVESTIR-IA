"""Auditoria da camada de IA: tabela ai_analyses (append-only).

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_analyses",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("signal_id", sa.Integer, sa.ForeignKey("signals.id"), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("model", sa.String(60), nullable=False),
        sa.Column("served_model", sa.String(80)),
        sa.Column("prompt_version", sa.String(24), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("data_as_of", sa.DateTime(timezone=True)),
        sa.Column("input_hash", sa.String(64), nullable=False),
        sa.Column("input_json", JSONB, nullable=False),
        sa.Column("result_json", JSONB),
        sa.Column("warnings", JSONB, nullable=False, server_default="[]"),
        sa.Column("error_message", sa.Text),
        sa.Column("stop_reason", sa.String(24)),
        sa.Column("input_tokens", sa.Integer, nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer, nullable=False, server_default="0"),
        sa.Column("cost_usd", sa.Numeric(12, 6)),
        sa.Column("latency_ms", sa.Integer, nullable=False, server_default="0"),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_ai_signal_requested", "ai_analyses", ["signal_id", "requested_at"])
    op.create_index("ix_ai_input_hash", "ai_analyses", ["signal_id", "input_hash", "prompt_version", "model"])
    op.execute(
        "CREATE TRIGGER trg_ai_analyses_immutable BEFORE UPDATE OR DELETE "
        "ON ai_analyses FOR EACH ROW EXECUTE FUNCTION forbid_mutation();"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_ai_analyses_immutable ON ai_analyses")
    op.drop_table("ai_analyses")
