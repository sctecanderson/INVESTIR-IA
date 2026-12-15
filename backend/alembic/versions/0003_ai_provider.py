"""Multi-provedor de IA: provider, uso bruto e preços usados em ai_analyses.

A tabela é append-only (trigger). Só se ACRESCENTAM colunas e índices; nenhuma linha é alterada
(o `server_default` preenche o provedor das linhas antigas sem UPDATE).

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ai_analyses", sa.Column("provider", sa.String(16), nullable=False, server_default="anthropic"))
    op.add_column("ai_analyses", sa.Column("usage_json", JSONB))
    op.add_column("ai_analyses", sa.Column("price_in_per_mtok", sa.Numeric(12, 6)))
    op.add_column("ai_analyses", sa.Column("price_out_per_mtok", sa.Numeric(12, 6)))
    op.drop_index("ix_ai_input_hash", table_name="ai_analyses")
    op.create_index(
        "ix_ai_input_hash", "ai_analyses", ["signal_id", "provider", "input_hash", "prompt_version", "model"]
    )
    op.create_index("ix_ai_provider_model", "ai_analyses", ["provider", "model", "requested_at"])


def downgrade() -> None:
    op.drop_index("ix_ai_provider_model", table_name="ai_analyses")
    op.drop_index("ix_ai_input_hash", table_name="ai_analyses")
    op.create_index("ix_ai_input_hash", "ai_analyses", ["signal_id", "input_hash", "prompt_version", "model"])
    for c in ("price_out_per_mtok", "price_in_per_mtok", "usage_json", "provider"):
        op.drop_column("ai_analyses", c)
