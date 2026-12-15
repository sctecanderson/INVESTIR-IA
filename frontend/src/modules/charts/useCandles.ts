import { useDataProvider } from '@/data';
import { useAsync } from '@/data/useAsync';
import type { Symbol, Timeframe } from '@/domain/types';

export function useCandles(symbol: Symbol, timeframe: Timeframe) {
  const provider = useDataProvider();
  return useAsync(() => provider.getCandles(symbol, timeframe), [provider, symbol, timeframe]);
}
