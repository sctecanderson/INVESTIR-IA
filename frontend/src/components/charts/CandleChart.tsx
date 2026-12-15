import { useEffect, useMemo, useRef, useState } from 'react';
import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  LineStyle,
  createChart,
  type IChartApi,
  type Time,
  type UTCTimestamp,
} from 'lightweight-charts';
import type { Candle } from '@/domain/types';
import { atr, ema, macd, rsi, sma, supportResistance, vwap, type Series } from '@/lib/indicators';
import { fmtNum } from '@/lib/format';

export interface ChartLayers {
  volume: boolean;
  vwap: boolean;
  ma: boolean;
  levels: boolean;
  rsi: boolean;
  macd: boolean;
}

export const DEFAULT_LAYERS: ChartLayers = {
  volume: true,
  vwap: true,
  ma: true,
  levels: true,
  rsi: true,
  macd: true,
};

const C = {
  bg: '#111A2D',
  grid: '#1A2539',
  text: '#94A3B8',
  up: '#16A34A',
  down: '#DC4545',
  primary: '#38BDF8',
  ai: '#A78BFA',
  amber: '#F59E0B',
  slate: '#CBD5E1',
};

/** lightweight-charts exibe UTC; deslocamos -3h para mostrar o horário de Brasília. */
const BRT = -3 * 3600;
const t = (s: number) => (s + BRT) as UTCTimestamp;

function toLine(candles: Candle[], s: Series) {
  const out: { time: UTCTimestamp; value: number }[] = [];
  s.forEach((v, i) => {
    if (v !== null) out.push({ time: t(candles[i]!.time), value: v });
  });
  return out;
}

