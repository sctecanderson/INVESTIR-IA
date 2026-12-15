import { execFileSync } from 'node:child_process';

/** URL de teste validada: obrigatória, nome do banco terminando em `_test`, distinta de DATABASE_URL. */
export function testDatabaseUrl(): string {
  const url = process.env.TEST_DATABASE_URL;
  if (!url) throw new Error('E2E exige TEST_DATABASE_URL (PostgreSQL de teste).');
  const name = new URL(url.replace(/^postgresql\+\w+:/, 'postgresql:')).pathname.replace(/^\//, '');
  if (!name.endsWith('_test')) {
    throw new Error(`E2E recusado: o banco "${name}" não termina em _test.`);
  }
  if (process.env.DATABASE_URL && process.env.DATABASE_URL === url) {
    throw new Error('E2E recusado: TEST_DATABASE_URL igual a DATABASE_URL.');
  }
  return url;
}

const libpq = (url: string) => url.replace(/^postgresql\+\w+:/, 'postgresql:');

/**
 * Esvazia o Diário do banco de TESTE. O TRUNCATE só é aceito pelo próprio banco dentro desta
 * transação e em bancos `*_test` (trava da migração 0006).
 */
export function resetJournal(): void {
  execFileSync(
    'psql',
    [
      libpq(testDatabaseUrl()),
      '-v',
      'ON_ERROR_STOP=1',
      '-q',
      '-c',
      "BEGIN; SET LOCAL journal.allow_truncate = 'on'; TRUNCATE journal_events, journal_trades RESTART IDENTITY CASCADE; COMMIT;",
    ],
    { stdio: 'pipe' },
  );
}
