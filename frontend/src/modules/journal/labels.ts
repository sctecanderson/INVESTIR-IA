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

/**
 * Valor de `<input type="datetime-local">` (horário de Brasília, UTC-3 fixo, sem horário de verão)
 * → ISO com fuso explícito, no formato exigido pela API. `null` se malformado ou inexistente
 * (ex.: 31/02). Regras de negócio (ordem dos eventos, futuro) continuam sendo da API.
 */
export function localToOffsetIso(v: string): string | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?$/.exec(v.trim());
  if (!m) return null;
  const y = Number(m[1]);
  const mo = Number(m[2]);
  const d = Number(m[3]);
  const h = Number(m[4]);
  const mi = Number(m[5]);
  const se = Number(m[6] ?? '0');
  const t = new Date(Date.UTC(y, mo - 1, d, h, mi, se));
  const ok =
    t.getUTCFullYear() === y &&
    t.getUTCMonth() === mo - 1 &&
    t.getUTCDate() === d &&
    t.getUTCHours() === h &&
    t.getUTCMinutes() === mi &&
    t.getUTCSeconds() === se;
  if (!ok) return null;
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${y}-${pad(mo)}-${pad(d)}T${pad(h)}:${pad(mi)}:${pad(se)}-03:00`;
}

/** Rótulos curtos das ações que a API permite (`allowedEvents`) para o estado atual. */
export function actionLabels(state: string, allowed: string[]): string[] {
  const out: string[] = [];
  for (const e of allowed) {
    if (e === 'ABERTA') out.push('Abrir');
    else if (e === 'ENCERRADA') out.push('Encerrar');
    else if (e === 'CANCELADA') out.push(state === 'ABERTA' ? 'Anular' : 'Cancelar');
    else if (e === 'NOTA') out.push('Anotar');
    else if (e === 'CORRIGIDA') out.push('Corrigir');
  }
  return out;
}
