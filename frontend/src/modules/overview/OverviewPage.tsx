import { useState } from 'react';
import { CandleChart } from '@/components/charts/CandleChart';
import { SymbolTimeframePicker } from '@/components/charts/ChartToolbar';
import { AsyncView } from '@/components/ui/AsyncView';
import { Card, PageHeader } from '@/components/ui/primitives';
import { INSTRUMENTS } from '@/data/mock/instruments';
import type { Symbol, Timeframe } from '@/domain/types';
import { useDataProvider } from '@/data';
import { useAsync } from '@/data/useAsync';
import { QuotesTable } from '../market/QuotesTable';
import { useCandles } from '../charts/useCandles';
import { CalendarCard, ConditionsCard, IndicatorsStrip, NewsCard, RadarPreview } from './widgets';

const MAIN_LAYERS = { volume: true, vwap: true, ma: false, levels: true, rsi: false, macd: false };

export function OverviewPage() {
  const [symbol, setSymbol] = useState<Symbol>('WIN');
  const [tf, setTf] = useState<Timeframe>('5m');
  const candles = useCandles(symbol, tf);
  const provider = useDataProvider();
  const quotes = useAsync(() => provider.getQuotes(), [provider]);

  return (
    <>
      <PageHeader
        title="Visão Geral"
        description="Panorama do mercado e do radar em dados de demonstração."
      />
      <div className="space-y-4">
        <IndicatorsStrip />
        <div className="grid gap-4 xl:grid-cols-3">
          <Card
            className="xl:col-span-2"
            title={`${symbol} · ${tf}`}
            subtitle={INSTRUMENTS[symbol].contract}
            meta={candles.status === 'ready' ? candles.data.meta : undefined}
            action={
              <SymbolTimeframePicker
                symbol={symbol}
                timeframe={tf}
                onSymbol={setSymbol}
                onTimeframe={setTf}
              />
            }
            bodyClassName="p-0"
          >
            <div className="h-[340px] sm:h-[420px]">
              <AsyncView
                state={candles}
                onRetry={candles.reload}
                isEmpty={(d) => d.data.length === 0}
                emptyTitle="Sem candles"
                lines={6}
              >
                {(env) => (
                  <CandleChart
                    candles={env.data}
                    decimals={INSTRUMENTS[symbol].decimals}
                    layers={MAIN_LAYERS}
                    ariaLabel={`Gráfico principal ${symbol} ${tf} (dados simulados)`}
                  />
                )}
              </AsyncView>
            </div>
          </Card>
          <ConditionsCard />
        </div>
        <div className="grid gap-4 lg:grid-cols-2 xl:grid-cols-3">
          <Card
            title="Ativos acompanhados"
            meta={quotes.status === 'ready' ? quotes.data.meta : undefined}
          >
            <AsyncView
              state={quotes}
              onRetry={quotes.reload}
              isEmpty={(d) => d.data.length === 0}
              emptyTitle="Sem ativos"
            >
              {(env) => <QuotesTable compact quotes={env.data.slice(0, 4)} />}
            </AsyncView>
          </Card>
          <RadarPreview />
          <div className="space-y-4 lg:col-span-2 xl:col-span-1">
            <CalendarCard />
          </div>
        </div>
        <NewsCard />
      </div>
    </>
  );
}
