import type { JournalState } from '@/domain/journal';

export const STATE_TONE: Record<
  JournalState,
  'neutral' | 'success' | 'danger' | 'primary' | 'ai' | 'warn'
> = {
  PLANEJADA: 'neutral',
  ABERTA: 'primary',
  ENCERRADA: 'success',
  CANCELADA: 'neutral',
  ANULADA: 'warn',
};

export const EVENT_LABEL: Record<string, string> = {
  REGISTRADA: 'Registrada',
  ABERTA: 'Aberta',
  ENCERRADA: 'Encerrada',
  CANCELADA: 'Cancelada / anulada',
  CORRIGIDA: 'Correção',
  NOTA: 'Nota',
};

export const WARNING_LABEL: Record<string, string> = {
  STOP_COM_RESULTADO_POSITIVO: 'Saída por STOP com resultado positivo — confira os preços.',
  ALVO_COM_RESULTADO_NEGATIVO: 'Saída por ALVO com resultado negativo — confira os preços.',
  DIVERGE_DO_SINAL: 'A direção diverge do sinal de referência.',
};

export const PAYLOAD_LABEL: Record<string, string> = {
  entryPrice: 'Preço de entrada',
  exitPrice: 'Preço de saída',
  exitReason: 'Motivo de saída',
  text: 'Texto',
};

export const GROUP_LABEL = {
  symbol: 'Ativo',
  direction: 'Direção',
  exitReason: 'Motivo de saída',
  strategy: 'Estratégia',
} as const;

/** Data `YYYY-MM-DD` (fuso de São Paulo, UTC-3 sem horário de verão) → instante ISO com fuso. */
export const dayStart = (d: string) => (d ? `${d}T00:00:00-03:00` : undefined);
/** Fim exclusivo: início do dia seguinte. */
export function dayEndExclusive(d: string) {
  if (!d) return undefined;
  const next = new Date(`${d}T00:00:00Z`);
  next.setUTCDate(next.getUTCDate() + 1);
  return `${next.toISOString().slice(0, 10)}T00:00:00-03:00`;
}