export function CandleChart({
  candles,
  decimals,
  layers = DEFAULT_LAYERS,
  ariaLabel,
}: {
  candles: Candle[];
  decimals: number;
  layers?: ChartLayers;
  ariaLabel: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState<Candle | null>(null);

  const ind = useMemo(() => {
    const closes = candles.map((c) => c.close);
    return {
      ema9: ema(closes, 9),
      ema21: ema(closes, 21),
      sma50: sma(closes, 50),
      vwap: vwap(candles),
      rsi: rsi(closes),
      macd: macd(closes),
      levels: supportResistance(candles, 3, 0.0005, 6),
      atr: atr(candles),
    };
  }, [candles]);

  const byTime = useMemo(() => new Map(candles.map((c) => [t(c.time) as number, c])), [candles]);

  useEffect(() => {
    const el = ref.current;
    if (!el || candles.length === 0) return;
    const chart: IChartApi = createChart(el, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: C.bg },
        textColor: C.text,
        fontFamily: 'JetBrains Mono, monospace',
        fontSize: 11,
        panes: { separatorColor: '#1F2B42' },
      },
      grid: { vertLines: { color: C.grid }, horzLines: { color: C.grid } },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderColor: '#1F2B42' },
      timeScale: { borderColor: '#1F2B42', timeVisible: true, secondsVisible: false },
      localization: { priceFormatter: (p: number) => fmtNum(p, decimals) },
    });

    const price = chart.addSeries(
      CandlestickSeries,
      {
        upColor: C.up,
        downColor: C.down,
        borderVisible: false,
        wickUpColor: C.up,
        wickDownColor: C.down,
        priceFormat: { type: 'price', precision: decimals, minMove: decimals ? 0.5 : 5 },
      },
      0,
    );
    price.setData(
      candles.map((c) => ({
        time: t(c.time),
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
      })),
    );

    if (layers.volume) {
      const vol = chart.addSeries(
        HistogramSeries,
        {
          priceFormat: { type: 'volume' },
          priceScaleId: 'vol',
          lastValueVisible: false,
          priceLineVisible: false,
        },
        0,
      );
      vol.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
      vol.setData(
        candles.map((c) => ({
          time: t(c.time),
          value: c.volume,
          color: c.close >= c.open ? 'rgba(22,163,74,0.35)' : 'rgba(220,69,69,0.35)',
        })),
      );
    }
    const line = (
      s: Series,
      color: string,
      width: 1 | 2 = 1,
      style: LineStyle = LineStyle.Solid,
      pane = 0,
    ) => {
      const l = chart.addSeries(
        LineSeries,
        {
          color,
          lineWidth: width,
          lineStyle: style,
          priceLineVisible: false,
          lastValueVisible: false,
          crosshairMarkerVisible: false,
        },
        pane,
      );
      l.setData(toLine(candles, s));
      return l;
    };
    if (layers.vwap) line(ind.vwap, C.amber, 2);
    if (layers.ma) {
      line(ind.ema9, C.primary);
      line(ind.ema21, C.ai);
      line(ind.sma50, C.slate, 1, LineStyle.Dashed);
    }
    if (layers.levels) {
      for (const lv of ind.levels) {
        price.createPriceLine({
          price: lv.price,
          color: lv.kind === 'support' ? 'rgba(22,163,74,0.7)' : 'rgba(220,69,69,0.7)',
          lineWidth: 1,
          lineStyle: LineStyle.Dotted,
          axisLabelVisible: true,
          title: lv.kind === 'support' ? 'S' : 'R',
        });
      }
    }
    let pane = 1;
    if (layers.rsi) {
      const r = line(ind.rsi, C.ai, 1, LineStyle.Solid, pane);
      r.createPriceLine({
        price: 70,
        color: 'rgba(220,69,69,0.6)',
        lineWidth: 1,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: false,
        title: '',
      });
      r.createPriceLine({
        price: 30,
        color: 'rgba(22,163,74,0.6)',
        lineWidth: 1,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: false,
        title: '',
      });
      chart.panes()[pane]?.setStretchFactor(0.35);
      pane++;
    }
    if (layers.macd) {
      const h = chart.addSeries(
        HistogramSeries,
        { priceLineVisible: false, lastValueVisible: false },
        pane,
      );
      h.setData(
        ind.macd.hist.flatMap((v, i) =>
          v === null
            ? []
            : [
                {
                  time: t(candles[i]!.time),
                  value: v,
                  color: v >= 0 ? 'rgba(22,163,74,0.6)' : 'rgba(220,69,69,0.6)',
                },
              ],
        ),
      );
      line(ind.macd.line, C.primary, 1, LineStyle.Solid, pane);
      line(ind.macd.signal, C.amber, 1, LineStyle.Solid, pane);
      chart.panes()[pane]?.setStretchFactor(0.35);
    }

    // Mostra as últimas ~2 sessões por padrão; o usuário amplia com zoom/arrasto.
    const visible = Math.min(candles.length, 220);
    chart
      .timeScale()
      .setVisibleLogicalRange({ from: candles.length - visible, to: candles.length + 4 });

    const onMove = (p: { time?: Time }) =>
      setHover(p.time !== undefined ? (byTime.get(p.time as number) ?? null) : null);
    chart.subscribeCrosshairMove(onMove);
    return () => {
      chart.unsubscribeCrosshairMove(onMove);
      chart.remove();
    };
  }, [candles, decimals, layers, ind, byTime]);

  const shown = hover ?? candles[candles.length - 1] ?? null;
  const up = shown ? shown.close >= shown.open : true;
  return (
    <div className="relative h-full w-full" role="img" aria-label={ariaLabel}>
      {shown && (
        <div className="pointer-events-none absolute left-2 top-1 z-10 flex flex-wrap gap-x-3 gap-y-0.5 rounded bg-surface/80 px-1.5 py-0.5 font-mono text-[11px]">
          <span className="text-subtle">
            A <b className="font-medium text-ink">{fmtNum(shown.open, decimals)}</b>
          </span>
          <span className="text-subtle">
            M <b className="font-medium text-ink">{fmtNum(shown.high, decimals)}</b>
          </span>
          <span className="text-subtle">
            m <b className="font-medium text-ink">{fmtNum(shown.low, decimals)}</b>
          </span>
          <span className="text-subtle">
            F{' '}
            <b className={up ? 'font-medium text-[#4ADE80]' : 'font-medium text-[#F87171]'}>
              {fmtNum(shown.close, decimals)}
            </b>
          </span>
          <span className="text-subtle">
            Vol <b className="font-medium text-ink">{fmtNum(shown.volume)}</b>
          </span>
        </div>
      )}
      <div ref={ref} className="h-full w-full" />
    </div>
  );
}
