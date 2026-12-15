"""Respostas de IA rejeitadas pela política: armazenamento controlado, com retenção limitada.

`ai_analyses` permanece append-only. A nova tabela é separada: UPDATE é proibido e DELETE só é aceito
depois de `expires_at` (purga da retenção). Nada é alterado em linhas existentes.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_rejected_outputs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("analysis_id", sa.Integer, sa.ForeignKey("ai_analyses.id"), nullable=False, unique=True),
        sa.Column("stored_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("content_json", JSONB, nullable=False),
        sa.Column("violations", JSONB, nullable=False),
    )
    op.create_index("ix_ai_rejected_expires", "ai_rejected_outputs", ["expires_at"])
    op.execute(
        """
        CREATE FUNCTION ai_rejected_guard() RETURNS trigger AS $$
        BEGIN
          IF TG_OP = 'UPDATE' THEN
            RAISE EXCEPTION 'ai_rejected_outputs é imutável (UPDATE proibido)';
          END IF;
          IF TG_OP = 'DELETE' AND OLD.expires_at > now() THEN
            RAISE EXCEPTION 'ai_rejected_outputs só pode ser apagada após expires_at (retenção)';
          END IF;
          RETURN OLD;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        "CREATE TRIGGER trg_ai_rejected_guard BEFORE UPDATE OR DELETE ON ai_rejected_outputs "
        "FOR EACH ROW EXECUTE FUNCTION ai_rejected_guard();"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_ai_rejected_guard ON ai_rejected_outputs")
    op.execute("DROP TABLE ai_rejected_outputs")  # remoção total é decisão de operador (downgrade)
    op.execute("DROP FUNCTION IF EXISTS ai_rejected_guard()")
