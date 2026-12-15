import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { JournalApi } from '@/data/api/JournalApi';
import type { Operation, Stats } from '@/domain/journal';
import { localToOffsetIso } from './labels';
import { JournalApiProvider } from './context';
import { JournalPage } from './JournalPage';

/* ---- Fixtures: formatam respostas no contrato da API (valores como texto) ---- */
const STATS: Stats = {
  n: 0,
  wins: 0,
  losses: 0,
  breakeven: 0,
  hitRate: null,
  avgWin: null,
  avgLoss: null,
  payoff: null,
  expectancy: null,
  profitFactor: null,
  grossTotal: '0.0000',
  costsTotal: '0.0000',
  netTotal: '0.0000',
  maxDrawdown: '0.0000',
  maxConsecutiveLosses: 0,
  avgR: null,
  rCount: 0,
  distribution: null,
  smallSample: true,
  minSample: 30,
  open: 0,
  planned: 0,
  cancelled: 0,
  annulled: 0,
  corrected: 0,
  disclaimer: 'Aviso estatístico da API.',
};

function op(over: Partial<Operation> & { id?: string } = {}): Operation {
  const { id = 'DIA-WIN-00001', ...rest } = over;
  return {
    header: {
      publicId: id,
      symbol: 'WIN',
      direction: 'COMPRA',
      contracts: 2,
      plannedEntry: null,
      plannedStop: null,
      plannedTargets: [],
      signalId: null,
      divergesFromSignal: false,
      strategyLabel: null,
      setupNote: null,
      contract: {
        symbol: 'WIN',
        pointValue: '0.2000',
        tick: '5.0000',
        homologated: false,
        status: 'DEMONSTRACAO_NAO_HOMOLOGADA',
      },
      costs: { feePerContractPerSide: '0.3000', spreadPoints: '5.0000', slippageTicks: '1.0000' },
      mode: 'SIMULADO',
    },
    state: 'PLANEJADA',
    allowedEvents: ['ABERTA', 'CANCELADA', 'NOTA'],
    entryPrice: null,
    entryAt: null,
    exitPrice: null,
    exitAt: null,
    exitReason: null,
    result: null,
    warnings: [],
    corrections: 0,
    notes: [],
    closeReason: null,
    inPnl: false,
    registeredAt: '2026-12-15T13:00:00Z',
    lastEventAt: '2026-12-15T13:00:00Z',
    events: [
      {
        id: 1,
        type: 'REGISTRADA',
        occurredAt: '2026-12-15T13:00:00Z',
        recordedAt: '2026-12-15T13:00:00Z',
        payload: {},
        corrects: null,
        reason: null,
      },
    ],
    ...rest,
  };
}
const OPEN = op({
  state: 'ABERTA',
  allowedEvents: ['ENCERRADA', 'CANCELADA', 'NOTA', 'CORRIGIDA'],
  entryPrice: '128000.0000',
  events: [
    {
      id: 1,
      type: 'REGISTRADA',
      occurredAt: '2026-12-15T13:00:00Z',
      recordedAt: '2026-12-15T13:00:00Z',
      payload: {},
      corrects: null,
      reason: null,
    },
    {
      id: 2,
      type: 'ABERTA',
      occurredAt: '2026-12-15T13:05:00Z',
      recordedAt: '2026-12-15T13:05:00Z',
      payload: { entryPrice: '128000.0000' },
      corrects: null,
      reason: null,
    },
  ],
});
const CLOSED = op({
  id: 'DIA-WDO-00002',
  state: 'ENCERRADA',
  allowedEvents: ['NOTA', 'CORRIGIDA'],
  inPnl: true,
  entryPrice: '5000.5000',
  exitPrice: '5010.0000',
  exitReason: 'ALVO',
  warnings: ['STOP_COM_RESULTADO_POSITIVO'],
  result: {
    gross: '123456789012.3456',
    fees: '1.2000',
    executionCost: '2.0000',
    costsTotal: '3.2000',
    net: '123456789009.1456',
    grossPoints: '9.5000',
    initialRisk: null,
    rMultiple: null,
    calcVersion: 'v1',
  },
});

