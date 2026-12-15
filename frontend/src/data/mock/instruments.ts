import type { Instrument, Symbol } from '@/domain/types';

export const INSTRUMENTS: Record<Symbol, Instrument> = {
  WIN: {
    symbol: 'WIN',
    name: 'Mini-índice',
    contract: 'WINFUT (contínuo, simulado)',
    tick: 5,
    pointValue: 0.2,
    decimals: 0,
  },
  WDO: {
    symbol: 'WDO',
    name: 'Mini-dólar',
    contract: 'WDOFUT (contínuo, simulado)',
    tick: 0.5,
    pointValue: 10,
    decimals: 1,
  },
};
