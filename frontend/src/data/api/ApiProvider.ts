import type {
  CalendarEvent,
  Candle,
  DataStatus,
  Enveloped,
  Instrument,
  MarketCondition,
  MarketIndicator,
  NewsItem,
  Quote,
  Signal,
  SignalAnalysis,
  Symbol,
  Timeframe,
} from '@/domain/types';
import type { DataProvider } from '../DataProvider';

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status?: number,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

type Fetch = typeof fetch;

/**
 * Provedor que consome o backend FastAPI. Indicadores globais, notícias e calendário ainda não
 * existem no backend (etapa 8): delegam ao `fallback` (que também é simulado e se declara como tal).
 */
export class ApiProvider implements DataProvider {
  constructor(
    private readonly baseUrl: string,
    private readonly fallback: DataProvider,
    private readonly fetchImpl: Fetch = (...a) => fetch(...a),
  ) {}

  private async get<T>(
    path: string,
    params?: Record<string, string | number | undefined>,
  ): Promise<T> {
    const q = new URLSearchParams();
    Object.entries(params ?? {}).forEach(([k, v]) => v !== undefined && q.set(k, String(v)));
    const qs = q.toString();
    const url = `${this.baseUrl}/api/v1${path}${qs ? `?${qs}` : ''}`;
    let res: Response;
    try {
      res = await this.fetchImpl(url, { headers: { Accept: 'application/json' } });
    } catch {
      throw new ApiError('Backend indisponível. Verifique se a API está em execução.');
    }
    if (!res.ok) throw new ApiError(`Falha na API (${res.status}) em ${path}`, res.status);
    return (await res.json()) as T;
  }

  private async post<T>(path: string, body: unknown): Promise<T> {
    let res: Response;
    try {
      res = await this.fetchImpl(`${this.baseUrl}/api/v1${path}`, {
        method: 'POST',
        headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
    } catch {
      throw new ApiError('Backend indisponível. Verifique se a API está em execução.');
    }
    if (res.status === 429)
      throw new ApiError('Limite de análises por minuto atingido. Aguarde um instante.', 429);
    if (!res.ok) throw new ApiError(`Falha na API (${res.status}) em ${path}`, res.status);
    return (await res.json()) as T;
  }

  getInstruments() {
    return this.get<Instrument[]>('/instruments');
  }
  getCandles(symbol: Symbol, timeframe: Timeframe) {
    return this.get<Enveloped<Candle[]>>('/candles', { symbol, timeframe, limit: 2000 });
  }
  async getQuotes() {
    const env = await this.get<Enveloped<Quote[]>>('/quotes');
    const ctx = (await this.fallback.getQuotes()).data.filter((q) => !q.priority);
    return { ...env, data: [...env.data, ...ctx] };
  }
  getMarketConditions() {
    return this.get<Enveloped<MarketCondition[]>>('/market/conditions');
  }
  getSignals() {
    return this.get<Enveloped<Signal[]> & { total: number }>('/signals');
  }
  getSignalHistory() {
    return this.get<Enveloped<Signal[]> & { total: number }>('/signals/history', { limit: 200 });
  }
  getSignalAnalysis(signalId: string) {
    return this.get<SignalAnalysis | null>(`/signals/${encodeURIComponent(signalId)}/analysis`);
  }
  requestSignalAnalysis(signalId: string, refresh = false) {
    return this.post<SignalAnalysis>(`/signals/${encodeURIComponent(signalId)}/analysis`, {
      refresh,
    });
  }
  async getDataStatus(): Promise<DataStatus[]> {
    return (await this.get<{ data: DataStatus[] }>('/data/status')).data;
  }
  getMarketIndicators(): Promise<Enveloped<MarketIndicator[]>> {
    return this.fallback.getMarketIndicators();
  }
  getNews(): Promise<Enveloped<NewsItem[]>> {
    return this.fallback.getNews();
  }
  getCalendar(): Promise<Enveloped<CalendarEvent[]>> {
    return this.fallback.getCalendar();
  }
}
