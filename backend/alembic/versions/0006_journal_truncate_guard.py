"""Diário: bloqueio de TRUNCATE em journal_trades e journal_events (trigger de statement).

`forbid_mutation()` (0005) cobre UPDATE e DELETE por linha; o PostgreSQL não dispara trigger de linha em TRUNCATE.
Esta migração acrescenta `BEFORE TRUNCATE ... FOR EACH STATEMENT`, que também vale para TRUNCATE em cascata
(ex.: `TRUNCATE signals CASCADE` alcança `journal_trades` pela chave estrangeira e é bloqueado).

Exceção controlada, só para limpeza de testes: o TRUNCATE passa se, e somente se,
  (1) o banco atual tem nome terminado em `_test` e
  (2) a transação ligou `SET LOCAL journal.allow_truncate = 'on'` (vale só até o fim da transação).
Em `investir_ia` (desenvolvimento) ou qualquer outro banco, o bloqueio é incondicional: a variável é ignorada.
Quem é dono da tabela ainda pode DROP/DISABLE TRIGGER, uma ação explícita e auditável fora do alcance da aplicação.

Revision ID: 0006
Revises: 0005
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        r"""
        CREATE FUNCTION journal_is_test_database() RETURNS boolean AS $$
          SELECT current_database() LIKE '%\_test'
        $$ LANGUAGE sql STABLE;
        """
    )
    op.execute(
        r"""
        CREATE FUNCTION journal_forbid_truncate() RETURNS trigger AS $$
        BEGIN
          IF journal_is_test_database()
             AND coalesce(current_setting('journal.allow_truncate', true), '') = 'on' THEN
            RETURN NULL;
          END IF;
          RAISE EXCEPTION 'tabela % é append-only (TRUNCATE bloqueado)', TG_TABLE_NAME;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    for table in ("journal_trades", "journal_events"):
        op.execute(
            f"CREATE TRIGGER trg_{table}_no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION journal_forbid_truncate();"
        )


def downgrade() -> None:
    for table in ("journal_trades", "journal_events"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_truncate ON {table}")
    op.execute("DROP FUNCTION IF EXISTS journal_forbid_truncate()")
    op.execute("DROP FUNCTION IF EXISTS journal_is_test_database()")
