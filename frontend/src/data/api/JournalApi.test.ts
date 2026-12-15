import { describe, expect, it, vi } from 'vitest';
import { JournalApi, JournalApiError } from './JournalApi';

const json = (body: unknown, status = 200) =>
  Promise.resolve(
    new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }),
  );

function make(impl: (url: string, init?: RequestInit) => Promise<Response>) {
  const fetchImpl = vi.fn((u: RequestInfo | URL, i?: RequestInit) => impl(String(u), i));
  return {
    api: new JournalApi('http://api.test', fetchImpl as unknown as typeof fetch),
    fetchImpl,
  };
}
const call = (f: ReturnType<typeof make>['fetchImpl'], n = 0) =>
  [String(f.mock.calls[n]![0]), f.mock.calls[n]![1] as RequestInit] as const;

describe('JournalApi', () => {
  it('lista com filtros, omitindo vazios', async () => {
    const { api, fetchImpl } = make(() => json({ data: [], total: 0, limit: 20, offset: 0 }));
    await api.listOperations({
      symbol: 'WIN',
      state: '',
      strategy: '',
      start: '2026-12-01T00:00:00-03:00',
      limit: 20,
      offset: 0,
      sort: 'recent',
    });
    const [url, init] = call(fetchImpl);
    expect(url).toBe(
      'http://api.test/api/v1/journal/operations?symbol=WIN&start=2026-12-01T00%3A00%3A00-03%3A00&limit=20&offset=0&sort=recent',
    );
    expect(init.method).toBe('GET');
    expect(init.body).toBeUndefined();
  });

  it('envia preços como TEXTO no corpo e a Idempotency-Key', async () => {
    const { api, fetchImpl } = make(() => json({ operation: {}, event: {}, replayed: false }, 201));
    await api.open('DIA-WIN-00001', { entryPrice: '128000.5000' }, 'chave-1');
    const [url, init] = call(fetchImpl);
    expect(url).toBe('http://api.test/api/v1/journal/operations/DIA-WIN-00001/open');
    expect(init.method).toBe('POST');
    expect((init.headers as Record<string, string>)['Idempotency-Key']).toBe('chave-1');
    expect(init.body).toBe('{"entryPrice":"128000.5000"}');
  });

  it('não expõe edição nem exclusão e só usa GET/POST', async () => {
    const { api, fetchImpl } = make(() => json({}));
    expect(Object.getOwnPropertyNames(JournalApi.prototype).join()).not.toMatch(
      /update|delete|remove|edit|patch|put/i,
    );
    await api.stats({ groupBy: 'symbol' });
    await api.weeklyDigest('2026-W50');
    await api.getOperation('DIA-WDO-00002');
    await api.create({ symbol: 'WDO', direction: 'VENDA', contracts: 1 });
    await api.cancel('DIA-WDO-00002', { reason: 'x' });
    await api.close('DIA-WDO-00002', { exitPrice: '1', exitReason: 'STOP' });
    await api.correct('DIA-WDO-00002', { eventId: 2, reason: 'x', entryPrice: '1' });
    await api.note('DIA-WDO-00002', { text: 'x' });
    const methods = fetchImpl.mock.calls.map((c) => (c[1] as RequestInit).method);
    expect(new Set(methods)).toEqual(new Set(['GET', 'POST']));
  });

  it('mapeia o envelope de erro da API (código, mensagem, detalhes)', async () => {
    const { api } = make(() =>
      json(
        {
          error: {
            code: 'VALIDATION_ERROR',
            message: 'Dados inválidos.',
            details: [{ field: 'entryPrice', message: 'máx. 4 casas' }],
          },
        },
        422,
      ),
    );
    const e = await api.open('DIA-WIN-00001', { entryPrice: '1' }).catch((x: unknown) => x);
    expect(e).toBeInstanceOf(JournalApiError);
    expect(e).toMatchObject({
      status: 422,
      code: 'VALIDATION_ERROR',
      message: 'Dados inválidos.',
      details: [{ field: 'entryPrice', message: 'máx. 4 casas' }],
    });
  });

  it('409 de transição e corpo não-JSON ganham erro tipado', async () => {
    const a = make(() =>
      json({ error: { code: 'INVALID_TRANSITION', message: 'Transição inválida.' } }, 409),
    ).api;
    await expect(a.cancel('DIA-WIN-00001', { reason: 'x' })).rejects.toMatchObject({
      status: 409,
      code: 'INVALID_TRANSITION',
    });
    const b = make(() => Promise.resolve(new Response('<html>', { status: 502 }))).api;
    await expect(b.stats()).rejects.toMatchObject({ status: 502, code: 'HTTP_ERROR' });
  });

  it('falha de rede vira JournalApiError NETWORK', async () => {
    const { api } = make(() => Promise.reject(new TypeError('failed')));
    await expect(api.stats()).rejects.toMatchObject({ code: 'NETWORK', status: undefined });
  });
});
