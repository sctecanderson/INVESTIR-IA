import { describe, expect, it, vi } from 'vitest';
import { MockProvider } from '../mock/MockProvider';
import { ApiError, ApiProvider } from './ApiProvider';

const json = (body: unknown, status = 200) =>
  Promise.resolve(
    new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }),
  );

function make(impl: (url: string) => Promise<Response>) {
  const fetchImpl = vi.fn((url: RequestInfo | URL) => impl(String(url)));
  return {
    api: new ApiProvider(
      'http://api.test',
      new MockProvider(),
      fetchImpl as unknown as typeof fetch,
    ),
    fetchImpl,
  };
}

describe('ApiProvider', () => {
  it('pede candles com símbolo, timeframe e limite', async () => {
    const env = {
      data: [],
      meta: { source: 's', mode: 'SIMULATED', quality: 'DEMO', asOf: '2026-12-07T12:20:00Z' },
    };
    const { api, fetchImpl } = make(() => json(env));
    expect(await api.getCandles('WDO', '15m')).toEqual(env);
    expect(fetchImpl.mock.calls[0]![0]).toBe(
      'http://api.test/api/v1/candles?symbol=WDO&timeframe=15m&limit=2000',
    );
  });

  it('usa os endpoints de sinais e status de dados', async () => {
    const urls: string[] = [];
    const { api } = make((u) => {
      urls.push(u);
      return json(
        u.includes('/data/status') ? { data: [], clock: 'x' } : { data: [], meta: {}, total: 0 },
      );
    });
    await api.getSignals();
    await api.getSignalHistory();
    await api.getDataStatus();
    expect(urls.map((u) => u.replace('http://api.test/api/v1', ''))).toEqual([
      '/signals',
      '/signals/history?limit=200',
      '/data/status',
    ]);
  });

  it('converte falha de rede e HTTP não-OK em ApiError legível', async () => {
    const down = make(() => Promise.reject(new TypeError('fetch failed')));
    await expect(down.api.getSignals()).rejects.toThrow(/Backend indisponível/);
    const bad = make(() => json({ detail: 'x' }, 503));
    await expect(bad.api.getSignals()).rejects.toMatchObject({ name: 'ApiError', status: 503 });
    expect(new ApiError('m', 500).status).toBe(500);
  });

  it('cotações: WIN/WDO do backend + ativos de contexto do fallback simulado', async () => {
    const q = (symbol: string) => ({
      symbol,
      name: symbol,
      last: 1,
      prevClose: 1,
      high: 1,
      low: 1,
      volume: 1,
      decimals: 0,
      priority: true,
    });
    const { api } = make(() =>
      json({
        data: [q('WIN'), q('WDO')],
        meta: { source: 's', mode: 'SIMULATED', quality: 'DEMO', asOf: 'x' },
      }),
    );
    const { data } = await api.getQuotes();
    expect(data.map((d) => d.symbol)).toEqual(['WIN', 'WDO', 'IBOV', 'PETR4', 'VALE3', 'ITUB4']);
  });

  it('indicadores, notícias e calendário seguem simulados (fallback)', async () => {
    const { api, fetchImpl } = make(() => json({}));
    expect((await api.getNews()).meta.mode).toBe('SIMULATED');
    expect((await api.getCalendar()).data.length).toBeGreaterThan(0);
    expect((await api.getMarketIndicators()).data.length).toBeGreaterThan(0);
    expect(fetchImpl).not.toHaveBeenCalled();
  });
});
