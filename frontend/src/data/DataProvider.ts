import type {
  CalendarEvent,
  DataStatus,
  Candle,
  Enveloped,
  Instrument,
  MarketCondition,
  MarketIndicator,
  NewsItem,
  Quote,
  Signal,
  Symbol,
  Timeframe,
} from '@/domain/types';

/**
 * Contrato único de dados. A UI depende apenas desta interface;
 * `MockProvider` (demonstração) e um futuro provedor B3 real a implementam.
 * Todo retorno carrega `meta` (origem, modo, qualidade e timestamp).
 */
export interface DataProvider {
  getInstruments(): Promise<Instrument[]>;
  getCandles(symbol: Symbol, timeframe: Timeframe): Promise<Enveloped<Candle[]>>;
  getQuotes(): Promise<Enveloped<Quote[]>>;
  getMarketIndicators(): Promise<Enveloped<MarketIndicator[]>>;
  getMarketConditions(): Promise<Enveloped<MarketCondition[]>>;
  getSignals(): Promise<Enveloped<Signal[]>>;
  getSignalHistory(): Promise<Enveloped<Signal[]>>;
  getNews(): Promise<Enveloped<NewsItem[]>>;
  getCalendar(): Promise<Enveloped<CalendarEvent[]>>;
  /** Frescor/validade dos dados e se o motor pode gerar sinais. */
  getDataStatus(): Promise<DataStatus[]>;
}
