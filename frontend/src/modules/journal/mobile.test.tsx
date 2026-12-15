import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { JournalApi } from '@/data/api/JournalApi';
import type { Operation, Stats } from '@/domain/journal';
import { JournalApiProvider } from './context';
import { JournalPage } from './JournalPage';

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
  grossTotal: '0',
  costsTotal: '0',
  netTotal: '0',
  maxDrawdown: '0',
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
  disclaimer: 'aviso',
};
const mk = (
  id: string,
  symbol: 'WIN' | 'WDO',
  direction: 'COMPRA' | 'VENDA',
  over: Partial<Operation>,
): Operation => ({
  header: {
    publicId: id,
    symbol,
    direction,
    contracts: 3,
    plannedEntry: null,
    plannedStop: null,
    plannedTargets: [],
    signalId: null,
    divergesFromSignal: false,
    strategyLabel: null,
    setupNote: null,
    contract: {
      symbol,
      pointValue: '10',
      tick: '0.5',
      homologated: false,
      status: 'DEMONSTRACAO_NAO_HOMOLOGADA',
    },
    costs: { feePerContractPerSide: '0', spreadPoints: '0', slippageTicks: '0' },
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
  events: [],
  ...over,
});
const OPS = [
  mk('DIA-WDO-00002', 'WDO', 'VENDA', {
    state: 'ENCERRADA',
    allowedEvents: ['NOTA', 'CORRIGIDA'],
    inPnl: true,
    entryPrice: '5000.5',
    exitPrice: '5010',
    exitReason: 'STOP',
    result: {
      gross: '-285.00',
      fees: '3.00',
      executionCost: '60.00',
      costsTotal: '63.00',
      net: '-348.00',
      grossPoints: '-9.5',
      initialRisk: '285.00',
      rMultiple: '-1.22',
      calcVersion: '1',
    },
  }),
  mk('DIA-WIN-00001', 'WIN', 'COMPRA', {
    state: 'ABERTA',
    allowedEvents: ['ENCERRADA', 'CANCELADA', 'NOTA', 'CORRIGIDA'],
    entryPrice: '128000',
  }),
];

function mockNarrow(narrow: boolean) {
  window.matchMedia = ((q: string) => ({
    matches: narrow && q.includes('max-width: 767px'),
    media: q,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    onchange: null,
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
}

function render390() {
  const calls: string[] = [];
  const impl = vi.fn(async (input: RequestInfo | URL) => {
    const u = new URL(String(input), 'http://x');
    calls.push(u.pathname + u.search);
    const ok = (b: unknown) => new Response(JSON.stringify(b));
    if (u.pathname.endsWith('/stats'))
      return ok({ stats: STATS, breakdown: null, groupBy: null, filters: {}, mode: 'SIMULADO' });
    if (u.pathname.endsWith('/operations'))
      return ok({ data: OPS, total: 25, limit: 20, offset: 0 });
    const o = OPS.find((x) => u.pathname.endsWith(x.header.publicId));
    return ok(o ? { ...o, events: [] } : {});
  });
  render(
    <JournalApiProvider api={new JournalApi('', impl as unknown as typeof fetch)}>
      <MemoryRouter>
        <JournalPage />
      </MemoryRouter>
    </JournalApiProvider>,
  );
  return calls;
}

const original = window.matchMedia;
beforeEach(() => mockNarrow(true));
afterEach(() => {
  window.matchMedia = original;
});

describe('histórico em tela estreita (cartões)', () => {
  it('mostra cartões (sem tabela) com ativo, direção, estado e líquido visíveis', async () => {
    render390();
    await userEvent.click(await screen.findByRole('radio', { name: 'Histórico' }));
    const list = await screen.findByRole('list', { name: 'Histórico de operações do diário' });
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    const wdo = list.querySelector('[data-op-card="DIA-WDO-00002"]') as HTMLElement;
    expect(within(wdo).getByText('WDO')).toBeInTheDocument();
    expect(within(wdo).getByText('VENDA')).toBeInTheDocument();
    expect(within(wdo).getByText('ENCERRADA')).toBeInTheDocument();
    expect(within(wdo).getByText('R$ -348,00')).toBeInTheDocument(); // líquido (Decimal textual)
    expect(wdo).toHaveTextContent('Entrada 5.000,5 · Saída 5.010');
    expect(wdo).toHaveTextContent('Ações: Anotar · Corrigir'); // vem do allowedEvents
    const win = list.querySelector('[data-op-card="DIA-WIN-00001"]') as HTMLElement;
    expect(win).toHaveTextContent('Ações: Encerrar · Anular · Anotar · Corrigir'); // ABERTA: cancelar = anular
    expect(within(win).getByText('—')).toBeInTheDocument(); // sem líquido: sem valor inventado
  });

  it('mantém acesso aos detalhes, os filtros e a paginação', async () => {
    const calls = render390();
    await userEvent.click(await screen.findByRole('radio', { name: 'Histórico' }));
    await screen.findByRole('list', { name: 'Histórico de operações do diário' });
    const filters = screen.getByRole('form', { name: 'Filtros do histórico' });
    for (const l of [
      'Ativo',
      'Estado',
      'Direção',
      'Motivo de saída',
      'Estratégia',
      'De (data)',
      /Até/,
      'Ordem',
    ])
      expect(within(filters).getByLabelText(l)).toBeInTheDocument();
    await userEvent.selectOptions(within(filters).getByLabelText('Ativo'), 'WDO');
    await waitFor(() => expect(calls.some((c) => c.includes('symbol=WDO'))).toBe(true));
    expect(screen.getByText(/1–2 de 25/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Próxima' }));
    await waitFor(() => expect(calls.some((c) => c.includes('offset=20'))).toBe(true));
    await userEvent.click(
      screen.getAllByRole('button', { name: /Ver detalhes de DIA-WDO-00002/ })[0]!,
    );
    expect(await screen.findByText('Operação DIA-WDO-00002')).toBeInTheDocument();
  });

  it('em tela larga continua a tabela completa', async () => {
    mockNarrow(false);
    render390();
    await userEvent.click(await screen.findByRole('radio', { name: 'Histórico' }));
    expect(
      await screen.findByRole('table', { name: 'Histórico de operações do diário' }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole('list', { name: 'Histórico de operações do diário' }),
    ).not.toBeInTheDocument();
  });
});
