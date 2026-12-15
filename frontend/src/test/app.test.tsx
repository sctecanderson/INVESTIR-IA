import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { App } from '@/app/App';
import { DataProviderContext } from '@/data';
import type { DataProvider } from '@/data/DataProvider';
import { MockProvider } from '@/data/mock/MockProvider';
import { NAV } from '@/components/layout/nav';

function renderApp(path = '/', provider: DataProvider = new MockProvider()) {
  return render(
    <DataProviderContext provider={provider}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </DataProviderContext>,
  );
}

describe('navegação', () => {
  it('lista os 9 módulos na sidebar', () => {
    renderApp();
    const nav = screen.getByRole('navigation', { name: 'Módulos' });
    expect(within(nav).getAllByRole('link')).toHaveLength(9);
  });

  it.each(NAV)('abre o módulo $label', async ({ to, label }) => {
    renderApp(to);
    expect(await screen.findByRole('heading', { level: 1 })).toBeInTheDocument();
    expect(screen.getAllByRole('note')[0]).toHaveTextContent(
      to === '/diario' ? /REGISTRO MANUAL E SIMULADO/ : /DADOS FICTÍCIOS/,
    );
    const nav = screen.getByRole('navigation', { name: 'Módulos' });
    expect(within(nav).getByRole('link', { name: label })).toHaveAttribute('aria-current', 'page');
  });

  it('navega clicando na sidebar', async () => {
    renderApp();
    await userEvent.click(
      within(screen.getByRole('navigation', { name: 'Módulos' })).getByRole('link', {
        name: 'Radar IA',
      }),
    );
    expect(await screen.findByRole('heading', { level: 1, name: 'Radar IA' })).toBeInTheDocument();
  });
});

describe('dados fictícios identificados', () => {
  it('Overview mostra selo SIMULADO nos widgets', async () => {
    renderApp('/');
    await waitFor(() =>
      expect(screen.getAllByText(/^SIMULADO ·/).length).toBeGreaterThanOrEqual(4),
    );
  });
});

describe('Market Watch', () => {
  it('lista WIN e WDO e filtra por busca', async () => {
    renderApp('/mercado');
    expect((await screen.findAllByText('WIN')).length).toBeGreaterThan(0);
    await userEvent.type(screen.getByLabelText('Buscar ativo'), 'petro');
    await waitFor(() => expect(screen.queryAllByText('WIN')).toHaveLength(0));
    expect(screen.getAllByText('PETR4').length).toBeGreaterThan(0);
  });

  it('mostra estado vazio sem resultados', async () => {
    renderApp('/mercado');
    await screen.findAllByText('WIN');
    await userEvent.type(screen.getByLabelText('Buscar ativo'), 'zzzz');
    expect(await screen.findByText('Nenhum ativo encontrado')).toBeInTheDocument();
  });
});

describe('Gráficos', () => {
  it('permite trocar ativo, timeframe e indicadores', async () => {
    renderApp('/graficos');
    await userEvent.click(screen.getByRole('radio', { name: 'WDO' }));
    await userEvent.click(screen.getByRole('radio', { name: '15m' }));
    expect(await screen.findByRole('img', { name: /WDO 15m/ })).toBeInTheDocument();
    const rsi = screen.getByRole('button', { name: 'RSI' });
    expect(rsi).toHaveAttribute('aria-pressed', 'true');
    await userEvent.click(rsi);
    expect(rsi).toHaveAttribute('aria-pressed', 'false');
  });
});

describe('Radar IA', () => {
  it('mostra sinais ativos sem apresentar score como probabilidade', async () => {
    renderApp('/radar');
    const cards = await screen.findAllByRole('article');
    expect(cards.length).toBeGreaterThanOrEqual(3);
    for (const c of cards) {
      expect(c).toHaveTextContent(/Score quantitativo/);
      expect(c).toHaveTextContent(/não é probabilidade/i);
      expect(c.textContent).not.toMatch(/\d\s?%/); // nenhum percentual no card
    }
  });

  it('filtra por instrumento e por estado', async () => {
    renderApp('/radar');
    await screen.findAllByRole('article');
    await userEvent.click(screen.getByRole('radio', { name: 'WDO' }));
    await waitFor(() =>
      screen.getAllByRole('article').forEach((a) => expect(a).toHaveTextContent('WDO')),
    );
    await userEvent.click(screen.getByRole('radio', { name: 'BUY' }));
    expect(await screen.findByText('Nenhum sinal para estes filtros')).toBeInTheDocument();
  });

  it('consulta o histórico com versões de estratégia e modelo', async () => {
    renderApp('/radar');
    await userEvent.click(screen.getByRole('radio', { name: 'Histórico' }));
    const table = await screen.findByRole('table', { hidden: true });
    expect(within(table).getAllByRole('row', { hidden: true }).length).toBeGreaterThan(8);
    expect(table).toHaveTextContent(/est\. v\d+\.\d+\.\d+/);
    expect(table).toHaveTextContent(/quant-score/);
    expect(table).toHaveTextContent('INVALIDATED');
    expect(table).toHaveTextContent('EXPIRED');
  });
});

describe('estados de erro', () => {
  it('mostra erro e permite tentar de novo', async () => {
    const base = new MockProvider();
    let fail = true;
    const provider: DataProvider = Object.assign(Object.create(base) as DataProvider, {
      getQuotes: vi.fn(async () => {
        if (fail) throw new Error('Falha simulada');
        return base.getQuotes();
      }),
    });
    renderApp('/mercado', provider);
    expect(await screen.findByRole('alert')).toHaveTextContent('Falha simulada');
    fail = false;
    await userEvent.click(screen.getByRole('button', { name: /Tentar novamente/ }));
    expect((await screen.findAllByText('WIN')).length).toBeGreaterThan(0);
  });

  it('mostra carregando antes dos dados', () => {
    renderApp('/mercado', new MockProvider(50));
    expect(screen.getByRole('status')).toBeInTheDocument();
  });
});
