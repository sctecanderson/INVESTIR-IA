import { execFileSync } from 'node:child_process';
import { resolve } from 'node:path';
import { resetJournal, testDatabaseUrl } from './db';

/** Valida o banco de teste, aplica as migrações (idempotente) e parte de um Diário vazio. */
export default function globalSetup() {
  const url = testDatabaseUrl();
  const py = resolve(process.env.E2E_PYTHON ?? '../backend/.venv/bin/python');
  execFileSync(py, ['-m', 'alembic', 'upgrade', 'head'], {
    cwd: resolve('../backend'),
    env: { ...process.env, DATABASE_URL: url },
    stdio: 'pipe',
  });
  resetJournal();
}
