import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import type { Candle } from '@/domain/types';
import { atr, ema, macd, rsi, sma, supportResistance, vwap, type Series } from './index';
import { classifyRegime } from './regime';

const dir = resolve(process.cwd(), '../shared/fixtures') + '/';
const candles: Candle[] = JSON.parse(readFileSync(dir + 'candles.json', 'utf8'));
const golden = JSON.parse(readFileSync(dir + 'indicators.golden.json', 'utf8'));
const closes = candles.map((c) => c.close);

function expectSeries(actual: Series, expected: Series) {
  expect(actual).toHaveLength(expected.length);
  actual.forEach((v, i) => {
    const e = expected[i];
    if (e === null || e === undefined) expect(v, `idx ${i}`).toBeNull();
    else {
      expect(v, `idx ${i}`).not.toBeNull();
      expect(Math.abs((v as number) - e)).toBeLessThan(1e-9);
    }
  });
}

describe('paridade TypeScript × Python (golden)', () => {
  it('SMA', () => expectSeries(sma(closes, 9), golden.sma9));
  it('EMA', () => expectSeries(ema(closes, 21), golden.ema21));
  it('RSI', () => expectSeries(rsi(closes, 14), golden.rsi14));
  it('MACD', () => {
    const m = macd(closes);
    expectSeries(m.line, golden.macd_line);
    expectSeries(m.signal, golden.macd_signal);
    expectSeries(m.hist, golden.macd_hist);
  });
  it('VWAP por sessão', () => expectSeries(vwap(candles), golden.vwap));
  it('ATR', () => expectSeries(atr(candles, 14), golden.atr14));
  it('Suportes e resistências', () => {
    const levels = supportResistance(candles);
    expect(levels).toHaveLength(golden.support_resistance.length);
    levels.forEach((l, i) => {
      const g = golden.support_resistance[i];
      expect(l.price).toBeCloseTo(g.price, 9);
      expect(l.touches).toBe(g.touches);
      expect(l.kind).toBe(g.kind);
    });
  });
  it('Regime de mercado', () => {
    const r = classifyRegime(candles);
    expect(r.regime).toBe(golden.regime.regime);
    expect(r.efficiencyRatio).toBeCloseTo(golden.regime.efficiency_ratio, 9);
    expect(r.volatilityRatio).toBeCloseTo(golden.regime.volatility_ratio, 9);
    expect(classifyRegime(candles.slice(0, 240)).regime).toBe(golden.regime_first_day.regime);
  });
});
