import type { Candle, Symbol, Timeframe } from '@/domain/types';
import { TIMEFRAME_MINUTES } from '@/domain/types';
import { mulberry32 } from './prng';

export const SESSIONS = 20;
export const SESSION_MINUTES = 540; // 09:00–17:59 BRT (dados fictícios)
/** Última sessão simulada: 11/12/2026 (sexta). Âncora fixa mantém os dados reproduzíveis. */
const LAST_SESSION_UTC_MIDNIGHT = Date.UTC(2026, 11, 11) / 1000;

interface Params {
  start: number;
  tick: number;
  vol: number; // desvio por barra de 1m, em pontos
  baseVolume: number;
  seed: number;
}

const PARAMS: Record<Symbol, Params> = {
  WIN: { start: 128000, tick: 5, vol: 38, baseVolume: 1800, seed: 20261211 },
  WDO: { start: 5815, tick: 0.5, vol: 1.1, baseVolume: 900, seed: 77001211 },
};

const cache = new Map<Symbol, Candle[]>();

function sessionDays(): number[] {
  const days: number[] = [];
  let d = LAST_SESSION_UTC_MIDNIGHT;
  while (days.length < SESSIONS) {
    const dow = new Date(d * 1000).getUTCDay();
    if (dow !== 0 && dow !== 6) days.unshift(d);
    d -= 86400;
  }
  return days;
}

function roundTick(v: number, tick: number): number {
  return Math.round(v / tick) * tick;
}

/** Candles de 1 minuto sintéticos: passeio aleatório com regimes de drift e volatilidade. */
export function generateOneMinute(symbol: Symbol): Candle[] {
  const hit = cache.get(symbol);
  if (hit) return hit;
  const p = PARAMS[symbol];
  const rnd = mulberry32(p.seed);
  const gauss = () => {
    const u = Math.max(rnd(), 1e-9);
    return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * rnd());
  };
  const out: Candle[] = [];
  let price = p.start;
  for (const day of sessionDays()) {
    const open0 = 12 * 3600; // 09:00 BRT = 12:00 UTC
    price = roundTick(price + gauss() * p.vol * 6, p.tick); // gap de abertura
    let drift = 0;
    let volMul = 1;
    for (let i = 0; i < SESSION_MINUTES; i++) {
      if (i % 45 === 0) {
        drift = gauss() * p.vol * 0.12;
        volMul = 0.7 + rnd() * 1.1;
      }
      const o = price;
      const c = roundTick(o + drift + gauss() * p.vol * volMul, p.tick);
      const wick = () => roundTick(rnd() * p.vol * 0.9 * volMul, p.tick);
      const h = Math.max(o, c) + wick();
      const l = Math.min(o, c) - wick();
      const edge = i < 30 || i > SESSION_MINUTES - 40 ? 1.8 : 1; // abertura/fechamento mais líquidos
      const v = Math.round(p.baseVolume * edge * (0.5 + rnd()) * volMul);
      out.push({ time: day + open0 + i * 60, open: o, high: h, low: l, close: c, volume: v });
      price = c;
    }
  }
  cache.set(symbol, out);
  return out;
}

export function aggregate(candles: Candle[], timeframe: Timeframe): Candle[] {
  const step = TIMEFRAME_MINUTES[timeframe] * 60;
  if (step === 60) return candles;
  const out: Candle[] = [];
  for (const c of candles) {
    const bucket = Math.floor(c.time / step) * step;
    const last = out[out.length - 1];
    if (last && last.time === bucket) {
      last.high = Math.max(last.high, c.high);
      last.low = Math.min(last.low, c.low);
      last.close = c.close;
      last.volume += c.volume;
    } else {
      out.push({ ...c, time: bucket });
    }
  }
  return out;
}

export function getMockCandles(symbol: Symbol, timeframe: Timeframe): Candle[] {
  return aggregate(
    generateOneMinute(symbol).map((c) => ({ ...c })),
    timeframe,
  );
}