interface Call {
  method: string;
  path: string;
  body: unknown;
  key: string | null;
}

function server(
  ops: Operation[],
  opts: { failWrites?: number; stats?: Stats; conflictTo?: Operation } = {},
) {
  const calls: Call[] = [];
  let fails = opts.failWrites ?? 0;
  const impl = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://x');
    const path = url.pathname.replace('/api/v1/journal', '');
    const method = init?.method ?? 'GET';
    const headers = init?.headers as Record<string, string> | undefined;
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({
      method,
      path: path + url.search,
      body,
      key: headers?.['Idempotency-Key'] ?? null,
    });
    const ok = (b: unknown, s = 200) => new Response(JSON.stringify(b), { status: s });
    if (method === 'POST') {
      if (opts.conflictTo) {
        const c = opts.conflictTo;
        opts.conflictTo = undefined;
        ops[ops.findIndex((o) => o.header.publicId === c.header.publicId)] = c;
        return ok({ error: { code: 'INVALID_TRANSITION', message: 'Transição inválida.' } }, 409);
      }
      if (fails > 0) {
        fails--;
        return ok({ error: { code: 'DATABASE_UNAVAILABLE', message: 'Banco indisponível.' } }, 503);
      }
      const id = path.split('/')[2] ?? 'DIA-WIN-00009';
      const target = ops.find((o) => o.header.publicId === id) ?? op({ id });
      return ok(
        {
          operation: target,
          event: {
            id: 9,
            type: 'ABERTA',
            occurredAt: '',
            recordedAt: '',
            payload: {},
            corrects: null,
            reason: null,
          },
          replayed: false,
        },
        201,
      );
    }
    if (path === '/operations') {
      const state = url.searchParams.get('state');
      const data = ops.filter((o) => !state || o.state === state);
      return ok({ data, total: data.length, limit: 20, offset: 0 });
    }
    if (path.startsWith('/operations/')) {
      const o = ops.find((x) => x.header.publicId === path.split('/')[2]);
      return o
        ? ok(o)
        : ok({ error: { code: 'OPERATION_NOT_FOUND', message: 'Operação não encontrada.' } }, 404);
    }
    if (path === '/stats')
      return ok({
        stats: opts.stats ?? STATS,
        breakdown: null,
        groupBy: null,
        filters: {},
        mode: 'SIMULADO',
      });
    if (path === '/digest/weekly')
      return ok({
        week: '2026-W50',
        start: '2026-12-07T00:00:00-03:00',
        end: '2026-12-14T00:00:00-03:00',
        stats: STATS,
        previousStats: { ...STATS, n: 1 },
        netDelta: '-5.50',
        daily: [{ date: '2026-12-15', n: 1, net: '-19.80' }],
        bestTrade: { id: 'DIA-WIN-00002', net: '-19.80' },
        worstTrade: { id: 'DIA-WIN-00002', net: '-19.80' },
        openAtWeekEnd: 0,
        annulledInWeek: 0,
        cancelledInWeek: 0,
        correctionsInWeek: 0,
        patterns: [],
        patternsSuppressed: true,
        summaryLines: ['Resumo da API.'],
        disclaimer: 'Aviso semanal.',
        mode: 'SIMULADO',
      });
    return ok({}, 404);
  });
  return { api: new JournalApi('', impl as unknown as typeof fetch), calls, impl };
}

function renderPage(api: JournalApi | null) {
  return render(
    <JournalApiProvider api={api}>
      <MemoryRouter>
        <JournalPage />
      </MemoryRouter>
    </JournalApiProvider>,
  );
}

