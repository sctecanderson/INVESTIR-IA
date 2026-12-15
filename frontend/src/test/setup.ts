import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterEach, vi } from 'vitest';

afterEach(() => cleanup());

/** jsdom não tem canvas: lightweight-charts vira um stub inerte em todos os testes. */
vi.mock('lightweight-charts', () => {
  const series = () => ({
    setData: vi.fn(),
    createPriceLine: vi.fn(),
    priceScale: () => ({ applyOptions: vi.fn() }),
  });
  return {
    ColorType: { Solid: 'solid' },
    CrosshairMode: { Normal: 0 },
    LineStyle: { Solid: 0, Dotted: 1, Dashed: 2 },
    CandlestickSeries: 'candles',
    HistogramSeries: 'hist',
    LineSeries: 'line',
    createChart: () => ({
      addSeries: series,
      panes: () => [
        { setStretchFactor: vi.fn() },
        { setStretchFactor: vi.fn() },
        { setStretchFactor: vi.fn() },
      ],
      timeScale: () => ({ setVisibleLogicalRange: vi.fn() }),
      subscribeCrosshairMove: vi.fn(),
      unsubscribeCrosshairMove: vi.fn(),
      remove: vi.fn(),
    }),
  };
});
