import type {
  Candle,
  DataMeta,
  Direction,
  RegimeKind,
  Signal,
  SignalStatus,
  Symbol,
} from '@/domain/types';
import { atr } from '@/lib/indicators';
import { classifyRegime } from '@/lib/indicators/regime';
import { INSTRUMENTS } from './instruments';
import { getMockCandles } from './candles';
import { mulberry32 } from './prng';

export const STRATEGY_VERSIONS: Record<string, string> = {
  'Rompimento da faixa de abertura': '1.2.0',
  'Pullback à VWAP': '1.0.3',
  'Reversão por RSI extremo': '0.9.1',
};
export const MODEL_VERSION = 'quant-score 0.3.0-demo';

interface Spec {
  symbol: Symbol;
  direction: Direction;
  strategy: keyof typeof STRATEGY_VERSIONS;
  status: SignalStatus;
  /** 0 = sessão mais recente. */
  sessionsAgo: number;
  /** Barra de 5m dentro da sessão (0..107). */
  bar: number;
}

const SPECS: Spec[] = [
  // Ativos
  {
    symbol: 'WIN',
    direction: 'COMPRA',
    strategy: 'Rompimento da faixa de abertura',
    status: 'BUY',
    sessionsAgo: 0,
    bar: 100,
  },
  {
    symbol: 'WDO',
    direction: 'NEUTRO',
    strategy: 'Pullback à VWAP',
    status: 'WATCHING',
    sessionsAgo: 0,
    bar: 105,
  },
  {
    symbol: 'WDO',
    direction: 'VENDA',
    strategy: 'Reversão por RSI extremo',
    status: 'SELL',
    sessionsAgo: 0,
    bar: 96,
  },
  {
    symbol: 'WIN',
    direction: 'NEUTRO',
    strategy: 'Pullback à VWAP',
    status: 'WATCHING',
    sessionsAgo: 0,
    bar: 106,
  },
  // Histórico
  {
    symbol: 'WIN',
    direction: 'VENDA',
    strategy: 'Reversão por RSI extremo',
    status: 'INVALIDATED',
    sessionsAgo: 1,
    bar: 70,
  },
  {
    symbol: 'WDO',
    direction: 'COMPRA',
    strategy: 'Rompimento da faixa de abertura',
    status: 'EXPIRED',
    sessionsAgo: 1,
    bar: 20,
  },
  {
    symbol: 'WIN',
    direction: 'COMPRA',
    strategy: 'Pullback à VWAP',
    status: 'EXPIRED',
    sessionsAgo: 2,
    bar: 55,
  },
  {
    symbol: 'WDO',
    direction: 'VENDA',
    strategy: 'Rompimento da faixa de abertura',
    status: 'INVALIDATED',
    sessionsAgo: 2,
    bar: 12,
  },
  {
    symbol: 'WIN',
    direction: 'COMPRA',
    strategy: 'Rompimento da faixa de abertura',
    status: 'EXPIRED',
    sessionsAgo: 3,
    bar: 14,
  },
  {
    symbol: 'WDO',
    direction: 'COMPRA',
    strategy: 'Pullback à VWAP',
    status: 'INVALIDATED',
    sessionsAgo: 3,
    bar: 62,
  },
  {
    symbol: 'WIN',
    direction: 'VENDA',
    strategy: 'Pullback à VWAP',
    status: 'EXPIRED',
    sessionsAgo: 4,
    bar: 80,
  },
  {
    symbol: 'WDO',
    direction: 'VENDA',
    strategy: 'Reversão por RSI extremo',
    status: 'EXPIRED',
    sessionsAgo: 5,
    bar: 40,
  },
];

const BARS_PER_SESSION = 108;

