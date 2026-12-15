import { defineConfig } from '@playwright/test';

/**
 * E2E real: navegador → Vite (modo api) → FastAPI → PostgreSQL de TESTE.
 * Exige TEST_DATABASE_URL apontando para um banco cujo nome termina em `_test`
 * (o banco de desenvolvimento nunca é usado; ver e2e/global-setup.ts).
 */
const TEST_DB = process.env.TEST_DATABASE_URL ?? '';
const PY = process.env.E2E_PYTHON ?? '../backend/.venv/bin/python';
const API_PORT = 8010;
const WEB_PORT = 5183;

export default defineConfig({
  testDir: './e2e',
  globalSetup: './e2e/global-setup.ts',
  workers: 1, // um banco compartilhado: execução serial
  fullyParallel: false,
  retries: 0,
  timeout: 60_000,
  reporter: [['list']],
  outputDir: 'test-results',
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    viewport: { width: 1280, height: 900 },
    trace: 'off',
    launchOptions: process.env.E2E_CHROMIUM ? { executablePath: process.env.E2E_CHROMIUM } : {},
  },
  webServer: [
    {
      command: `${PY} -m uvicorn --factory app.main:app_factory --host 127.0.0.1 --port ${API_PORT}`,
      cwd: '../backend',
      url: `http://127.0.0.1:${API_PORT}/api/v1/journal/stats`,
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        ...(process.env as Record<string, string>),
        DATABASE_URL: TEST_DB,
        // A API valida o Origin do WebSocket contra CORS_ORIGINS. A porta do E2E (5183) não é a padrão (5173):
        // autoriza EXATAMENTE essa origem — sem curinga e sem relaxar a validação do backend.
        CORS_ORIGINS: `http://127.0.0.1:${WEB_PORT}`,
        // custos explícitos para o resultado líquido ser verificável à mão (ver diario.spec.ts)
        JOURNAL_FEE_PER_CONTRACT_PER_SIDE: '0.50',
        JOURNAL_SPREAD_POINTS: '0',
        JOURNAL_SLIPPAGE_TICKS: '0',
      },
    },
    {
      command: `npx vite --host 127.0.0.1 --port ${WEB_PORT} --strictPort`,
      url: `http://127.0.0.1:${WEB_PORT}`,
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        ...(process.env as Record<string, string>),
        VITE_DATA_SOURCE: 'api',
        API_PROXY: `http://127.0.0.1:${API_PORT}`,
      },
    },
  ],
});