describe('Diário — estados', () => {
  it('sem API (modo mock) mostra indisponibilidade e nenhum dado fictício', () => {
    renderPage(null);
    expect(
      screen.getByRole('heading', { level: 1, name: 'Diário de Operações' }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Diário indisponível/)).toBeInTheDocument();
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Nova operação/ })).not.toBeInTheDocument();
  });

  it('mostra carregando, depois vazio quando não há operações', async () => {
    renderPage(server([]).api);
    expect(screen.getAllByRole('status').length).toBeGreaterThan(0);
    expect(await screen.findByText('Nenhuma operação registrada ainda.')).toBeInTheDocument();
  });

  it('mostra erro com nova tentativa quando a API falha', async () => {
    const api = new JournalApi('', (() =>
      Promise.reject(new TypeError('x'))) as unknown as typeof fetch);
    renderPage(api);
    expect((await screen.findAllByText(/Backend indisponível/))[0]).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /Tentar novamente/ }).length).toBeGreaterThan(0);
  });

  it('exibe SIMULADO e aviso de amostra pequena vindo da API', async () => {
    renderPage(server([op()]).api);
    expect(screen.getAllByText('SIMULADO').length).toBeGreaterThan(0);
    expect(
      await screen.findByText(/Amostra pequena \(0 encerradas; mínimo 30\)/),
    ).toBeInTheDocument();
    expect(screen.getByText('Aviso estatístico da API.')).toBeInTheDocument();
  });
});

