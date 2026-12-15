import { expect, test, type Locator, type Page } from '@playwright/test';
import { resetJournal } from './db';

/**
 * E2E do Diário: navegador real → Vite → FastAPI → PostgreSQL de teste.
 * Nenhum dado é fabricado no frontend: tudo o que aparece vem da API a partir do que o teste digita.
 *
 * Conta de referência (feita à mão, independente do backend): WIN, 2 contratos, +100 pontos,
 * R$ 0,20/ponto → bruto R$ 40,00. Corretagem configurada em R$ 0,50 por contrato por lado:
 * 2 × 0,50 × 2 contratos = R$ 2,00 → líquido R$ 38,00 (spread/derrapagem = 0).
 */
const SHOTS = process.env.E2E_SCREENSHOTS === '1';
test.use({ deviceScaleFactor: SHOTS ? 2 : 1 });

/** A página rola dentro de <main>: amplia o viewport até a altura do conteúdo para capturar tudo. */
async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  const vp = page.viewportSize()!;
  const h = await page.evaluate(() => {
    const m = document.querySelector('main')!;
    return Math.ceil(m.getBoundingClientRect().top + m.scrollHeight + 8);
  });
  await page.setViewportSize({ width: vp.width, height: Math.max(vp.height, h) });
  await page.waitForTimeout(150);
  await page.screenshot({ path: `../docs/img-8-3/${name}.png` });
  await page.setViewportSize(vp);
}

/** Agora em Brasília (UTC-3) no formato de <input type="datetime-local"> com segundos. */
const spNow = () =>
  new Date().toLocaleString('sv-SE', { timeZone: 'America/Sao_Paulo' }).replace(' ', 'T');
const pause = (page: Page, ms = 1100) => page.waitForTimeout(ms); // garante evento > registro

const dd = (scope: Page | Locator, label: string) =>
  scope
    .locator('dt', { hasText: new RegExp(`^${label.replace(/[()]/g, '\\$&')}$`) })
    .locator('xpath=following-sibling::dd');

async function register(page: Page, symbol: 'WIN' | 'WDO', contracts: string) {
  await page.getByRole('button', { name: /Nova operação/ }).click();
  const f = page.getByRole('form', { name: 'Registrar operação' });
  await f.getByLabel('Ativo').selectOption(symbol);
  await f.getByLabel('Contratos').fill(contracts);
  await f.getByLabel(/Entrada planejada/).fill('128000');
  await f.getByLabel(/Stop planejado/).fill('127900');
  await f.getByLabel(/Estratégia/).fill('Rompimento E2E');
  await shot(page, '01-registro');
  await f.getByRole('button', { name: 'Registrar operação' }).click();
  await expect(page.getByLabel('Ações disponíveis')).toBeVisible();
}

test.beforeEach(() => resetJournal());

test('banner: /diario é "registro manual e simulado"; outras páginas não mudam', async ({
  page,
}) => {
  await page.goto('/diario');
  const note = page.getByRole('note').first();
  await expect(note).toContainText('REGISTRO MANUAL E SIMULADO');
  await expect(note).not.toContainText('DADOS FICTÍCIOS');
  await page.goto('/radar');
  await expect(page.getByRole('note').first()).toContainText('DADOS FICTÍCIOS');
});

test('banco vazio: estados vazios, sem indicadores inventados', async ({ page }) => {
  await page.goto('/diario');
  await expect(page.getByText('Nenhuma operação registrada ainda.')).toBeVisible();
  await page.getByRole('radio', { name: 'Estatísticas' }).click();
  await expect(page.getByText('Sem operações para estatísticas.')).toBeVisible();
});

