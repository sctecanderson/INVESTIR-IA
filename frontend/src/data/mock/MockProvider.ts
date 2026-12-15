import type {
  CalendarEvent,
  DataStatus,
  Candle,
  DataMeta,
  Enveloped,
  Instrument,
  MarketCondition,
  MarketIndicator,
  NewsItem,
  Quote,
  Signal,
  Symbol,
  Timeframe,
  SignalAnalysis,
} from '@/domain/types';
import { atr } from '@/lib/indicators';
import { classifyRegime } from '@/lib/indicators/regime';
import type { DataProvider } from '../DataProvider';
import { generateOneMinute, getMockCandles, SESSION_MINUTES } from './candles';
import { MOCK_CALENDAR, MOCK_CONTEXT_QUOTES, MOCK_INDICATORS, MOCK_NEWS } from './fixtures';
import { INSTRUMENTS } from './instruments';
import { buildMockSignals } from './signals';
import { mockAnalysis } from './analysis';

export const MOCK_SOURCE = 'Gerador simulado Dinho v1';

function metaFrom(candles: Candle[]): DataMeta {
  const last = candles[candles.length - 1];
  return {
    source: MOCK_SOURCE,
    mode: 'SIMULATED',
    quality: 'DEMO',
    asOf: new Date((last?.time ?? 0) * 1000).toISOString(),
  };
}

const wait = (ms: number) =>
  ms > 0 ? new Promise<void>((r) => setTimeout(r, ms)) : Promise.resolve();

/** Provedor de DEMONSTRAÇÃO. Nenhum dado aqui é real; `meta.mode` é sempre SIMULATED. */
export class MockProvider implements DataProvider {
  constructor(private readonly latencyMs = 0) {}

  private async env<T>(
    data: T,
    anchor: Candle[] = generateOneMinute('WIN'),
  ): Promise<Enveloped<T>> {
    await wait(this.latencyMs);
    return { data, meta: metaFrom(anchor) };
  }

  async getInstruments(): Promise<Instrument[]> {
    return Object.values(INSTRUMENTS);
  }

  async getCandles(symbol: Symbol, timeframe: Timeframe) {
    const candles = getMockCandles(symbol, timeframe);
    return this.env(candles, candles);
  }

  async getQuotes() {
    const quotes: Quote[] = (['WIN', 'WDO'] as const).map((symbol) => {
      const c = generateOneMinute(symbol);
      const lastDay = c.slice(-SESSION_MINUTES);
      const prev = c[c.length - SESSION_MINUTES - 1]!;
      return {
        symbol,
        name: INSTRUMENTS[symbol].name,
        last: lastDay[lastDay.length - 1]!.close,
        prevClose: prev.close,
        high: Math.max(...lastDay.map((x) => x.high)),
        low: Math.min(...lastDay.map((x) => x.low)),
        volume: lastDay.reduce((s, x) => s + x.volume, 0),
        decimals: INSTRUMENTS[symbol].decimals,
        priority: true,
      };
    });
    const ctx: Quote[] = MOCK_CONTEXT_QUOTES.map((q) => ({ ...q, priority: false }));
    return this.env([...quotes, ...ctx]);
  }

  async getMarketIndicators() {
    return this.env<MarketIndicator[]>(MOCK_INDICATORS);
  }

  async getMarketConditions() {
    const data: MarketCondition[] = (['WIN', 'WDO'] as const).map((symbol) => {
      const candles = getMockCandles(symbol, '5m');
      const r = classifyRegime(candles.slice(-200));
      const a = atr(candles, 14).at(-1) ?? null;
      const last = candles[candles.length - 1]!;
      const day = generateOneMinute(symbol);
      const sessionVol = day.slice(-SESSION_MINUTES).reduce((s, x) => s + x.volume, 0);
      const prior =
        day.slice(0, -SESSION_MINUTES).reduce((s, x) => s + x.volume, 0) /
        (day.length / SESSION_MINUTES - 1);
      return {
        symbol,
        regime: r.regime,
        efficiencyRatio: r.efficiencyRatio,
        volatilityRatio: r.volatilityRatio,
        atr: a,
        atrPct: a !== null ? (a / last.close) * 100 : null,
        volumeVsAvg: prior > 0 ? sessionVol / prior : null,
      };
    });
    return this.env(data);
  }

  private signals(): { active: Signal[]; history: Signal[] } {
    return buildMockSignals(metaFrom(generateOneMinute('WIN')));
  }
  async getSignals() {
    return this.env(this.signals().active);
  }
  async getSignalHistory() {
    return this.env(this.signals().history);
  }
  async getNews() {
    return this.env<NewsItem[]>(MOCK_NEWS);
  }
  private analyses = new Map<string, SignalAnalysis>();
  async getSignalAnalysis(signalId: string): Promise<SignalAnalysis | null> {
    return this.analyses.get(signalId) ?? null;
  }
  async requestSignalAnalysis(signalId: string): Promise<SignalAnalysis> {
    const a = mockAnalysis(signalId);
    this.analyses.set(signalId, a);
    return a;
  }
  async getDataStatus(): Promise<DataStatus[]> {
    return (['WIN', 'WDO'] as const).map((symbol) => ({
      symbol,
      stale: false,
      signalsAllowed: true,
      reasons: [],
      meta: metaFrom(generateOneMinute(symbol)),
      ageSeconds: 0,
      maxAgeSeconds: 180,
    }));
  }
  async getCalendar() {
    return this.env<CalendarEvent[]>(MOCK_CALENDAR);
  }
}
