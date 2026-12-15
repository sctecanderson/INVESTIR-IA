/**
 * Tipos do Diário de Operações (espelham o contrato da API `/api/v1/journal`).
 * Valores monetários e preços são SEMPRE texto Decimal — nunca `number` (sem perda de precisão).
 */
export type Dec = string;

export type JournalSymbol = 'WIN' | 'WDO';
export type JournalDirection = 'COMPRA' | 'VENDA';
export type JournalState = 'PLANEJADA' | 'ABERTA' | 'ENCERRADA' | 'CANCELADA' | 'ANULADA';
export type ExitReason = 'ALVO' | 'STOP' | 'MANUAL' | 'EXPIRACAO';
export type JournalEventType = string;

export const JOURNAL_STATES: JournalState[] = [
  'PLANEJADA',
  'ABERTA',
  'ENCERRADA',
  'CANCELADA',
  'ANULADA',
];
export const EXIT_REASONS: ExitReason[] = ['ALVO', 'STOP', 'MANUAL', 'EXPIRACAO'];

export interface JournalHeader {
  publicId: string;
  symbol: JournalSymbol;
  direction: JournalDirection;
  contracts: number;
  plannedEntry: Dec | null;
  plannedStop: Dec | null;
  plannedTargets: Dec[];
  signalId: string | null;
  divergesFromSignal: boolean;
  strategyLabel: string | null;
  setupNote: string | null;
  contract: {
    symbol: string;
    pointValue: Dec;
    tick: Dec;
    homologated: boolean;
    status: string;
  };
  costs: { feePerContractPerSide: Dec; spreadPoints: Dec; slippageTicks: Dec };
  mode: 'SIMULADO';
}

export interface JournalResult {
  gross: Dec;
  fees: Dec;
  executionCost: Dec;
  costsTotal: Dec;
  net: Dec;
  grossPoints: Dec;
  initialRisk: Dec | null;
  rMultiple: Dec | null;
  calcVersion: string;
}

export interface JournalEvent {
  id: number;
  type: JournalEventType;
  occurredAt: string;
  recordedAt: string;
  payload: Record<string, unknown>;
  corrects: number | null;
  reason: string | null;
}

export interface Operation {
  header: JournalHeader;
  state: JournalState;
  allowedEvents: string[];
  entryPrice: Dec | null;
  entryAt: string | null;
  exitPrice: Dec | null;
  exitAt: string | null;
  exitReason: ExitReason | null;
  result: JournalResult | null;
  warnings: string[];
  corrections: number;
  notes: string[];
  closeReason: string | null;
  inPnl: boolean;
  registeredAt: string;
  lastEventAt: string;
  events: JournalEvent[] | null;
}

export interface OperationList {
  data: Operation[];
  total: number;
  limit: number;
  offset: number;
}

export interface WriteResult {
  operation: Operation;
  event: JournalEvent;
  replayed: boolean;
}

export interface Distribution {
  min: Dec;
  p25: Dec;
  median: Dec;
  p75: Dec;
  max: Dec;
}

export interface Stats {
  n: number;
  wins: number;
  losses: number;
  breakeven: number;
  hitRate: Dec | null;
  avgWin: Dec | null;
  avgLoss: Dec | null;
  payoff: Dec | null;
  expectancy: Dec | null;
  profitFactor: Dec | null;
  grossTotal: Dec;
  costsTotal: Dec;
  netTotal: Dec;
  maxDrawdown: Dec;
  maxConsecutiveLosses: number;
  avgR: Dec | null;
  rCount: number;
  distribution: Distribution | null;
  smallSample: boolean;
  minSample: number;
  open: number;
  planned: number;
  cancelled: number;
  annulled: number;
  corrected: number;
  disclaimer: string;
}

export type GroupBy = 'symbol' | 'direction' | 'exitReason' | 'strategy';

export interface StatsResponse {
  stats: Stats;
  breakdown: Record<string, Stats> | null;
  groupBy: GroupBy | null;
  filters: Record<string, unknown>;
  mode: string;
}

export interface DigestDay {
  date: string;
  n: number;
  net: Dec;
}
export interface DigestPattern {
  code: string;
  text: string;
  detail: string | null;
}
export interface Digest {
  week: string;
  start: string;
  end: string;
  stats: Stats;
  previousStats: Stats;
  netDelta: Dec;
  daily: DigestDay[];
  bestTrade: { id: string; net: Dec } | null;
  worstTrade: { id: string; net: Dec } | null;
  openAtWeekEnd: number;
  annulledInWeek: number;
  cancelledInWeek: number;
  correctionsInWeek: number;
  patterns: DigestPattern[];
  patternsSuppressed: boolean;
  summaryLines: string[];
  disclaimer: string;
  mode: string;
}

export interface OperationFilters {
  symbol?: JournalSymbol | '';
  state?: JournalState | '';
  direction?: JournalDirection | '';
  exitReason?: ExitReason | '';
  strategy?: string;
  start?: string;
  end?: string;
  limit?: number;
  offset?: number;
  sort?: 'recent' | 'oldest';
}

export interface CreateBody {
  symbol: JournalSymbol;
  direction: JournalDirection;
  contracts: number;
  plannedEntry?: Dec;
  plannedStop?: Dec;
  plannedTargets?: Dec[];
  signalId?: string;
  strategyLabel?: string;
  setupNote?: string;
}
export interface OpenBody {
  entryPrice: Dec;
  /** Instante real (ISO com fuso). Omitido = relógio do servidor. */
  occurredAt?: string;
}
export interface CloseBody {
  exitPrice: Dec;
  exitReason: ExitReason;
  occurredAt?: string;
}
export interface CancelBody {
  reason: string;
}
export interface CorrectionBody {
  eventId: number;
  reason: string;
  entryPrice?: Dec;
  exitPrice?: Dec;
  exitReason?: ExitReason;
}
export interface NoteBody {
  text: string;
}