describe('Diário — operações e precisão', () => {
  it('lista operações, preserva dígitos Decimal e não oferece editar/excluir', async () => {
    const { api } = server([OPEN, CLOSED]);
    renderPage(api);
    const table = await screen.findByRole('table', { name: 'Operações recentes' });
    expect(within(table).getByText('DIA-WIN-00001')).toBeInTheDocument();
    expect(within(table).getByText(/123\.456\.789\.009,1456/)).toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: /editar|excluir|apagar|remover/i }),
    ).not.toBeInTheDocument();
  });

  it('detalhe: avisos da API, trilha de eventos, contrato não homologado', async () => {
    renderPage(server([CLOSED]).api);
    await userEvent.click(
      await screen.findByRole('button', { name: /Ver detalhes de DIA-WDO-00002/ }),
    );
    expect(await screen.findByText('Contrato não homologado')).toBeInTheDocument();
    expect(screen.getByText(/STOP com resultado positivo/)).toBeInTheDocument();
    const trail = screen.getByRole('region', { name: 'Trilha de eventos' });
    expect(within(trail).getByText('Registrada')).toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: /editar|excluir|apagar|remover/i }),
    ).not.toBeInTheDocument();
  });

  it('ações seguem allowedEvents: PLANEJADA oferece Abrir/Cancelar/Anotar, não Encerrar', async () => {
    renderPage(server([op()]).api);
    await userEvent.click(await screen.findByRole('button', { name: /Ver detalhes/ }));
    const actions = await screen.findByLabelText('Ações disponíveis');
    expect(within(actions).getByRole('button', { name: 'Abrir' })).toBeInTheDocument();
    expect(within(actions).getByRole('button', { name: 'Cancelar' })).toBeInTheDocument();
    expect(within(actions).getByRole('button', { name: 'Anotar' })).toBeInTheDocument();
    expect(within(actions).queryByRole('button', { name: 'Encerrar' })).not.toBeInTheDocument();
  });

  it('ABERTA: cancelar vira "Anular" e permite corrigir o evento de abertura', async () => {
    renderPage(server([OPEN]).api);
    await userEvent.click(await screen.findByRole('button', { name: /Ver detalhes/ }));
    const actions = await screen.findByLabelText('Ações disponíveis');
    expect(within(actions).getByRole('button', { name: 'Anular' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Corrigir' }));
    expect(screen.getByRole('form', { name: /Corrigir evento de abertura/ })).toBeInTheDocument();
  });
});

describe('Diário — escrita', () => {
  it('registra operação: preços como texto, chave de idempotência, sem campos inventados', async () => {
    const s = server([]);
    renderPage(s.api);
    await userEvent.click(await screen.findByRole('button', { name: /Nova operação/ }));
    const form = screen.getByRole('form', { name: 'Registrar operação' });
    await userEvent.selectOptions(within(form).getByLabelText('Ativo'), 'WDO');
    await userEvent.selectOptions(within(form).getByLabelText('Direção'), 'VENDA');
    await userEvent.clear(within(form).getByLabelText('Contratos'));
    await userEvent.type(within(form).getByLabelText('Contratos'), '3');
    await userEvent.type(
      within(form).getByLabelText(/Entrada planejada/),
      '5.000,5'.replace('.', ''),
    );
    await userEvent.click(within(form).getByRole('button', { name: 'Registrar operação' }));
    await waitFor(() => expect(s.calls.some((c) => c.method === 'POST')).toBe(true));
    const post = s.calls.find((c) => c.method === 'POST')!;
    expect(post.path).toBe('/operations');
    expect(post.body).toEqual({
      symbol: 'WDO',
      direction: 'VENDA',
      contracts: 3,
      plannedEntry: '5000.5',
    });
    expect(post.key).toMatch(/^[0-9a-f-]{36}$/);
  });

  it('validação local: preço com 5 casas não é enviado', async () => {
    const s = server([]);
    renderPage(s.api);
    await userEvent.click(await screen.findByRole('button', { name: /Nova operação/ }));
    await userEvent.type(screen.getByLabelText(/Stop planejado/), '1.12345');
    await userEvent.click(screen.getByRole('button', { name: 'Registrar operação' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/até 4 casas/);
    expect(s.calls.some((c) => c.method === 'POST')).toBe(false);
  });

  it('falha de escrita mostra o erro da API e a nova tentativa reutiliza a MESMA chave', async () => {
    const s = server([op()], { failWrites: 1 });
    renderPage(s.api);
    await userEvent.click(await screen.findByRole('button', { name: /Ver detalhes/ }));
    await userEvent.click(await screen.findByRole('button', { name: 'Abrir' }));
    const form = screen.getByRole('form', { name: 'Abrir operação' });
    await userEvent.type(within(form).getByLabelText('Preço de entrada'), '128000');
    await userEvent.click(within(form).getByRole('button', { name: 'Confirmar' }));
    expect(await within(form).findByText(/Banco indisponível/)).toBeInTheDocument();
    await userEvent.click(within(form).getByRole('button', { name: 'Confirmar' }));
    await waitFor(() => expect(s.calls.filter((c) => c.method === 'POST')).toHaveLength(2));
    const posts = s.calls.filter((c) => c.method === 'POST');
    expect(posts[0]!.key).toBe(posts[1]!.key);
    expect(posts[1]!.path).toBe('/operations/DIA-WIN-00001/open');
    expect(posts[1]!.body).toEqual({ entryPrice: '128000' });
    expect(await screen.findByText(/evento ABERTA registrado/)).toBeInTheDocument();
  });

  it('cancelamento exige motivo', async () => {
    const s = server([op()]);
    renderPage(s.api);
    await userEvent.click(await screen.findByRole('button', { name: /Ver detalhes/ }));
    await userEvent.click(await screen.findByRole('button', { name: 'Cancelar' }));
    const form = screen.getByRole('form', { name: 'Cancelar operação' });
    await userEvent.click(within(form).getByRole('button', { name: 'Confirmar' }));
    expect(within(form).getByRole('alert')).toHaveTextContent('Informe o motivo.');
    expect(s.calls.some((c) => c.method === 'POST')).toBe(false);
  });
});

describe('Diário — histórico, estatísticas e semana', () => {
  it('filtros viram parâmetros da API (datas com fuso, fim exclusivo)', async () => {
    const s = server([op(), CLOSED]);
    renderPage(s.api);
    await userEvent.click(await screen.findByRole('radio', { name: 'Histórico' }));
    const filters = await screen.findByRole('form', { name: 'Filtros do histórico' });
    await userEvent.selectOptions(within(filters).getByLabelText('Estado'), 'ENCERRADA');
    await userEvent.type(within(filters).getByLabelText('De (data)'), '2026-12-01');
    await userEvent.type(within(filters).getByLabelText(/Até/), '2026-12-31');
    await waitFor(() => {
      const last = [...s.calls]
        .reverse()
        .find((c) => c.path.startsWith('/operations?') && c.path.includes('end='));
      expect(last?.path).toContain('state=ENCERRADA');
      expect(last?.path).toContain('start=2026-12-01T00%3A00%3A00-03%3A00');
      expect(last?.path).toContain('end=2027-01-01T00%3A00%3A00-03%3A00');
    });
    expect(await screen.findByText('DIA-WDO-00002')).toBeInTheDocument();
  });

  it('estatísticas pedem groupBy à API; resumo semanal exibe texto da API', async () => {
    const s = server([op()]);
    renderPage(s.api);
    await userEvent.click(await screen.findByRole('radio', { name: 'Estatísticas' }));
    await userEvent.click(await screen.findByRole('radio', { name: 'Estratégia' }));
    await waitFor(() =>
      expect(s.calls.some((c) => c.path.includes('groupBy=strategy'))).toBe(true),
    );
    await userEvent.click(screen.getByRole('radio', { name: 'Resumo semanal' }));
    expect(await screen.findByText('Resumo da API.')).toBeInTheDocument();
    expect(screen.getByText('Aviso semanal.')).toBeInTheDocument();
    expect(screen.getByText(/melhor: DIA-WIN-00002 \(R\$ -19,80\)/)).toBeInTheDocument();
  });
});

describe('Diário — apresentação de módulos', () => {
  it('perda média e drawdown (módulos da API) não aparecem como ganho', async () => {
    const stats = { ...STATS, n: 3, smallSample: false, avgLoss: '19.80', maxDrawdown: '39.60' };
    renderPage(server([op()], { stats }).api);
    await userEvent.click(await screen.findByRole('radio', { name: 'Estatísticas' }));
    const loss = (await screen.findByText('Perda média (módulo)'))
      .nextElementSibling as HTMLElement;
    const dd = screen.getByText('Drawdown máximo (módulo)').nextElementSibling as HTMLElement;
    for (const el of [loss, dd]) {
      expect(el.textContent).not.toContain('+');
      expect(el.querySelector('.text-\\[\\#4ADE80\\]')).toBeNull();
    }
    expect(loss).toHaveTextContent('R$ 19,80');
  });
});

describe('Diário — conflito de estado (409)', () => {
  it('recarrega a operação, avisa e atualiza as ações conforme o allowedEvents mais recente', async () => {
    // operação concorrente encerrou DIA-WIN-00001 em outra aba
    const closedElsewhere = op({
      id: 'DIA-WIN-00001',
      state: 'ENCERRADA',
      allowedEvents: ['NOTA', 'CORRIGIDA'],
      exitPrice: '128100.0000',
      exitReason: 'ALVO',
    });
    const s2 = server([OPEN], { conflictTo: closedElsewhere });
    renderPage(s2.api);
    await userEvent.click(await screen.findByRole('button', { name: /Ver detalhes/ }));
    await userEvent.click(await screen.findByRole('button', { name: 'Encerrar' }));
    const form = screen.getByRole('form', { name: 'Encerrar operação' });
    await userEvent.type(within(form).getByLabelText('Preço de saída'), '128100');
    await userEvent.click(within(form).getByRole('button', { name: 'Confirmar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/mudou de estado/);
    const actions = await screen.findByLabelText('Ações disponíveis');
    await waitFor(() => {
      expect(within(actions).queryByRole('button', { name: 'Encerrar' })).not.toBeInTheDocument();
    });
    expect(within(actions).getByRole('button', { name: 'Anotar' })).toBeInTheDocument();
    expect(screen.queryByRole('form', { name: 'Encerrar operação' })).not.toBeInTheDocument();
    expect(screen.getAllByText('ENCERRADA').length).toBeGreaterThan(0);
  });
});

describe('Diário — occurredAt opcional', () => {
  it('converte data/hora local para ISO com fuso (-03:00) e rejeita inválidas', () => {
    expect(localToOffsetIso('2026-12-15T10:30')).toBe('2026-12-15T10:30:00-03:00');
    expect(localToOffsetIso('2026-12-15T10:30:15')).toBe('2026-12-15T10:30:15-03:00');
    expect(localToOffsetIso('2026-02-31T10:30')).toBeNull();
    expect(localToOffsetIso('2026-12-15T25:00')).toBeNull();
    expect(localToOffsetIso('15/12/2026 10:30')).toBeNull();
    expect(localToOffsetIso('')).toBeNull();
  });

  it('abertura e encerramento enviam occurredAt com fuso; sem preencher, o campo some', async () => {
    const s = server([op()]);
    renderPage(s.api);
    await userEvent.click(await screen.findByRole('button', { name: /Ver detalhes/ }));
    await userEvent.click(await screen.findByRole('button', { name: 'Abrir' }));
    let form = screen.getByRole('form', { name: 'Abrir operação' });
    await userEvent.type(within(form).getByLabelText('Preço de entrada'), '128000');
    await userEvent.type(within(form).getByLabelText(/Ocorreu em/), '2026-12-15T10:30');
    await userEvent.click(within(form).getByRole('button', { name: 'Confirmar' }));
    await waitFor(() => expect(s.calls.filter((c) => c.method === 'POST')).toHaveLength(1));
    expect(s.calls.find((c) => c.method === 'POST')!.body).toEqual({
      entryPrice: '128000',
      occurredAt: '2026-12-15T10:30:00-03:00',
    });
    await screen.findByText(/evento ABERTA registrado/);
    // sem data: corpo idêntico ao comportamento anterior
    await userEvent.click(await screen.findByRole('button', { name: 'Abrir' }));
    form = screen.getByRole('form', { name: 'Abrir operação' });
    await userEvent.type(within(form).getByLabelText('Preço de entrada'), '128001');
    await userEvent.click(within(form).getByRole('button', { name: 'Confirmar' }));
    await waitFor(() => expect(s.calls.filter((c) => c.method === 'POST')).toHaveLength(2));
    expect(s.calls.filter((c) => c.method === 'POST')[1]!.body).toEqual({ entryPrice: '128001' });
  });
});

/* ---- F1: correções enviam SOMENTE os campos alterados ---- */
const EV = (id: number, type: string, payload: Record<string, unknown>) => ({
  id,
  type,
  occurredAt: '2026-12-15T13:00:00Z',
  recordedAt: '2026-12-15T13:00:00Z',
  payload,
  corrects: null,
  reason: null,
});
const CLOSED_MANUAL = op({
  state: 'ENCERRADA',
  allowedEvents: ['NOTA', 'CORRIGIDA'],
  inPnl: true,
  entryPrice: '128000.0000',
  exitPrice: '128150.0000',
  exitReason: 'MANUAL',
  events: [
    EV(1, 'REGISTRADA', {}),
    EV(2, 'ABERTA', { entryPrice: '128000' }),
    EV(3, 'ENCERRADA', { exitPrice: '128150', exitReason: 'MANUAL' }),
  ],
});

async function startCorrection(ops: Operation[], eventLabel: 'Aberta' | 'Encerrada') {
  const s = server(ops);
  renderPage(s.api);
  await userEvent.click(await screen.findByRole('button', { name: /Ver detalhes/ }));
  const trail = await screen.findByRole('region', { name: 'Trilha de eventos' });
  const item = within(trail)
    .getAllByRole('listitem')
    .find((li) => li.textContent?.startsWith(eventLabel))!;
  await userEvent.click(within(item).getByRole('button', { name: 'Corrigir' }));
  const form = screen.getByRole('form', { name: /Corrigir evento/ });
  const submit = async (motivo = 'Digitei errado.') => {
    if (motivo) await userEvent.type(within(form).getByLabelText(/Motivo \(obrigatório/), motivo);
    await userEvent.click(within(form).getByRole('button', { name: 'Confirmar' }));
  };
  const post = () => s.calls.filter((c) => c.method === 'POST');
  return { s, form, submit, post };
}

describe('F1 — correção envia apenas o que mudou', () => {
  it('REGRESSÃO: corrigir só o preço de saída NÃO altera o motivo (MANUAL não vira ALVO)', async () => {
    const { form, submit, post } = await startCorrection([CLOSED_MANUAL], 'Encerrada');
    expect(within(form).getByLabelText('Motivo de saída')).toHaveValue(''); // "Manter atual (MANUAL)"
    expect(within(form).getByRole('option', { name: 'Manter atual (MANUAL)' })).toBeInTheDocument();
    await userEvent.type(within(form).getByLabelText(/Novo preço de saída/), '128140');
    await submit();
    await waitFor(() => expect(post()).toHaveLength(1));
    expect(post()[0]!.path).toBe('/operations/DIA-WIN-00001/corrections');
    expect(post()[0]!.body).toEqual({ eventId: 3, reason: 'Digitei errado.', exitPrice: '128140' });
    expect(post()[0]!.body).not.toHaveProperty('exitReason');
  });

  it('corrigir só o motivo de saída não envia preço', async () => {
    const { form, submit, post } = await startCorrection([CLOSED_MANUAL], 'Encerrada');
    await userEvent.selectOptions(within(form).getByLabelText('Motivo de saída'), 'STOP');
    await submit();
    await waitFor(() => expect(post()).toHaveLength(1));
    expect(post()[0]!.body).toEqual({ eventId: 3, reason: 'Digitei errado.', exitReason: 'STOP' });
  });

  it('corrigir preço e motivo juntos envia os dois', async () => {
    const { form, submit, post } = await startCorrection([CLOSED_MANUAL], 'Encerrada');
    await userEvent.type(within(form).getByLabelText(/Novo preço de saída/), '128140,5');
    await userEvent.selectOptions(within(form).getByLabelText('Motivo de saída'), 'ALVO');
    await submit();
    await waitFor(() => expect(post()).toHaveLength(1));
    expect(post()[0]!.body).toEqual({
      eventId: 3,
      reason: 'Digitei errado.',
      exitPrice: '128140.5',
      exitReason: 'ALVO',
    });
  });

  it('corrigir só a entrada envia apenas entryPrice (sem stop, alvo ou outros campos)', async () => {
    const { form, submit, post } = await startCorrection([OPEN], 'Aberta');
    await userEvent.type(within(form).getByLabelText('Preço de entrada'), '127990');
    await submit();
    await waitFor(() => expect(post()).toHaveLength(1));
    expect(post()[0]!.body).toEqual({
      eventId: 2,
      reason: 'Digitei errado.',
      entryPrice: '127990',
    });
    expect(Object.keys(post()[0]!.body as object).sort()).toEqual([
      'entryPrice',
      'eventId',
      'reason',
    ]);
  });

  it('valor igual ao atual não conta como alteração: nada é enviado', async () => {
    const { form, submit, post } = await startCorrection([CLOSED_MANUAL], 'Encerrada');
    await userEvent.type(within(form).getByLabelText(/Novo preço de saída/), '128150');
    await submit();
    expect(within(form).getByRole('alert')).toHaveTextContent(/igual ao atual/);
    expect(post()).toHaveLength(0);
  });

  it('preço igual ao atual + motivo alterado: só o motivo é enviado', async () => {
    const { form, submit, post } = await startCorrection([CLOSED_MANUAL], 'Encerrada');
    await userEvent.type(within(form).getByLabelText(/Novo preço de saída/), '128150');
    await userEvent.selectOptions(within(form).getByLabelText('Motivo de saída'), 'STOP');
    await submit();
    await waitFor(() => expect(post()).toHaveLength(1));
    expect(post()[0]!.body).toEqual({ eventId: 3, reason: 'Digitei errado.', exitReason: 'STOP' });
  });

  it('o motivo da correção continua obrigatório (contrato existente)', async () => {
    const { form, submit, post } = await startCorrection([CLOSED_MANUAL], 'Encerrada');
    await userEvent.type(within(form).getByLabelText(/Novo preço de saída/), '128140');
    await submit('');
    expect(within(form).getByRole('alert')).toHaveTextContent('Informe o motivo da correção.');
    expect(post()).toHaveLength(0);
  });

  it('encerrar (não é correção) continua exigindo e enviando o motivo de saída', async () => {
    const s = server([OPEN]);
    renderPage(s.api);
    await userEvent.click(await screen.findByRole('button', { name: /Ver detalhes/ }));
    await userEvent.click(await screen.findByRole('button', { name: 'Encerrar' }));
    const form = screen.getByRole('form', { name: 'Encerrar operação' });
    await userEvent.type(within(form).getByLabelText('Preço de saída'), '128100');
    await userEvent.click(within(form).getByRole('button', { name: 'Confirmar' }));
    await waitFor(() => expect(s.calls.some((c) => c.method === 'POST')).toBe(true));
    expect(s.calls.find((c) => c.method === 'POST')!.body).toEqual({
      exitPrice: '128100',
      exitReason: 'ALVO',
    });
  });
});
