import { describe, expect, it } from 'vitest';
import { TIMEFRAMES, TIMEFRAME_MINUTES, SIGNAL_STATUSES } from '@/domain/types';
import { getMockCandles, generateOneMinute, SESSIONS, SESSION_MINUTES } from './candles';
import { MockProvider } from './MockProvider';
import { INSTRUMENTS } from './instruments';

describe('candles simulados', () => {
  it('são determinísticos', () => {
    expect(getMockCandles('WIN', '5m')).toEqual(getMockCandles('WIN', '5m'));
  });

  it('geram o número esperado de barras de 1m', () => {
    expect(generateOneMinute('WDO')).toHaveLength(SESSIONS * SESSION_MINUTES);
  });

  it.each(['WIN', 'WDO'] as const)('%s: OHLC válido e alinhado ao tick', (sym) => {
    const tick = INSTRUMENTS[sym].tick;
    for (const c of getMockCandles(sym, '1m')) {
      expect(c.high).toBeGreaterThanOrEqual(Math.max(c.open, c.close));
      expect(c.low).toBeLessThanOrEqual(Math.min(c.open, c.close));
      expect(c.volume).toBeGreaterThan(0);
      expect(Math.abs(c.close / tick - Math.round(c.close / tick))).toBeLessThan(1e-9);
    }
  });

  it.each(TIMEFRAMES)('agregação %s preserva volume e extremos', (tf) => {
    const base = getMockCandles('WIN', '1m');
    const agg = getMockCandles('WIN', tf);
    expect(agg.reduce((s, c) => s + c.volume, 0)).toBe(base.reduce((s, c) => s + c.volume, 0));
    expect(Math.max(...agg.map((c) => c.high))).toBe(Math.max(...base.map((c) => c.high)));
    const step = TIMEFRAME_MINUTES[tf] * 60;
    expect(agg.every((c) => c.time % step === 0)).toBe(true);
    expect(agg.every((c, i) => i === 0 || c.time > agg[i - 1]!.time)).toBe(true);
  });
});

describe('MockProvider — rastreabilidade', () => {
  const p = new MockProvider();
  it('toda resposta é SIMULATED/DEMO com fonte e timestamp', async () => {
    const envs = await Promise.all([
      p.getCandles('WIN', '5m'),
      p.getQuotes(),
      p.getMarketIndicators(),
      p.getMarketConditions(),
      p.getSignals(),
      p.getSignalHistory(),
      p.getNews(),
      p.getCalendar(),
    ]);
    for (const e of envs) {
      expect(e.meta.mode).toBe('SIMULATED');
      expect(e.meta.quality).toBe('DEMO');
      expect(e.meta.source).toBeTruthy();
      expect(Number.isNaN(Date.parse(e.meta.asOf))).toBe(false);
    }
  });

  it('WIN e WDO são os instrumentos prioritários', async () => {
    const q = await p.getQuotes();
    expect(q.data.filter((x) => x.priority).map((x) => x.symbol)).toEqual(['WIN', 'WDO']);
  });
});

describe('sinais simulados', () => {
  it('trazem todos os campos exigidos e versões', async () => {
    const { data } = await new MockProvider().getSignalHistory();
    expect(data.length).toBeGreaterThan(8);
    for (const s of data) {
      expect(s.strategyVersion).toMatch(/^\d+\.\d+\.\d+$/);
      expect(s.modelVersion).toBeTruthy();
      expect(s.targets.length).toBeGreaterThan(0);
      expect(s.confirmation.length).toBeGreaterThan(0);
      expect(s.invalidation.length).toBeGreaterThan(0);
      expect(s.score).toBeGreaterThanOrEqual(0);
      expect(s.score).toBeLessThanOrEqual(100);
      expect(s.calibration).toBe('NAO_CALIBRADO');
      expect(s.data.mode).toBe('SIMULATED');
      expect(s.history[0]?.status).toBe('WATCHING');
      expect(s.riskReward).toBeGreaterThan(0);
    }
  });

  it('cobrem todos os cinco estados', async () => {
    const { data } = await new MockProvider().getSignalHistory();
    expect(new Set(data.map((s) => s.status))).toEqual(new Set(SIGNAL_STATUSES));
  });

  it('stop fica do lado oposto ao alvo', async () => {
    const { data } = await new MockProvider().getSignals();
    for (const s of data) {
      expect(Math.sign(s.targets[0]! - s.referencePrice)).toBe(
        -Math.sign(s.stop - s.referencePrice),
      );
    }
  });
});
