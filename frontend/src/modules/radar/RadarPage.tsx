import { useMemo, useState } from 'react';
import { AsyncView } from '@/components/ui/AsyncView';
import { Badge, Card, PageHeader, Segmented } from '@/components/ui/primitives';
import { SignalCard, StatusBadge } from '@/components/signals/SignalCard';
import { useDataProvider } from '@/data';
import { useLive } from '@/data/live';
import { useAsync } from '@/data/useAsync';
import { INSTRUMENTS } from '@/data/mock/instruments';
import type { Signal, SignalStatus, Symbol } from '@/domain/types';
import { SIGNAL_STATUSES } from '@/domain/types';
import { fmtDateTime, fmtNum } from '@/lib/format';

type Tab = 'ativos' | 'historico';
type SymFilter = 'ALL' | Symbol;
type StatusFilter = 'ALL' | SignalStatus;

function applyFilters(list: Signal[], sym: SymFilter, st: StatusFilter) {
  return list.filter(
    (s) => (sym === 'ALL' || s.symbol === sym) && (st === 'ALL' || s.status === st),
  );
}

function HistoryTable({ signals }: { signals: Signal[] }) {
  return (
    <>
      <div className="hidden overflow-x-auto md:block">
        <table className="w-full text-sm">
          <caption className="sr-only">Histórico de sinais simulados</caption>
          <thead>
            <tr className="border-b border-line text-left text-xs text-subtle">
              {[
                'Emissão',
                'Ativo',
                'Direção',
                'Estratégia',
                'Estado',
                'Ref.',
                'Stop',
                'R/R',
                'Score',
                'Versões',
              ].map((h) => (
                <th key={h} scope="col" className="py-2 pr-3 font-medium">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {signals.map((s) => {
              const d = INSTRUMENTS[s.symbol].decimals;
              return (
                <tr key={s.id} className="border-b border-line/60 align-top last:border-0">
                  <td className="num whitespace-nowrap py-2 pr-3">{fmtDateTime(s.timestamp)}</td>
                  <td className="py-2 pr-3 font-semibold">{s.symbol}</td>
                  <td className="py-2 pr-3">{s.direction}</td>
                  <td className="py-2 pr-3">{s.strategy}</td>
                  <td className="py-2 pr-3">
                    <StatusBadge status={s.status} />
                  </td>
                  <td className="num py-2 pr-3">{fmtNum(s.referencePrice, d)}</td>
                  <td className="num py-2 pr-3">{fmtNum(s.stop, d)}</td>
                  <td className="num py-2 pr-3">1:{fmtNum(s.riskReward, 2)}</td>
                  <td className="num py-2 pr-3">{s.score}</td>
                  <td className="num py-2 text-xs text-subtle">
                    est. v{s.strategyVersion}
                    <br />
                    {s.modelVersion}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <ul className="divide-y divide-line md:hidden" aria-label="Histórico de sinais simulados">
        {signals.map((s) => (
          <li key={s.id} className="space-y-1 py-3">
            <div className="flex items-center justify-between">
              <span className="font-semibold">
                {s.symbol} <span className="text-xs font-normal text-subtle">{s.direction}</span>
              </span>
              <StatusBadge status={s.status} />
            </div>
            <p className="text-xs text-subtle">
              {s.strategy} · {fmtDateTime(s.timestamp)}
            </p>
            <p className="num text-xs">
              Ref. {fmtNum(s.referencePrice, INSTRUMENTS[s.symbol].decimals)} · R/R 1:
              {fmtNum(s.riskReward, 2)} · score {s.score}
            </p>
            <p className="num text-[11px] text-subtle">
              est. v{s.strategyVersion} · {s.modelVersion}
            </p>
          </li>
        ))}
      </ul>
    </>
  );
}

export function RadarPage() {
  const provider = useDataProvider();
  const { signalVersion } = useLive();
  const active = useAsync(() => provider.getSignals(), [provider], [signalVersion]);
  const history = useAsync(() => provider.getSignalHistory(), [provider], [signalVersion]);
  const [tab, setTab] = useState<Tab>('ativos');
  const [sym, setSym] = useState<SymFilter>('ALL');
  const [st, setSt] = useState<StatusFilter>('ALL');
  const state = tab === 'ativos' ? active : history;
  const meta = state.status === 'ready' ? state.data.meta : undefined;
  const stOptions = useMemo(
    () => [
      { value: 'ALL' as StatusFilter, label: 'Todos' },
      ...SIGNAL_STATUSES.map((s) => ({ value: s as StatusFilter, label: s })),
    ],
    [],
  );

  return (
    <>
      <PageHeader
        title="Radar IA"
        description="Sinais do motor quantitativo. O score não é probabilidade de lucro. Nenhuma ordem é enviada."
        right={
          <Segmented<Tab>
            label="Visualização"
            value={tab}
            onChange={setTab}
            options={[
              { value: 'ativos', label: 'Sinais ativos' },
              { value: 'historico', label: 'Histórico' },
            ]}
          />
        }
      />
      <div
        role="note"
        className="mb-4 flex flex-wrap items-center gap-2 rounded-lg border border-ai/30 bg-ai/5 px-3 py-2 text-xs text-subtle"
      >
        <Badge tone="ai">Aviso</Badge>
        <span className="min-w-0 flex-1">
          Score quantitativo ainda <strong className="text-ink">não calibrado</strong>{' '}
          estatisticamente. Sinais simulados, sem valor operacional. Decisão sempre humana.
        </span>
      </div>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Segmented<SymFilter>
          label="Instrumento"
          value={sym}
          onChange={setSym}
          options={[
            { value: 'ALL', label: 'Todos' },
            { value: 'WIN', label: 'WIN' },
            { value: 'WDO', label: 'WDO' },
          ]}
        />
        <Segmented<StatusFilter> label="Estado" value={st} onChange={setSt} options={stOptions} />
      </div>

      <AsyncView
        state={state}
        onRetry={state.reload}
        lines={5}
        isEmpty={(e) => applyFilters(e.data, sym, st).length === 0}
        emptyTitle="Nenhum sinal para estes filtros"
        emptyHint="Altere o instrumento ou o estado."
      >
        {(env) => {
          const list = applyFilters(env.data, sym, st);
          return tab === 'ativos' ? (
            <div className="grid gap-4 xl:grid-cols-2">
              {list.map((s) => (
                <SignalCard key={s.id} signal={s} />
              ))}
            </div>
          ) : (
            <Card
              title="Histórico de sinais"
              subtitle={`${list.length} registros · versões de estratégia e modelo`}
              meta={meta}
            >
              <HistoryTable signals={list} />
            </Card>
          );
        }}
      </AsyncView>
    </>
  );
}
