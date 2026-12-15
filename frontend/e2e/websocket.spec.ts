import { expect, test, type Page } from '@playwright/test';

/**
 * WebSocket do stream: a API só aceita `Origin` presente em CORS_ORIGINS. No E2E a origem autorizada é
 * exatamente http://127.0.0.1:5183 (ver playwright.config.ts); qualquer outra deve ser recusada (403).
 * Isolado do Diário: não usa nenhum dado ou tela do Diário.
 */
const API = 'ws://127.0.0.1:8010/api/v1/ws/stream';
const VIA_PROXY = 'ws://127.0.0.1:5183/api/v1/ws/stream';

type Outcome = { opened: boolean; first: string | null };

/** Abre o WebSocket a partir da página atual (o navegador define o Origin) e relata o resultado. */
function tryConnect(page: Page, url: string): Promise<Outcome> {
  return page.evaluate(
    (u) =>
      new Promise<Outcome>((resolve) => {
        const ws = new WebSocket(u);
        const done = (o: Outcome) => {
          try {
            ws.close();
          } catch {
            /* ignorado */
          }
          resolve(o);
        };
        const t = setTimeout(() => done({ opened: false, first: null }), 8000);
        ws.onmessage = (ev) => {
          clearTimeout(t);
          done({ opened: true, first: String(ev.data) });
        };
        ws.onerror = () => {
          clearTimeout(t);
          done({ opened: false, first: null });
        };
        ws.onclose = () => {
          clearTimeout(t);
          done({ opened: false, first: null });
        };
      }),
    url,
  );
}

test('origem autorizada (127.0.0.1:5183) conecta, direto na API e pelo proxy do Vite', async ({
  page,
}) => {
  await page.goto('/diario'); // origem da página = http://127.0.0.1:5183
  for (const url of [VIA_PROXY, API]) {
    const r = await tryConnect(page, url);
    expect(r.opened, url).toBe(true);
    expect(JSON.parse(r.first!).type).toBe('hello');
  }
});

test('o app mostra o fluxo conectado (sem "desconectado") na porta do E2E', async ({ page }) => {
  await page.goto('/diario');
  await expect(page.getByText(/Fluxo ao vivo/)).toBeVisible();
  await expect(page.getByText(/Fluxo desconectado/)).toHaveCount(0);
});

/**
 * O navegador não deixa escolher o Origin (e bloqueia páginas externas de falar com 127.0.0.1), então os
 * casos NEGATIVOS usam o WebSocket nativo do Node com o cabeçalho Origin explícito — o que a API realmente vê.
 */
function connectWithOrigin(url: string, origin: string): Promise<Outcome> {
  return new Promise((resolve) => {
    const ws = new WebSocket(url, { headers: { Origin: origin } } as unknown as string[]);
    const t = setTimeout(() => resolve({ opened: false, first: null }), 5000);
    ws.onmessage = (ev) => {
      clearTimeout(t);
      ws.close();
      resolve({ opened: true, first: String(ev.data) });
    };
    ws.onerror = () => {
      clearTimeout(t);
      resolve({ opened: false, first: null });
    };
  });
}

test('controle: a mesma técnica com a origem autorizada conecta (o teste negativo não é vazio)', async () => {
  for (const url of [API, VIA_PROXY]) {
    const r = await connectWithOrigin(url, 'http://127.0.0.1:5183');
    expect(r.opened, url).toBe(true);
    expect(JSON.parse(r.first!).type).toBe('hello');
  }
});

for (const origin of [
  'http://evil.example',
  'http://127.0.0.1:5173', // porta padrão de dev: não é a origem do E2E
  'http://localhost:5183', // mesmo host lógico, outra grafia
  'http://127.0.0.1:5184',
  'https://127.0.0.1:5183',
  'null',
]) {
  test(`origem NÃO autorizada é recusada (403): ${origin}`, async () => {
    for (const url of [API, VIA_PROXY]) {
      const r = await connectWithOrigin(url, origin);
      expect(r.opened, `${url} deveria recusar Origin ${origin}`).toBe(false);
    }
  });
}
