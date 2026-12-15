import { useState } from 'react';
import { AsyncView } from '@/components/ui/AsyncView';
import { Card, PageHeader } from '@/components/ui/primitives';
import { CandleChart, DEFAULT_LAYERS, type ChartLayers } from '@/components/charts/CandleChart';
import { LayerToggles, SymbolTimeframePicker } from '@/components/charts/ChartToolbar';
import { INSTRUMENTS } from '@/data/mock/instruments';
import type { Symbol, Timeframe } from '@/domain/types';
import { useCandles } from './useCandles';

export function ChartsPage() {
  const [symbol, setSymbol] = useState<Symbol>('WIN');
  const [tf, setTf] = useState<Timeframe>('5m');
  const [layers, setLayers] = useState<ChartLayers>(DEFAULT_LAYERS);
  const state = useCandles(symbol, tf);
  const inst = INSTRUMENTS[symbol];

  return (
    <>
      <PageHeader
        title="Gráficos"
        description={`${inst.name} · ${inst.contract}`}
        right={
          <SymbolTimeframePicker
            symbol={symbol}
            timeframe={tf}
            onSymbol={setSymbol}
            onTimeframe={setTf}
          />
        }
      />
      <Card
        title={`${symbol} · ${tf}`}
        subtitle="Arraste para navegar · roda do mouse ou pinça para zoom"
        meta={state.status === 'ready' ? state.data.meta : undefined}
        action={<LayerToggles layers={layers} onChange={setLayers} />}
        bodyClassName="p-0"
      >
        <div className="h-[60vh] min-h-[360px] lg:h-[calc(100vh-17rem)]">
          <AsyncView
            state={state}
            onRetry={state.reload}
            isEmpty={(d) => d.data.length === 0}
            emptyTitle="Sem candles para este período"
            lines={8}
          >
            {(env) => (
              <CandleChart
                candles={env.data}
                decimals={inst.decimals}
                layers={layers}
                ariaLabel={`Gráfico de candles ${symbol} ${tf} (dados simulados)`}
              />
            )}
          </AsyncView>
        </div>
      </Card>
    </>
  );
}
