const TZ = 'America/Sao_Paulo';

export const fmtNum = (n: number, decimals = 0) =>
  n.toLocaleString('pt-BR', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });

export const fmtSigned = (n: number, decimals = 2) => `${n > 0 ? '+' : ''}${fmtNum(n, decimals)}`;
export const fmtPct = (n: number, decimals = 2) => `${fmtSigned(n, decimals)}%`;

export function fmtCompact(n: number): string {
  return n.toLocaleString('pt-BR', { notation: 'compact', maximumFractionDigits: 1 });
}

export const fmtTime = (iso: string | number) =>
  new Date(typeof iso === 'number' ? iso * 1000 : iso).toLocaleTimeString('pt-BR', {
    hour: '2-digit',
    minute: '2-digit',
    timeZone: TZ,
  });

export const fmtDateTime = (iso: string | number) =>
  new Date(typeof iso === 'number' ? iso * 1000 : iso).toLocaleString('pt-BR', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    timeZone: TZ,
  });

export const REGIME_LABEL = {
  TENDENCIA: 'Tendência',
  LATERALIZACAO: 'Lateralização',
  ALTA_VOLATILIDADE: 'Alta volatilidade',
} as const;