test('fluxo completo: criar → abrir → encerrar → histórico → resultado financeiro', async ({
  page,
}) => {
  await page.goto('/diario');
  await register(page, 'WIN', '2');
  await expect(page.getByText('DIA-WIN-00001').first()).toBeVisible();
  await expect(page.getByText('PLANEJADA').first()).toBeVisible();

  // abertura com data/hora real informada (Brasília) e preço com casa decimal
  await pause(page);
  const openedAt = spNow();
  await page.getByRole('button', { name: 'Abrir', exact: true }).click();
  const fo = page.getByRole('form', { name: 'Abrir operação' });
  await fo.getByLabel('Preço de entrada').fill('128000,5');
  await fo.getByLabel(/Ocorreu em/).fill(openedAt);
  await fo.getByRole('button', { name: 'Confirmar' }).click();
  await expect(page.getByText(/DIA-WIN-00001: evento ABERTA registrado/)).toBeVisible();
  await expect(dd(page, 'Entrada')).toContainText('128.000,5'); // precisão preservada

  // fuso preservado: o horário exibido na trilha é o informado (HH:mm de Brasília)
  const hhmm = openedAt.slice(11, 16);
  const trail = page.getByRole('region', { name: 'Trilha de eventos' });
  await expect(trail.getByRole('listitem').filter({ hasText: 'Aberta' })).toContainText(hhmm);

  // encerramento
  await pause(page);
  await page.getByRole('button', { name: 'Encerrar', exact: true }).click();
  const fc = page.getByRole('form', { name: 'Encerrar operação' });
  await fc.getByLabel('Preço de saída').fill('128100,5');
  await fc.getByLabel('Motivo de saída').selectOption('ALVO');
  await fc.getByLabel(/Ocorreu em/).fill(spNow());
  await fc.getByRole('button', { name: 'Confirmar' }).click();
  await expect(page.getByText(/DIA-WIN-00001: evento ENCERRADA registrado/)).toBeVisible();

  // resultado financeiro calculado pela API
  await expect(dd(page, 'Pontos (bruto)')).toHaveText('+100');
  await expect(dd(page, 'Resultado bruto')).toHaveText('R$ +40,00');
  await expect(dd(page, 'Custos')).toHaveText('R$ 2,00');
  await expect(dd(page, 'Resultado líquido')).toHaveText('R$ +38,00');
  await shot(page, '02-detalhe');

  // não há como editar nem excluir
  await expect(page.getByRole('button', { name: /editar|excluir|apagar|remover/i })).toHaveCount(0);

  // histórico com filtros
  await page.getByRole('radio', { name: 'Histórico' }).click();
  const filters = page.getByRole('form', { name: 'Filtros do histórico' });
  await filters.getByLabel('Estado').selectOption('ENCERRADA');
  const table = page.getByRole('table', { name: 'Histórico de operações do diário' });
  await expect(table.getByRole('row').filter({ hasText: 'DIA-WIN-00001' })).toContainText(
    'R$ +38,00',
  );
  await shot(page, '03-historico');
  await filters.getByLabel('Ativo').selectOption('WDO');
  await expect(page.getByText('Nenhuma operação encontrada com estes filtros.')).toBeVisible();
  await filters.getByLabel('Ativo').selectOption('');
  await filters.getByLabel('Estado').selectOption('PLANEJADA');
  await expect(page.getByText('Nenhuma operação encontrada com estes filtros.')).toBeVisible();

  // estatísticas (só encerradas) e painel
  await page.getByRole('button', { name: 'Fechar detalhe' }).click();
  await page.getByRole('radio', { name: 'Estatísticas' }).click();
  await page.getByRole('radio', { name: 'Direção' }).click();
  await expect(page.getByText(/Amostra pequena \(1 encerradas; mínimo 30\)/)).toBeVisible();
  const net = page.getByText('Resultado líquido').first().locator('xpath=following-sibling::div');
  await expect(net).toHaveText('R$ +38,00');
  await expect(page.getByRole('row', { name: /COMPRA/ })).toContainText('R$ +38,00');
  await shot(page, '04-estatisticas');
  await page.getByRole('radio', { name: 'Resumo semanal' }).click();
  await expect(page.getByText(/Frequência de ganhos/).first()).toBeVisible();
  await shot(page, '05-semana');
});

