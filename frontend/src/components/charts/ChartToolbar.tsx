import { Segmented, cx } from '@/components/ui/primitives';
import type { Symbol, Timeframe } from '@/domain/types';
import { TIMEFRAMES } from '@/domain/types';
import type { ChartLayers } from './CandleChart';

export function SymbolTimeframePicker({
  symbol,
  timeframe,
  onSymbol,
  onTimeframe,
}: {
  symbol: Symbol;
  timeframe: Timeframe;
  onSymbol: (s: Symbol) => void;
  onTimeframe: (t: Timeframe) => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Segmented<Symbol>
        label="Ativo"
        value={symbol}
        onChange={onSymbol}
        options={[
          { value: 'WIN', label: 'WIN' },
          { value: 'WDO', label: 'WDO' },
        ]}
      />
      <Segmented<Timeframe>
        label="Timeframe"
        value={timeframe}
        onChange={onTimeframe}
        options={TIMEFRAMES.map((t) => ({ value: t, label: t }))}
      />
    </div>
  );
}

const LAYER_LABEL: Record<keyof ChartLayers, string> = {
  volume: 'Volume',
  vwap: 'VWAP',
  ma: 'Médias móveis',
  levels: 'Suporte/Resistência',
  rsi: 'RSI',
  macd: 'MACD',
};

export function LayerToggles({
  layers,
  onChange,
}: {
  layers: ChartLayers;
  onChange: (l: ChartLayers) => void;
}) {
  return (
    <div role="group" aria-label="Indicadores" className="flex flex-wrap gap-1.5">
      {(Object.keys(LAYER_LABEL) as (keyof ChartLayers)[]).map((k) => (
        <button
          key={k}
          aria-pressed={layers[k]}
          onClick={() => onChange({ ...layers, [k]: !layers[k] })}
          className={cx(
            'rounded border px-2 py-1 text-xs',
            layers[k]
              ? 'border-primary/60 bg-primary/10 text-primary'
              : 'border-line text-subtle hover:text-ink',
          )}
        >
          {LAYER_LABEL[k]}
        </button>
      ))}
    </div>
  );
}
