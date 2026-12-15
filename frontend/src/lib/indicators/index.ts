/**
 * Indicadores técnicos — espelho de backend/app/quant/indicators.py.
 * Paridade garantida por teste contra shared/fixtures/indicators.golden.json.
 * Valores indefinidos são `null`.
 */
import type { Candle } from '@/domain/types';

export type Series = (number | null)[];
const BRT_OFFSET_S = 3 * 3600;

export function sma(values: number[], n: number): Series {
  const out: Series = new Array(values.length).fill(null);
  let s = 0;
  for (let i = 0; i < values.length; i++) {
    s += values[i]!;
    if (i >= n) s -= values[i - n]!;
    if (i >= n - 1) out[i] = s / n;
  }
  return out;
}

export function ema(values: number[], n: number): Series {
  const out: Series = new Array(values.length).fill(null);
  if (values.length < n) return out;
  const k = 2 / (n + 1);
  let prev = values.slice(0, n).reduce((a, b) => a + b, 0) / n;
  out[n - 1] = prev;
  for (let i = n; i < values.length; i++) {
    prev = values[i]! * k + prev * (1 - k);
    out[i] = prev;
  }
  return out;
}

function rsiValue(avgG: number, avgL: number): number {
  if (avgL === 0) return avgG > 0 ? 100 : 50;
  return 100 - 100 / (1 + avgG / avgL);
}

export function rsi(closes: number[], n = 14): Series {
  const out: Series = new Array(closes.length).fill(null);
  if (closes.length <= n) return out;
  let gain = 0;
  let loss = 0;
  for (let i = 1; i <= n; i++) {
    const d = closes[i]! - closes[i - 1]!;
    gain += Math.max(d, 0);
    loss += Math.max(-d, 0);
  }
  let avgG = gain / n;
  let avgL = loss / n;
  out[n] = rsiValue(avgG, avgL);
  for (let i = n + 1; i < closes.length; i++) {
    const d = closes[i]! - closes[i - 1]!;
    avgG = (avgG * (n - 1) + Math.max(d, 0)) / n;
    avgL = (avgL * (n - 1) + Math.max(-d, 0)) / n;
    out[i] = rsiValue(avgG, avgL);
  }
  return out;
}

export function macd(closes: number[], fast = 12, slow = 26, signal = 9) {
  const ef = ema(closes, fast);
  const es = ema(closes, slow);
  const line: Series = closes.map((_, i) => {
    const a = ef[i];
    const b = es[i];
    return a != null && b != null ? a - b : null;
  });
  const sig: Series = new Array(closes.length).fill(null);
  const hist: Series = new Array(closes.length).fill(null);
  const first = line.findIndex((v) => v !== null);
  if (first >= 0) {
    const defined = line.slice(first) as number[];
    const part = ema(defined, signal);
    part.forEach((s, j) => {
      const i = first + j;
      sig[i] = s;
      const m = line[i];
      if (s != null && m != null) hist[i] = m - s;
    });
  }
  return { line, signal: sig, hist };
}

/** VWAP com reinício a cada sessão (dia em BRT). */
export function vwap(candles: Candle[]): Series {
  const out: Series = [];
  let cumPV = 0;
  let cumV = 0;
  let day: number | null = null;
  for (const c of candles) {
    const d = Math.floor((c.time - BRT_OFFSET_S) / 86400);
    if (d !== day) {
      day = d;
      cumPV = 0;
      cumV = 0;
    }
    cumPV += ((c.high + c.low + c.close) / 3) * c.volume;
    cumV += c.volume;
    out.push(cumV > 0 ? cumPV / cumV : null);
  }
  return out;
}

export function atr(candles: Candle[], n = 14): Series {
  const out: Series = new Array(candles.length).fill(null);
  if (candles.length < n) return out;
  const trs = candles.map((c, i) => {
    if (i === 0) return c.high - c.low;
    const pc = candles[i - 1]!.close;
    return Math.max(c.high - c.low, Math.abs(c.high - pc), Math.abs(c.low - pc));
  });
  let prev = trs.slice(0, n).reduce((a, b) => a + b, 0) / n;
  out[n - 1] = prev;
  for (let i = n; i < candles.length; i++) {
    prev = (prev * (n - 1) + trs[i]!) / n;
    out[i] = prev;
  }
  return out;
}

export interface Level {
  price: number;
  touches: number;
  kind: 'support' | 'resistance';
}

export function supportResistance(
  candles: Candle[],
  wing = 3,
  tolerance = 0.0005,
  maxLevels = 6,
): Level[] {
  const pivots: number[] = [];
  for (let i = wing; i < candles.length - wing; i++) {
    const window = candles.slice(i - wing, i + wing + 1);
    const hi = candles[i]!.high;
    const lo = candles[i]!.low;
    if (hi === Math.max(...window.map((c) => c.high))) pivots.push(hi);
    if (lo === Math.min(...window.map((c) => c.low))) pivots.push(lo);
  }
  const clusters: number[][] = [];
  for (const p of pivots) {
    const hit = clusters.find((cl) => {
      const mean = cl.reduce((a, b) => a + b, 0) / cl.length;
      return Math.abs(p - mean) <= tolerance * mean;
    });
    if (hit) hit.push(p);
    else clusters.push([p]);
  }
  const last = candles.length ? candles[candles.length - 1]!.close : 0;
  const levels: Level[] = [...clusters]
    .sort((a, b) => b.length - a.length)
    .slice(0, maxLevels)
    .map((cl) => {
      const price = cl.reduce((a, b) => a + b, 0) / cl.length;
      return { price, touches: cl.length, kind: price < last ? 'support' : 'resistance' };
    });
  return levels.sort((a, b) => a.price - b.price);
}