test('occurredAt anterior ao registro: a API recusa, o erro aparece e o estado não muda', async ({
  page,
}) => {
  await page.goto('/diario');
  await register(page, 'WIN', '1');
  await page.getByRole('button', { name: 'Abrir', exact: true }).click();
  const fo = page.getByRole('form', { name: 'Abrir operação' });
  await fo.getByLabel('Preço de entrada').fill('128000');
  await fo.getByLabel(/Ocorreu em/).fill('2020-01-01T10:00');
  await fo.getByRole('button', { name: 'Confirmar' }).click();
  await expect(fo.getByRole('alert')).toBeVisible();
  await expect(page.getByText('PLANEJADA').first()).toBeVisible();
  await expect(page.getByRole('button', { name: 'Encerrar', exact: true })).toHaveCount(0);
});

test('cancelamento de PLANEJADA exige motivo e fica fora das estatísticas', async ({ page }) => {
  await page.goto('/diario');
  await register(page, 'WDO', '1');
  await page.getByRole('button', { name: 'Cancelar', exact: true }).click();
  const f = page.getByRole('form', { name: 'Cancelar operação' });
  await f.getByRole('button', { name: 'Confirmar' }).click();
  await expect(f.getByRole('alert')).toHaveText('Informe o motivo.');
  await f.getByLabel(/Motivo/).fill('Setup invalidado antes da entrada');
  await f.getByRole('button', { name: 'Confirmar' }).click();
  await expect(page.getByText(/evento CANCELADA registrado/)).toBeVisible();
  await expect(page.getByText('Fora das estatísticas')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Abrir', exact: true })).toHaveCount(0);
});

test('conflito 409: outra aba anula a operação; a ação é recusada e a tela se atualiza', async ({
  browser,
}) => {
  const ctx = await browser.newContext({ baseURL: 'http://127.0.0.1:5183' });
  const a = await ctx.newPage();
  const b = await ctx.newPage();
  await a.goto('/diario');
  await register(a, 'WIN', '1');
  await pause(a);
  await a.getByRole('button', { name: 'Abrir', exact: true }).click();
  const fo = a.getByRole('form', { name: 'Abrir operação' });
  await fo.getByLabel('Preço de entrada').fill('128000');
  await fo.getByRole('button', { name: 'Confirmar' }).click();
  await expect(a.getByRole('button', { name: 'Encerrar', exact: true })).toBeVisible();

  // aba B anula (cancelar uma ABERTA) — pela própria interface
  await b.goto('/diario');
  await b.getByRole('button', { name: /Ver detalhes de DIA-WIN-00001/ }).click();
  await b.getByRole('button', { name: 'Anular', exact: true }).click();
  const fb = b.getByRole('form', { name: /Anular operação/ });
  await fb.getByLabel(/Motivo/).fill('Lançamento indevido');
  await fb.getByRole('button', { name: 'Confirmar' }).click();
  await expect(b.getByText(/evento CANCELADA registrado/)).toBeVisible();

  // aba A ainda mostra "Encerrar" (estado antigo) e tenta encerrar
  await a.getByRole('button', { name: 'Encerrar', exact: true }).click();
  const fc = a.getByRole('form', { name: 'Encerrar operação' });
  await fc.getByLabel('Preço de saída').fill('128100');
  await fc.getByRole('button', { name: 'Confirmar' }).click();

  await expect(a.getByRole('alert').filter({ hasText: 'mudou de estado' })).toBeVisible();
  await expect(a.getByText('ANULADA').first()).toBeVisible();
  const actions = a.getByLabel('Ações disponíveis');
  await expect(actions.getByRole('button', { name: 'Encerrar' })).toHaveCount(0);
  await expect(actions.getByRole('button', { name: 'Anular' })).toHaveCount(0);
  await expect(actions.getByRole('button', { name: 'Anotar' })).toBeVisible();
  await expect(a.getByRole('form', { name: 'Encerrar operação' })).toHaveCount(0);
  await ctx.close();
});

test('captura mobile (somente com E2E_SCREENSHOTS=1)', async ({ browser }) => {
  test.skip(!SHOTS, 'gera apenas as capturas de documentação');
  const ctx = await browser.newContext({
    baseURL: 'http://127.0.0.1:5183',
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 2,
  });
  const p = await ctx.newPage();
  await p.goto('/diario');
  await register(p, 'WIN', '1');
  await shot(p, '06-mobile');
  await ctx.close();
});

/* ---------- F1: correções enviam só o que mudou; originais preservados ---------- */
const apiOp = async (page: Page, id: string) =>
  (await (await page.request.get(`/api/v1/journal/operations/${id}`)).json()) as {
    header: Record<string, unknown>;
    state: string;
    entryPrice: string;
    exitPrice: string;
    exitReason: string;
    events: {
      id: number;
      type: string;
      payload: Record<string, string>;
      corrects: number | null;
    }[];
  };

async function registerOpenClose(page: Page, exitReason: 'MANUAL' | 'STOP') {
  await page.goto('/diario');
  await page.getByRole('button', { name: /Nova operação/ }).click();
  const f = page.getByRole('form', { name: 'Registrar operação' });
  await f.getByLabel('Contratos').fill('2');
  await f.getByLabel(/Entrada planejada/).fill('128000');
  await f.getByLabel(/Stop planejado/).fill('127900');
  await f.getByLabel(/Alvos/).fill('128200 128300');
  await f.getByLabel(/Estratégia/).fill('Regressão F1');
  await f.getByRole('button', { name: 'Registrar operação' }).click();
  await expect(page.getByLabel('Ações disponíveis')).toBeVisible();
  await pause(page);
  await page.getByRole('button', { name: 'Abrir', exact: true }).click();
  const fo = page.getByRole('form', { name: 'Abrir operação' });
  await fo.getByLabel('Preço de entrada').fill('128000');
  await fo.getByRole('button', { name: 'Confirmar' }).click();
  await expect(page.getByText(/evento ABERTA registrado/)).toBeVisible();
  await pause(page);
  await page.getByRole('button', { name: 'Encerrar', exact: true }).click();
  const fc = page.getByRole('form', { name: 'Encerrar operação' });
  await fc.getByLabel('Preço de saída').fill('128150');
  await fc.getByLabel('Motivo de saída').selectOption(exitReason);
  await fc.getByRole('button', { name: 'Confirmar' }).click();
  await expect(page.getByText(/evento ENCERRADA registrado/)).toBeVisible();
}

test('F1: corrigir só o preço de saída NÃO altera o motivo (MANUAL permanece)', async ({
  page,
}) => {
  await registerOpenClose(page, 'MANUAL');
  const before = await apiOp(page, 'DIA-WIN-00001');
  expect(before.exitReason).toBe('MANUAL');

  const trail = page.getByRole('region', { name: 'Trilha de eventos' });
  await trail
    .getByRole('listitem')
    .filter({ hasText: 'Encerrada' })
    .getByRole('button', { name: 'Corrigir' })
    .click();
  const f = page.getByRole('form', { name: /Corrigir evento de encerramento/ });
  await expect(f.getByLabel('Motivo de saída')).toHaveValue(''); // "Manter atual (MANUAL)"
  await f.getByLabel(/Novo preço de saída/).fill('128140');
  await f.getByLabel(/Motivo \(obrigatório/).fill('Saída digitada errada.');
  await f.getByRole('button', { name: 'Confirmar' }).click();
  await expect(page.getByText(/evento CORRIGIDA registrado/)).toBeVisible();

  const after = await apiOp(page, 'DIA-WIN-00001');
  const corr = after.events.find((e) => e.type === 'CORRIGIDA')!;
  expect(corr.payload).toEqual({ exitPrice: '128140' }); // nada além do preço
  expect(after.exitReason).toBe('MANUAL');
  expect(after.exitPrice).toBe('128140');
  await expect(dd(page, 'Motivo de saída')).toHaveText('MANUAL');
  // eventos originais preservados e cabeçalho intacto
  expect(after.events.slice(0, before.events.length)).toEqual(before.events);
  expect(after.header).toEqual(before.header);
});

test('F1: corrigir só a entrada não altera stop, alvos nem demais campos do plano', async ({
  page,
}) => {
  await registerOpenClose(page, 'STOP');
  const before = await apiOp(page, 'DIA-WIN-00001');
  const trail = page.getByRole('region', { name: 'Trilha de eventos' });
  await trail
    .getByRole('listitem')
    .filter({ hasText: 'Aberta' })
    .getByRole('button', { name: 'Corrigir' })
    .click();
  const f = page.getByRole('form', { name: /Corrigir evento de abertura/ });
  await f.getByLabel('Preço de entrada').fill('127990');
  await f.getByLabel(/Motivo \(obrigatório/).fill('Entrada digitada errada.');
  await f.getByRole('button', { name: 'Confirmar' }).click();
  await expect(page.getByText(/evento CORRIGIDA registrado/)).toBeVisible();

  const after = await apiOp(page, 'DIA-WIN-00001');
  const corr = after.events.find((e) => e.type === 'CORRIGIDA')!;
  expect(corr.payload).toEqual({ entryPrice: '127990' });
  expect(after.entryPrice).toBe('127990');
  expect(after.exitPrice).toBe(before.exitPrice);
  expect(after.exitReason).toBe('STOP');
  expect(after.header).toEqual(before.header); // stop 127900, alvos e estratégia intactos
  expect(after.events.slice(0, before.events.length)).toEqual(before.events);
  await expect(dd(page, 'Stop planejado')).toHaveText('127.900');
  await expect(dd(page, 'Alvos')).toHaveText('128.200 · 128.300');
});

/* ---------- F4: auditoria visual da trilha, antes e depois da correção ---------- */
test('F4: trilha marca o evento corrigido, o corretor e o motivo; originais seguem visíveis', async ({
  page,
}) => {
  await registerOpenClose(page, 'MANUAL');
  const trail = page.getByRole('region', { name: 'Trilha de eventos' });
  const closed = trail.getByRole('listitem').filter({ hasText: 'Encerrada' });

  // ANTES: sem marcas de correção; números dos eventos visíveis
  await expect(trail.getByText('Corrigido', { exact: true })).toHaveCount(0);
  await expect(closed).toContainText('#3');
  await expect(closed).toContainText('Preço de saída: 128.150');
  await shot(page, 'F4-trilha-antes');

  await closed.getByRole('button', { name: 'Corrigir' }).click();
  const f = page.getByRole('form', { name: /Corrigir evento de encerramento/ });
  await f.getByLabel(/Novo preço de saída/).fill('128140');
  await f.getByLabel(/Motivo \(obrigatório/).fill('Saída digitada errada.');
  await f.getByRole('button', { name: 'Confirmar' }).click();
  await expect(page.getByText(/evento CORRIGIDA registrado/)).toBeVisible();

  // DEPOIS: ids vindos da API
  const op = await apiOp(page, 'DIA-WIN-00001');
  const original = op.events.find((e) => e.type === 'ENCERRADA')!;
  const correction = op.events.find((e) => e.type === 'CORRIGIDA')!;
  expect(correction.corrects).toBe(original.id);

  const origLi = trail.locator(`li[data-event-id="${original.id}"]`);
  const corrLi = trail.locator(`li[data-event-id="${correction.id}"]`);
  await expect(origLi.getByText('Corrigido', { exact: true })).toBeVisible();
  await expect(origLi).toContainText(`Corrigido pelo evento #${correction.id}`);
  await expect(origLi).toContainText('motivo: Saída digitada errada.');
  await expect(origLi).toContainText('Preço de saída: 128.150'); // original intacto e visível
  await expect(origLi).toContainText('Motivo de saída: MANUAL');
  await expect(corrLi).toContainText(`Corrige o evento #${original.id} (Encerrada)`);
  await expect(corrLi).toContainText('128.150 → 128.140');
  await expect(corrLi).toContainText('Motivo: Saída digitada errada.');
  await expect(corrLi).not.toContainText('Motivo de saída'); // não foi alterado
  await expect(trail.getByText('Corrigido', { exact: true })).toHaveCount(1);
  await shot(page, 'F4-trilha-depois');
});

/* ---------- F2: histórico em 390 px (cartões) ---------- */
test('F2: histórico em 390 px usa cartões, sem rolagem horizontal e sem esconder o resultado', async ({
  browser,
}) => {
  const ctx = await browser.newContext({
    baseURL: 'http://127.0.0.1:5183',
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: SHOTS ? 2 : 1,
  });
  const page = await ctx.newPage();
  const J = '/api/v1/journal/operations';
  // massa criada pela API REAL (mesmos endpoints da interface): WDO venda com prejuízo e WIN aberta
  const mk = async (body: object) =>
    (await (await page.request.post(J, { data: body })).json()).operation;
  const wdo = await mk({ symbol: 'WDO', direction: 'VENDA', contracts: 3, plannedStop: '5010' });
  const wdoId = wdo.header.publicId as string;
  await page.request.post(`${J}/${wdoId}/open`, { data: { entryPrice: '5000.5' } });
  await page.request.post(`${J}/${wdoId}/close`, {
    data: { exitPrice: '5010', exitReason: 'STOP' },
  });
  const win = await mk({ symbol: 'WIN', direction: 'COMPRA', contracts: 2 });
  await page.request.post(`${J}/${win.header.publicId}/open`, { data: { entryPrice: '128000' } });

  await page.goto('/diario');
  await page.getByRole('radio', { name: 'Histórico' }).click();
  const list = page.getByRole('list', { name: 'Histórico de operações do diário' });
  await expect(list).toBeVisible();
  await expect(page.getByRole('table')).toHaveCount(0);

  const card = list.locator(`li[data-op-card="${wdoId}"]`);
  await expect(card).toContainText('WDO');
  await expect(card).toContainText('VENDA');
  await expect(card).toContainText('ENCERRADA');
  await expect(card).toContainText('R$ -288,00'); // −9,5 pts × R$10 × 3 = −285,00; corretagem 2 × 0,50 × 3 = 3,00 → líquido −288,00
  await expect(card).toContainText('Ações: Anotar · Corrigir');
  await expect(list.locator(`li[data-op-card="${win.header.publicId}"]`)).toContainText(
    'Ações: Encerrar · Anular · Anotar · Corrigir',
  );

  // sem rolagem horizontal: nem na página nem em contêineres internos
  const overflow = await page.evaluate(() => ({
    page: document.documentElement.scrollWidth - window.innerWidth,
    inner: [...document.querySelectorAll('main *')].filter(
      (e) => e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflowX !== 'visible',
    ).length,
  }));
  expect(overflow).toEqual({ page: 0, inner: 0 });
  // o resultado está dentro da área visível
  const box = (await card.getByText('R$ -288,00').boundingBox())!;
  expect(box.x + box.width).toBeLessThanOrEqual(390);
  expect(box.height).toBeLessThan(30); // "R$ -288,00" numa única linha

  // filtros e paginação preservados
  const filters = page.getByRole('form', { name: 'Filtros do histórico' });
  for (const l of [
    'Ativo',
    'Estado',
    'Direção',
    'Motivo de saída',
    'Estratégia',
    'De (data)',
    'Ordem',
  ])
    await expect(filters.getByLabel(l)).toBeVisible();
  await filters.getByLabel('Ativo').selectOption('WIN');
  await expect(list.locator('li')).toHaveCount(1);
  await expect(page.getByText(/1–1 de 1/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Anterior' })).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Próxima' })).toBeDisabled();
  await filters.getByLabel('Ativo').selectOption('');
  await expect(list.locator('li')).toHaveCount(2);
  await shot(page, 'F2-historico-mobile-390');

  // detalhes e ações continuam acessíveis
  await card.getByRole('button', { name: /Ver detalhes/ }).click();
  await expect(page.getByText(`Operação ${wdoId}`)).toBeVisible();
  await expect(
    page.getByLabel('Ações disponíveis').getByRole('button', { name: 'Anotar' }),
  ).toBeVisible();
  await shot(page, 'F2-detalhe-mobile-390');
  await ctx.close();
});