function fmt(n: number, decimals: number) {
  return n.toLocaleString('pt-BR', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

function buildOne(spec: Spec, idx: number, meta: DataMeta): Signal {
  const inst = INSTRUMENTS[spec.symbol];
  const candles: Candle[] = getMockCandles(spec.symbol, '5m');
  const i =
    candles.length - 1 - spec.sessionsAgo * BARS_PER_SESSION - (BARS_PER_SESSION - 1 - spec.bar);
  const bar = candles[Math.max(i, 20)]!;
  const upToHere = candles.slice(0, Math.max(i, 20) + 1);
  const a = atr(upToHere, 14).at(-1) ?? inst.tick * 10;
  const ref = bar.close;
  const rnd = mulberry32(1000 + idx * 17);
  const dir =
    spec.direction === 'NEUTRO' ? (rnd() > 0.5 ? 1 : -1) : spec.direction === 'COMPRA' ? 1 : -1;
  const snap = (v: number) => Math.round(v / inst.tick) * inst.tick;
  const risk = snap(Math.max(a * 1.4, inst.tick * 4));
  const stop = ref - dir * risk;
  const t1 = ref + dir * snap(risk * 1.5);
  const t2 = ref + dir * snap(risk * 2.5);
  const rr = Math.abs(t1 - ref) / Math.abs(ref - stop);
  const score = Math.round(38 + rnd() * 48);
  const regime: RegimeKind = classifyRegime(upToHere.slice(-200)).regime;
  const d = inst.decimals;
  const ts = new Date(bar.time * 1000).toISOString();
  const version = STRATEGY_VERSIONS[spec.strategy]!;
  const isWatching = spec.status === 'WATCHING';

  const confirmation = isWatching
    ? [
        `Fechamento de 5m acima de ${fmt(snap(ref + a * 0.6), d)} confirma o gatilho de compra`,
        `Fechamento de 5m abaixo de ${fmt(snap(ref - a * 0.6), d)} confirma o gatilho de venda`,
        'Volume da barra de gatilho acima da média das últimas 20 barras',
      ]
    : [
        `Fechamento de 5m ${dir > 0 ? 'acima' : 'abaixo'} de ${fmt(ref, d)}`,
        'Volume da barra de gatilho acima da média das últimas 20 barras',
        `Regime atual: ${regime.toLowerCase().replace('_', ' ')}`,
      ];
  const invalidation = [
    `Fechamento de 5m ${dir > 0 ? 'abaixo' : 'acima'} do stop técnico ${fmt(stop, d)}`,
    'Dados com atraso acima do limite → sinal bloqueado',
    'Divulgação de evento de alto impacto nos próximos 10 minutos',
  ];

  const history: Signal['history'] = [
    { at: ts, status: 'WATCHING', note: 'Setup identificado pelo motor quantitativo' },
  ];
  const plus = (min: number) => new Date(bar.time * 1000 + min * 60000).toISOString();
  if (spec.status === 'BUY' || spec.status === 'SELL')
    history.push({ at: ts, status: spec.status, note: 'Condições de confirmação atendidas' });
  if (spec.status === 'INVALIDATED')
    history.push({
      at: plus(35),
      status: 'INVALIDATED',
      note: 'Preço atingiu condição de invalidação',
    });
  if (spec.status === 'EXPIRED')
    history.push({
      at: plus(90),
      status: 'EXPIRED',
      note: 'Janela de validade encerrada sem gatilho',
    });

  return {
    id: `SIM-${spec.symbol}-${String(idx + 1).padStart(3, '0')}`,
    symbol: spec.symbol,
    direction: spec.direction === 'NEUTRO' ? 'NEUTRO' : spec.direction,
    strategy: spec.strategy,
    status: spec.status,
    timestamp: ts,
    referencePrice: ref,
    stop,
    targets: [t1, t2],
    riskReward: Math.round(rr * 100) / 100,
    confirmation,
    invalidation,
    score,
    calibration: 'NAO_CALIBRADO',
    regime,
    data: meta,
    strategyVersion: version,
    modelVersion: MODEL_VERSION,
    history,
  };
}

export function buildMockSignals(meta: DataMeta): { active: Signal[]; history: Signal[] } {
  const all = SPECS.map((s, i) => buildOne(s, i, meta));
  return {
    active: all.filter((s) => s.status === 'BUY' || s.status === 'SELL' || s.status === 'WATCHING'),
    history: all,
  };
}
