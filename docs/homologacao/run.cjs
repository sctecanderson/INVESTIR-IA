/* Homologação funcional do Diário — conduz a INTERFACE real (desktop e mobile) contra a API e o
 * PostgreSQL de teste e grava evidências em docs/homologacao/. Uso:
 *   NODE_PATH=/opt/node-tools/node_modules node docs/homologacao/run.cjs
 * Pré-requisito: backend em :8010 (banco *_test, custos fee=0.50 spread=1 slippage=1) e Vite em :5183. */
const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');

const BASE = 'http://127.0.0.1:5183';
const OUT = path.join(__dirname);
const IMG = path.join(OUT, 'img');
const ev = { steps: [], ui: {}, notes: [] };
const log = (s) => { ev.steps.push(s); console.log(s); };
const spNow = () => new Date().toLocaleString('sv-SE', { timeZone: 'America/Sao_Paulo' }).replace(' ', 'T');
const wait = (p, ms = 1150) => p.waitForTimeout(ms);
const dd = (scope, label) =>
  scope.locator('dt', { hasText: new RegExp(`^${label.replace(/[()]/g, '\\$&')}$`) }).locator('xpath=following-sibling::dd');
const api = async (p, url) => (await p.request.get(BASE + '/api/v1/journal' + url)).json();

/* A página rola dentro de <main>; para capturar TUDO, o viewport é ampliado até a altura do conteúdo. */
async function shot(p, name) {
  const vp = p.viewportSize();
  const h = await p.evaluate(() => {
    const m = document.querySelector('main');
    return Math.ceil(m.getBoundingClientRect().top + m.scrollHeight + 8);
  });
  await p.setViewportSize({ width: vp.width, height: Math.max(vp.height, h) });
  await p.waitForTimeout(150);
  await p.screenshot({ path: path.join(IMG, name + '.png') });
  await p.setViewportSize(vp);
}
async function overflow(p, tag) {
  const o = await p.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth,
    inner: [...document.querySelectorAll('main *')].filter((e) => e.getBoundingClientRect().right > window.innerWidth + 1 && !e.closest('.overflow-x-auto')).length }));
  ev.ui[tag] = o; return o;
}
async function readDetail(p) {
  await p.waitForTimeout(900); // deixa a releitura silenciosa do detalhe terminar
  return p.evaluate(() => {
    const m = {};
    document.querySelectorAll('dt').forEach((dt) => { m[dt.textContent.trim()] = dt.nextElementSibling?.textContent.trim(); });
    return { entrada: m['Entrada'], saida: m['Saída'], motivoSaida: m['Motivo de saída'], pontos: m['Pontos (bruto)'], bruto: m['Resultado bruto'],
      custos: m['Custos'], liquido: m['Resultado líquido'], r: m['Múltiplo de R'], estado: document.querySelector('[class*="rounded"][class*="border"] span')?.textContent };
  });
}
async function register(p, f) {
  await p.getByRole('button', { name: /Nova operação/ }).click();
  const form = p.getByRole('form', { name: 'Registrar operação' });
  await form.getByLabel('Ativo').selectOption(f.symbol);
  await form.getByLabel('Direção').selectOption(f.direction);
  await form.getByLabel('Contratos').fill(String(f.contracts));
  if (f.entry) await form.getByLabel(/Entrada planejada/).fill(f.entry);
  if (f.stop) await form.getByLabel(/Stop planejado/).fill(f.stop);
  if (f.target) await form.getByLabel(/Alvos/).fill(f.target);
  if (f.strategy) await form.getByLabel(/Estratégia/).fill(f.strategy);
  if (f.shot) await shot(p, f.shot);
  await form.getByRole('button', { name: 'Registrar operação' }).click();
  await p.getByLabel('Ações disponíveis').waitFor();
}
async function open(p, price) {
  await wait(p);
  await p.getByRole('button', { name: 'Abrir', exact: true }).click();
  const f = p.getByRole('form', { name: 'Abrir operação' });
  await f.getByLabel('Preço de entrada').fill(price);
  await f.getByLabel(/Ocorreu em/).fill(spNow());
  await f.getByRole('button', { name: 'Confirmar' }).click();
  await p.getByText(/evento ABERTA registrado/).waitFor();
}
async function close(p, price, reason) {
  await wait(p);
  await p.getByRole('button', { name: 'Encerrar', exact: true }).click();
  const f = p.getByRole('form', { name: 'Encerrar operação' });
  await f.getByLabel('Preço de saída').fill(price);
  await f.getByLabel('Motivo de saída').selectOption(reason);
  await f.getByLabel(/Ocorreu em/).fill(spNow());
  await f.getByRole('button', { name: 'Confirmar' }).click();
  await p.getByText(/evento ENCERRADA registrado/).waitFor();
}

