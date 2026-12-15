import { useMemo, useState } from 'react';
import { Search } from 'lucide-react';
import { AsyncView } from '@/components/ui/AsyncView';
import { Card, PageHeader, Segmented } from '@/components/ui/primitives';
import { useDataProvider } from '@/data';
import { useAsync } from '@/data/useAsync';
import { QuotesTable } from './QuotesTable';

type Scope = 'ALL' | 'PRIORITY';

export function MarketWatchPage() {
  const provider = useDataProvider();
  const state = useAsync(() => provider.getQuotes(), [provider]);
  const [scope, setScope] = useState<Scope>('ALL');
  const [q, setQ] = useState('');

  const filter = useMemo(
    () => (list: import('@/domain/types').Quote[]) =>
      list.filter(
        (x) =>
          (scope === 'ALL' || x.priority) &&
          `${x.symbol} ${x.name}`.toLowerCase().includes(q.trim().toLowerCase()),
      ),
    [scope, q],
  );

  return (
    <>
      <PageHeader
        title="Mercado"
        description="Ativos acompanhados — WIN e WDO são os instrumentos prioritários."
        right={
          <div className="flex flex-wrap items-center gap-2">
            <label className="relative">
              <span className="sr-only">Buscar ativo</span>
              <Search
                className="pointer-events-none absolute left-2 top-1.5 h-4 w-4 text-muted"
                aria-hidden
              />
              <input
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="Buscar ativo"
                className="w-40 rounded border border-line bg-elevated py-1.5 pl-8 pr-2 text-sm placeholder:text-muted focus:border-primary"
              />
            </label>
            <Segmented<Scope>
              label="Filtro de ativos"
              value={scope}
              onChange={setScope}
              options={[
                { value: 'ALL', label: 'Todos' },
                { value: 'PRIORITY', label: 'Prioritários' },
              ]}
            />
          </div>
        }
      />
      <Card title="Market Watch" meta={state.status === 'ready' ? state.data.meta : undefined}>
        <AsyncView
          state={state}
          onRetry={state.reload}
          isEmpty={(d) => filter(d.data).length === 0}
          emptyTitle="Nenhum ativo encontrado"
          emptyHint="Ajuste a busca ou o filtro."
        >
          {(env) => <QuotesTable quotes={filter(env.data)} />}
        </AsyncView>
      </Card>
    </>
  );
}
