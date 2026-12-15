/** Modelo de domínio compartilhado pela interface. Tempos em segundos Unix (UTC). */

export type Symbol = 'WIN' | 'WDO';
export type Timeframe = '1m' | '5m' | '15m' | '60m';
export const TIMEFRAMES: readonly Timeframe[] = ['1m', '5m', '15m', '60m'];
export const TIMEFRAME_MINUTES: Record<Timeframe, number> = {
  '1m': 1,
  '5m': 5,
  '15m': 15,
  '60m': 60,
};

export interface Instrument {
  symbol: Symbol;
  name: string;
  /** Contrato fictício da demonstração (ex.: WINFUT). */
  contract: string;
  tick: number;
  /** R$ por ponto, por contrato. */
  pointValue: number;
  decimals: number;
}

export interface Candle {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

/* ---------- Rastreabilidade de dados (seção 8) ---------- */
export type DataMode = 'SIMULATED' | 'DELAYED' | 'REALTIME';
export type DataQuality = 'DEMO' | 'VALIDATED' | 'UNVERIFIED';

export interface DataMeta {
  source: string;
  mode: DataMode;
  quality: DataQuality;
  /** ISO-8601 do último dado. */
  asOf: string;
}

export interface Enveloped<T> {
  data: T;
  meta: DataMeta;
}

/* ---------- Mercado ---------- */
export interface Quote {
  symbol: string;
  name: string;
  last: number;
  prevClose: number;
  high: number;
  low: number;
  volume: number | null;
  decimals: number;
  /** Instrumentos prioritários têm histórico de candles. */
  priority: boolean;
}

export interface MarketIndicator {
  id: string;
  label: string;
  value: number;
  changePct: number;
  decimals: number;
  suffix?: string;
}

export type RegimeKind = 'TENDENCIA' | 'LATERALIZACAO' | 'ALTA_VOLATILIDADE';

export interface MarketCondition {
  symbol: Symbol;
  regime: RegimeKind;
  efficiencyRatio: number | null;
  volatilityRatio: number | null;
  atr: number | null;
  atrPct: number | null;
  volumeVsAvg: number | null;
}

export interface NewsItem {
  id: string;
  title: string;
  summary: string;
  source: string;
  publishedAt: string;
  impact: 'ALTO' | 'MEDIO' | 'BAIXO';
  tags: string[];
}

export interface CalendarEvent {
  id: string;
  title: string;
  country: string;
  at: string;
  impact: 'ALTO' | 'MEDIO' | 'BAIXO';
  previous?: string;
  forecast?: string;
}

/* ---------- Sinais (seção 7) ---------- */
export type SignalStatus = 'WATCHING' | 'BUY' | 'SELL' | 'INVALIDATED' | 'EXPIRED';
export const SIGNAL_STATUSES: readonly SignalStatus[] = [
  'WATCHING',
  'BUY',
  'SELL',
  'INVALIDATED',
  'EXPIRED',
];
export type Direction = 'COMPRA' | 'VENDA' | 'NEUTRO';

export interface Signal {
  id: string;
  symbol: Symbol;
  direction: Direction;
  strategy: string;
  status: SignalStatus;
  /** ISO-8601 de emissão. */
  timestamp: string;
  referencePrice: number;
  stop: number;
  targets: number[];
  /** Relação risco/retorno até o primeiro alvo. */
  riskReward: number;
  confirmation: string[];
  invalidation: string[];
  /** Score quantitativo 0-100. NÃO é probabilidade de lucro. */
  score: number;
  calibration: 'NAO_CALIBRADO' | 'CALIBRADO';
  regime: RegimeKind;
  data: DataMeta;
  strategyVersion: string;
  modelVersion: string;
  /** Registro de mudanças de estado (histórico). */
  history: { at: string; status: SignalStatus; note: string }[];
}

export type DataProviderErrorKind = 'NETWORK' | 'UNAVAILABLE';

/* ---------- Estado dos dados / gate de sinais (backend) ---------- */
export interface GateReason {
  code: string;
  message: string;
}
export interface DataStatus {
  symbol: Symbol;
  stale: boolean;
  signalsAllowed: boolean;
  reasons: GateReason[];
  meta: DataMeta | null;
  ageSeconds: number | null;
  maxAgeSeconds: number;
}

/* ---------- Camada de IA (etapa 7): explicação somente leitura ---------- */
export type AnalysisStatus =
  | 'OK'
  | 'DESABILITADA'
  | 'TIMEOUT'
  | 'INDISPONIVEL'
  | 'LIMITE_DE_TAXA'
  | 'ERRO_DE_AUTENTICACAO'
  | 'RECUSADA'
  | 'RESPOSTA_INVALIDA'
  | 'REJEITADA_POLITICA'
  | 'CIRCUITO_ABERTO'
  | 'SALDO_INSUFICIENTE'
  | 'ORCAMENTO_ESGOTADO'
  | 'CUSTO_DESCONHECIDO'
  | 'ERRO';

export interface SignalExplanation {
  sufficiency: 'SUFICIENTE' | 'PARCIAL' | 'INSUFICIENTE';
  summary: string;
  context: string;
  trend: string;
  whyGenerated: string[];
  supportingFactors: string[];
  indicators: string[];
  risks: string[];
  invalidation: string[];
  facts: string[];
  interpretations: string[];
  missingInformation: string[];
}

export interface SignalAnalysis {
  id: number | null;
  signalId: string;
  status: AnalysisStatus;
  provider: 'anthropic' | 'openai';
  model: string;
  servedModel: string | null;
  promptVersion: string;
  requestedAt: string;
  dataAsOf: string | null;
  explanation: SignalExplanation | null;
  warnings: string[];
  error: string | null;
  usage: { inputTokens: number; outputTokens: number; costUsd: number | null };
  latencyMs: number;
  cached: boolean;
  disclaimer: string;
}
