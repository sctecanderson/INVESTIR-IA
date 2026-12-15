import type { Candle, RegimeKind } from '@/domain/types';
import { atr } from './index';

export interface RegimeResult {
  regime: RegimeKind;
  efficiencyRatio: number | null;
  volatilityRatio: number | null;
}

/** Espelho de backend/app/quant/regime.py (prioridade: alta volatilidade > tendência > lateral). */
export function classifyRegime(
  candles: Candle[],
  { erN = 20, atrN = 14, baseN = 100, erTrend = 0.3, volHigh = 1.5 } = {},
): RegimeResult {
  let er: number | null = null;
  if (candles.length > erN) {
    const w = candles.slice(-(erN + 1)).map((c) => c.close);
    let path = 0;
    for (let i = 1; i < w.length; i++) path += Math.abs(w[i]! - w[i - 1]!);
    er = path > 0 ? Math.abs(w[w.length - 1]! - w[0]!) / path : 0;
  }
  let vr: number | null = null;
  const series = atr(candles, atrN).filter((v): v is number => v !== null);
  if (series.length) {
    const base = series.slice(-baseN);
    const mean = base.reduce((a, b) => a + b, 0) / base.length;
    vr = mean > 0 ? series[series.length - 1]! / mean : null;
  }
  let regime: RegimeKind = 'LATERALIZACAO';
  if (vr !== null && vr >= volHigh) regime = 'ALTA_VOLATILIDADE';
  else if (er !== null && er >= erTrend) regime = 'TENDENCIA';
  return { regime, efficiencyRatio: er, volatilityRatio: vr };
}
