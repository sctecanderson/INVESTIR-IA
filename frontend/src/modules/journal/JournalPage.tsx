import { useCallback, useState } from 'react';
import { Plus } from 'lucide-react';
import { AsyncView } from '@/components/ui/AsyncView';
import { Badge, Card, EmptyState, PageHeader, Segmented } from '@/components/ui/primitives';
import type { JournalApi } from '@/data/api/JournalApi';
import { useAsync } from '@/data/useAsync';
import type { WriteResult } from '@/domain/journal';
import { useJournalApi } from './context';
import { History, OperationsTable } from './History';
import { OperationDetail } from './OperationDetail';
import { OperationForm } from './OperationForm';
import { StatsGrid, StatsView } from './StatsView';
import { WeeklyView } from './WeeklyView';
import { btnPrimaryCls } from './ui';

type Tab = 'painel' | 'historico' | 'estatisticas' | 'semana';

function Dashboard({
  api,
  version,
  onSelect,
  selected,
}: {
  api: JournalApi;
  version: number;
  onSelect: (id: string) => void;
  selected: string | null;
}) {
  const stats = useAsync(() => api.stats(), [api], [version]);
  const recent = useAsync(() => api.listOperations({ limit: 8, sort: 'recent' }), [api], [version]);
  return (
    <div className="space-y-4">
      <Card title="Indicadores" subtitle="Calculados pela API a partir das operações encerradas.">
        <AsyncView state={stats} onRetry={stats.reload} lines={4}>
          {(d) => <StatsGrid s={d.stats} />}
        </AsyncView>
      </Card>
      <Card title="Operações recentes">
        <AsyncView
          state={recent}
          onRetry={recent.reload}
          isEmpty={(d) => d.total === 0}
          emptyTitle="Nenhuma operação registrada ainda."
          emptyHint='Use "Nova operação" para registrar a primeira.'
        >
          {(d) => (
            <OperationsTable
              ops={d.data}
              onSelect={onSelect}
              selected={selected}
              caption="Operações recentes"
            />
          )}
        </AsyncView>
      </Card>
    </div>
  );
}

export function JournalPage() {
  const api = useJournalApi();
  const [tab, setTab] = useState<Tab>('painel');
  const [creating, setCreating] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);

  const changed = useCallback((r: WriteResult) => {
    setVersion((v) => v + 1);
    setNotice(
      r.replayed
        ? `Envio repetido reconhecido: ${r.operation.header.publicId} não foi duplicada.`
        : `${r.operation.header.publicId}: evento ${r.event.type} registrado.`,
    );
  }, []);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);
  const created = useCallback(
    (r: WriteResult) => {
      changed(r);
      setCreating(false);
      setSelected(r.operation.header.publicId);
    },
    [changed],
  );

  return (
    <div>
      <PageHeader
        title="Diário de Operações"
        description="Registro e revisão manual — somente simulado, sem corretora e sem envio de ordens."
        right={
          <div className="flex items-center gap-2">
            <Badge tone="warn" title="Os registros são manuais e simulados">
              SIMULADO
            </Badge>
            {api && (
              <button className={btnPrimaryCls} onClick={() => setCreating((c) => !c)}>
                <Plus className="h-3.5 w-3.5" aria-hidden /> Nova operação
              </button>
            )}
          </div>
        }
      />
      {!api ? (
        <Card>
          <EmptyState
            title="Diário indisponível neste modo de dados."
            hint="O Diário usa a API real e o banco de dados. Inicie o backend e execute o frontend com VITE_DATA_SOURCE=api. Nenhum dado fictício é exibido."
          />
        </Card>
      ) : (
        <div className="space-y-4">
          {notice && (
            <p
              role="status"
              className="rounded border border-success/40 bg-success/10 p-2 text-xs text-[#86EFAC]"
            >
              {notice}
            </p>
          )}
          {creating && (
            <OperationForm api={api} onCreated={created} onCancel={() => setCreating(false)} />
          )}
          {selected && (
            <OperationDetail
              api={api}
              id={selected}
              version={version}
              onChanged={changed}
              onRefresh={refresh}
              onClose={() => setSelected(null)}
            />
          )}
          <Segmented<Tab>
            label="Seção do diário"
            value={tab}
            onChange={setTab}
            options={[
              { value: 'painel', label: 'Painel' },
              { value: 'historico', label: 'Histórico' },
              { value: 'estatisticas', label: 'Estatísticas' },
              { value: 'semana', label: 'Resumo semanal' },
            ]}
          />
          {tab === 'painel' && (
            <Dashboard api={api} version={version} onSelect={setSelected} selected={selected} />
          )}
          {tab === 'historico' && (
            <History api={api} version={version} onSelect={setSelected} selected={selected} />
          )}
          {tab === 'estatisticas' && <StatsView api={api} version={version} />}
          {tab === 'semana' && <WeeklyView api={api} version={version} />}
        </div>
      )}
    </div>
  );
}
