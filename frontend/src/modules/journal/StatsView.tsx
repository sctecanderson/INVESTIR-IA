import { useState } from 'react';
import { AsyncView } from '@/components/ui/AsyncView';
import { Badge, Card, Segmented } from '@/components/ui/primitives';
import type { JournalApi } from '@/data/api/JournalApi';
import { useAsync } from '@/data/useAsync';
import type { GroupBy, Stats } from '@/domain/journal';
import { fmtDecimal, fmtRatioPct } from '@/lib/decimal';
import { GROUP_LABEL } from './labels';
import { Money } from './ui';

function Kpi({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="rounded border border-line bg-elevated/50 p-3">
      <div className="text-xs text-subtle">{label}</div>
      <div className="num mt-1 text-lg font-semibold">{children}</div>
    </div>
  );
}

/** Indicadores exatamente como calculados pela API — nada é recalculado no cliente. */
export function StatsGrid({ s }: { s: Stats }) {
  return (
    <div className="space-y-3">
      {s.smallSample && (
        <p
          role="status"
          className="rounded border border-warn/50 bg-warn/10 p-2 text-xs text-[#FBBF24]"
        >
          Amostra pequena ({s.n} encerradas; mínimo {s.minSample}). Indicadores têm baixa
          confiabilidade estatística.
        </p>
      )}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi label="Resultado líquido">
          <Money value={s.netTotal} />
        </Kpi>
        <Kpi label="Encerradas">{s.n}</Kpi>
        <Kpi label="Frequência de ganhos">{fmtRatioPct(s.hitRate)}</Kpi>
        <Kpi label="Fator de lucro">{fmtDecimal(s.profitFactor, { min: 2, max: 2 })}</Kpi>
        <Kpi label="Payoff">{fmtDecimal(s.payoff, { min: 2, max: 2 })}</Kpi>
        <Kpi label="Expectativa / operação">
          <Money value={s.expectancy} />
        </Kpi>
        <Kpi label="Drawdown máximo (módulo)">
          <Money value={s.maxDrawdown} signed={false} neutral />
        </Kpi>
        <Kpi label="Maior sequência de perdas">{s.maxConsecutiveLosses}</Kpi>
        <Kpi label="Ganho médio">
          <Money value={s.avgWin} />
        </Kpi>
        <Kpi label="Perda média (módulo)">
          <Money value={s.avgLoss} signed={false} neutral />
        </Kpi>
        <Kpi label="R médio">{fmtDecimal(s.avgR, { min: 2, max: 2, signed: true })}</Kpi>
        <Kpi label="Custos totais">{`R$ ${fmtDecimal(s.costsTotal)}`}</Kpi>
      </div>
      <div className="flex flex-wrap gap-2 text-xs">
        <Badge>{s.wins} ganhos</Badge>
        <Badge>{s.losses} perdas</Badge>
        <Badge>{s.breakeven} empates</Badge>
        <Badge tone="primary">{s.open} abertas</Badge>
        <Badge>{s.planned} planejadas</Badge>
        <Badge>{s.cancelled} canceladas</Badge>
        <Badge tone="warn">{s.annulled} anuladas</Badge>
        <Badge tone="ai">{s.corrected} corrigidas</Badge>
      </div>
      {s.distribution && (
        <p className="num text-xs text-subtle">
          Distribuição do líquido (R$): mín {fmtDecimal(s.distribution.min)} · p25{' '}
          {fmtDecimal(s.distribution.p25)} · mediana {fmtDecimal(s.distribution.median)} · p75{' '}
          {fmtDecimal(s.distribution.p75)} · máx {fmtDecimal(s.distribution.max)}
        </p>
      )}
      <p className="text-[11px] text-muted">{s.disclaimer}</p>
    </div>
  );
}

export function StatsView({ api, version }: { api: JournalApi; version: number }) {
  const [groupBy, setGroupBy] = useState<GroupBy | ''>('');
  const [symbol, setSymbol] = useState<'' | 'WIN' | 'WDO'>('');
  const res = useAsync(() => api.stats({ groupBy, symbol }), [api, groupBy, symbol], [version]);
  return (
    <Card
      title="Estatísticas"
      subtitle="Apenas operações encerradas entram no resultado."
      action={
        <div className="flex flex-wrap gap-2">
          <Segmented
            label="Ativo"
            value={symbol}
            onChange={setSymbol}
            options={[
              { value: '', label: 'Todos' },
              { value: 'WIN', label: 'WIN' },
              { value: 'WDO', label: 'WDO' },
            ]}
          />
          <Segmented
            label="Agrupar por"
            value={groupBy}
            onChange={setGroupBy}
            options={[
              { value: '', label: 'Sem grupo' },
              ...(Object.keys(GROUP_LABEL) as GroupBy[]).map((g) => ({
                value: g,
                label: GROUP_LABEL[g],
              })),
            ]}
          />
        </div>
      }
    >
      <AsyncView
        state={res}
        onRetry={res.reload}
        isEmpty={(d) =>
          d.stats.n === 0 &&
          d.stats.open + d.stats.planned + d.stats.cancelled + d.stats.annulled === 0
        }
        emptyTitle="Sem operações para estatísticas."
        emptyHint="Registre e encerre operações para ver os indicadores."
      >
        {(d) => (
          <div className="space-y-5">
            <StatsGrid s={d.stats} />
            {d.breakdown && d.groupBy && (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <caption className="mb-1 text-left text-xs text-subtle">
                    Por {GROUP_LABEL[d.groupBy].toLowerCase()}
                  </caption>
                  <thead>
                    <tr className="border-b border-line text-left text-xs text-subtle">
                      {[
                        'Grupo',
                        'Encerradas',
                        'Frequência de ganhos',
                        'Fator de lucro',
                        'Líquido',
                      ].map((h) => (
                        <th key={h} scope="col" className="py-2 pr-3 font-medium">
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(d.breakdown).map(([k, s]) => (
                      <tr key={k} className="border-b border-line/60 last:border-0">
                        <th scope="row" className="py-2 pr-3 text-left font-medium">
                          {k}
                        </th>
                        <td className="num py-2 pr-3">{s.n}</td>
                        <td className="num py-2 pr-3">{fmtRatioPct(s.hitRate)}</td>
                        <td className="num py-2 pr-3">
                          {fmtDecimal(s.profitFactor, { min: 2, max: 2 })}
                        </td>
                        <td className="py-2 pr-3">
                          <Money value={s.netTotal} />
                          {s.smallSample && (
                            <span className="ml-2 text-[11px] text-[#FBBF24]">amostra pequena</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </AsyncView>
    </Card>
  );
}