(async () => {
  const b = await chromium.launch();
  const mk = (w, h) => b.newContext({ baseURL: BASE, viewport: { width: w, height: h }, deviceScaleFactor: 2 });
  const dctx = await mk(1280, 900), mctx = await mk(390, 844);
  const d = await dctx.newPage(), m = await mctx.newPage();
  const errs = [];
  for (const [n, p] of [['desktop', d], ['mobile', m]]) {
    p.on('pageerror', (e) => errs.push(`${n}: ${e}`));
    p.on('console', (c) => c.type() === 'error' && !/WebSocket|403/.test(c.text()) && errs.push(`${n}: ${c.text()}`));
  }

  // ---------- E (parte 1): estado vazio ----------
  await d.goto('/diario'); await m.goto('/diario');
  await d.getByText('Nenhuma operação registrada ainda.').first().waitFor();
  await m.getByText('Nenhuma operação registrada ainda.').first().waitFor();
  await shot(d, 'E01-vazio-desktop'); await shot(m, 'E01-vazio-mobile');
  await overflow(m, 'vazio-mobile');
  await d.getByRole('radio', { name: 'Estatísticas' }).click();
  await d.getByText('Sem operações para estatísticas.').waitFor();
  await shot(d, 'E02-estatisticas-vazio-desktop');
  await d.getByRole('radio', { name: 'Painel' }).click();
  log('E: estados vazios (painel e estatísticas) exibidos, sem indicadores inventados');

  // ---------- Cenário A: WIN compra com lucro ----------
  await register(d, { symbol: 'WIN', direction: 'COMPRA', contracts: 2, entry: '128000', stop: '127900', target: '128200', strategy: 'Homolog A', shot: 'A01-registro-desktop' });
  await open(d, '128000');
  await close(d, '128150', 'MANUAL');
  ev.A = { ui: await readDetail(d) }; await shot(d, 'A02-detalhe-encerrada-desktop');
  log('A: WIN compra criada, aberta e encerrada via UI: ' + JSON.stringify(ev.A.ui));
  await d.getByRole('button', { name: 'Fechar detalhe' }).click();

  // ---------- Cenário B: WDO venda com prejuízo ----------
  await register(d, { symbol: 'WDO', direction: 'VENDA', contracts: 3, entry: '5000,5', stop: '5010', target: '4990', strategy: 'Homolog B' });
  await open(d, '5000,5');
  await close(d, '5010', 'STOP');
  ev.B = { ui: await readDetail(d) }; await shot(d, 'B01-detalhe-encerrada-desktop');
  log('B: WDO venda criada, aberta e encerrada via UI: ' + JSON.stringify(ev.B.ui));
  await d.getByRole('button', { name: 'Fechar detalhe' }).click();

  // ---------- Cenário C: auditoria (nota + correção) na operação A ----------
  ev.C = {};
  await wait(d, 300);
  ev.C.before = await api(d, '/operations/DIA-WIN-00001');
  await d.getByRole('button', { name: /Ver detalhes de DIA-WIN-00001/ }).click();
  await d.getByRole('button', { name: 'Anotar', exact: true }).click();
  const fn = d.getByRole('form', { name: 'Anotar' });
  await fn.getByLabel(/Nota/).fill('Saída antecipada por receio de reversão.');
  await fn.getByRole('button', { name: 'Confirmar' }).click();
  await d.getByText(/evento NOTA registrado/).waitFor();
  const trail = d.getByRole('region', { name: 'Trilha de eventos' });
  await trail.getByRole('listitem').filter({ hasText: 'Encerrada' }).getByRole('button', { name: 'Corrigir' }).click();
  const fcor = d.getByRole('form', { name: /Corrigir evento de encerramento/ });
  await fcor.getByLabel(/Novo preço de saída/).fill('128140');
  await fcor.getByLabel(/Motivo \(obrigatório/).fill('Preço de saída digitado errado (128150 em vez de 128140).');
  await fcor.getByRole('button', { name: 'Confirmar' }).click();
  await d.getByText(/evento CORRIGIDA registrado/).waitFor();
  ev.C.ui = await readDetail(d);
  await shot(d, 'C01-auditoria-trilha-desktop');
  ev.C.after = await api(d, '/operations/DIA-WIN-00001');
  log('C: nota e correção aplicadas via UI: ' + JSON.stringify(ev.C.ui));
  await d.getByRole('button', { name: 'Fechar detalhe' }).click();

  // C2: corrigir o evento de ABERTURA da operação B (WDO)
  ev.C2 = { before: await api(d, '/operations/DIA-WDO-00002') };
  await d.getByRole('button', { name: /Ver detalhes de DIA-WDO-00002/ }).click();
  await d.getByLabel('Trilha de eventos').waitFor();
  await d.getByRole('region', { name: 'Trilha de eventos' }).getByRole('listitem').filter({ hasText: 'Aberta' }).getByRole('button', { name: 'Corrigir' }).click();
  const fc2 = d.getByRole('form', { name: /Corrigir evento de abertura/ });
  await fc2.getByLabel('Preço de entrada').fill('5000');
  await fc2.getByLabel(/Motivo \(obrigatório/).fill('Preço de entrada digitado errado (5000,5 em vez de 5000).');
  await fc2.getByRole('button', { name: 'Confirmar' }).click();
  await d.getByText(/evento CORRIGIDA registrado/).waitFor();
  ev.C2.ui = await readDetail(d); ev.C2.after = await api(d, '/operations/DIA-WDO-00002');
  await shot(d, 'C02-correcao-abertura-desktop');
  log('C2: correção da abertura de B: ' + JSON.stringify(ev.C2.ui));
  await d.getByRole('button', { name: 'Fechar detalhe' }).click();

  // ---------- Cenário D (UI): conflito entre duas abas ----------
  await register(d, { symbol: 'WIN', direction: 'VENDA', contracts: 1, entry: '128500', stop: '128600', strategy: 'Homolog D' });
  await open(d, '128500');
  const tab2 = await dctx.newPage(); await tab2.goto('/diario');
  await tab2.getByRole('button', { name: /Ver detalhes de DIA-WIN-00003/ }).click();
  await tab2.getByRole('button', { name: 'Anular', exact: true }).click();
  const fa = tab2.getByRole('form', { name: /Anular operação/ });
  await fa.getByLabel(/Motivo/).fill('Lançamento indevido (homologação).');
  await fa.getByRole('button', { name: 'Confirmar' }).click();
  await tab2.getByText(/evento CANCELADA registrado/).waitFor();
  await d.getByRole('button', { name: 'Encerrar', exact: true }).click(); // aba 1 ainda com estado antigo
  const fcl = d.getByRole('form', { name: 'Encerrar operação' });
  await fcl.getByLabel('Preço de saída').fill('128400');
  await fcl.getByRole('button', { name: 'Confirmar' }).click();
  await d.getByRole('alert').filter({ hasText: 'mudou de estado' }).waitFor();
  await shot(d, 'D01-conflito-409-desktop');
  ev.D = { conflict: { op: await api(d, '/operations/DIA-WIN-00003') } };
  ev.D.conflict.buttons = await d.getByLabel('Ações disponíveis').getByRole('button').allTextContents();
  log('D: conflito 409 — eventos=' + ev.D.conflict.op.events.map((e) => e.type).join(',') + ' botões=' + ev.D.conflict.buttons.join('|'));
  await tab2.close();
  await d.getByRole('button', { name: 'Fechar detalhe' }).click();

  // ---------- Cenário E: revisão de interface (desktop e mobile) ----------
  // formulário com erro de validação local
  await d.getByRole('button', { name: /Nova operação/ }).click();
  await d.getByLabel(/Stop planejado/).fill('1.12345');
  await d.getByRole('button', { name: 'Registrar operação' }).click();
  await d.getByRole('alert').filter({ hasText: 'até 4 casas' }).waitFor();
  await shot(d, 'E03-form-erro-validacao-desktop');
  await d.getByRole('button', { name: 'Fechar', exact: true }).click();
  // painel, histórico, filtros, estatísticas, semana — desktop
  await d.getByRole('radio', { name: 'Painel' }).click(); await d.getByRole('table').first().waitFor(); await shot(d, 'E04-painel-desktop');
  await d.getByRole('radio', { name: 'Histórico' }).click();
  const filt = d.getByRole('form', { name: 'Filtros do histórico' });
  await shot(d, 'E05-historico-desktop');
  await filt.getByLabel('Ativo').selectOption('WDO');
  await d.getByRole('table', { name: /Histórico/ }).getByRole('row').nth(1).waitFor();
  ev.E = { filtroWDO: await d.getByRole('table', { name: /Histórico/ }).getByRole('row').count() - 1 };
  await shot(d, 'E06-historico-filtro-wdo-desktop');
  await filt.getByLabel('Ativo').selectOption('');
  await filt.getByLabel('Estado').selectOption('CANCELADA'); // anulada aparece como ANULADA — verificar vazio e ANULADA
  await d.getByText('Nenhuma operação encontrada com estes filtros.').waitFor();
  await shot(d, 'E07-historico-vazio-filtro-desktop');
  await filt.getByLabel('Estado').selectOption('ANULADA');
  await d.getByText('DIA-WIN-00003').first().waitFor();
  await filt.getByLabel('Estado').selectOption('');
  await d.getByRole('radio', { name: 'Estatísticas' }).click();
  await d.getByRole('radio', { name: 'Ativo' }).click();
  await d.getByRole('row', { name: /WIN/ }).first().waitFor();
  await shot(d, 'E08-estatisticas-por-ativo-desktop');
  ev.E.stats = (await api(d, '/stats?groupBy=symbol'));
  await d.getByRole('radio', { name: 'Resumo semanal' }).click();
  await d.getByText(/Frequência de ganhos/).first().waitFor();
  await shot(d, 'E09-semana-desktop');
  // estado de erro (queda da API simulada no navegador, NÃO no backend)
  await d.route('**/api/v1/journal/**', (r) => r.abort());
  await d.getByRole('radio', { name: 'Painel' }).click();
  await d.getByText(/Backend indisponível/).first().waitFor();
  await shot(d, 'E10-erro-api-indisponivel-desktop');
  await d.unroute('**/api/v1/journal/**');

  // mobile: mesmas telas
  await m.goto('/diario');
  await m.getByRole('table').first().waitFor();
  await shot(m, 'E11-painel-mobile'); await overflow(m, 'painel-mobile');
  await m.getByRole('radio', { name: 'Histórico' }).click(); await m.getByRole('table', { name: /Histórico/ }).waitFor();
  await shot(m, 'E12-historico-mobile'); await overflow(m, 'historico-mobile');
  await m.getByRole('radio', { name: 'Estatísticas' }).click(); await m.getByText('Resultado líquido').first().waitFor();
  await shot(m, 'E13-estatisticas-mobile'); await overflow(m, 'estatisticas-mobile');
  await m.getByRole('radio', { name: 'Resumo semanal' }).click(); await m.getByText(/Frequência de ganhos/).first().waitFor();
  await shot(m, 'E14-semana-mobile'); await overflow(m, 'semana-mobile');
  await m.getByRole('radio', { name: 'Painel' }).click();
  await m.getByRole('button', { name: /Ver detalhes de DIA-WIN-00001/ }).click();
  await m.getByLabel('Trilha de eventos').waitFor();
  await shot(m, 'E15-detalhe-mobile'); await overflow(m, 'detalhe-mobile');
  await m.getByRole('button', { name: /Nova operação/ }).click();
  await shot(m, 'E16-registro-mobile'); await overflow(m, 'registro-mobile');
  ev.E.noEditDelete = (await d.getByRole('button', { name: /editar|excluir|apagar|remover/i }).count()) === 0
    && (await m.getByRole('button', { name: /editar|excluir|apagar|remover/i }).count()) === 0;
  ev.consoleErrors = errs;
  fs.writeFileSync(path.join(OUT, 'evidence-ui.json'), JSON.stringify(ev, null, 2));
  console.log('console errors (exceto WebSocket):', JSON.stringify(errs));
  await b.close();
})().catch((e) => { console.error('FALHA', e); process.exit(1); });
