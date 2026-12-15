import { useState } from 'react';
import { AsyncView } from '@/components/ui/AsyncView';
import { Card } from '@/components/ui/primitives';
import type { JournalApi } from '@/data/api/JournalApi';
import { useAsync } from '@/data/useAsync';
import {
  EXIT_REASONS,
  JOURNAL_STATES,
  type ExitReason,
  type JournalDirection,
  type JournalState,
  type JournalSymbol,
  type Operation,
  type OperationFilters,
} from '@/domain/journal';
import { fmtDecimal } from '@/lib/decimal';
import { fmtDateTime } from '@/lib/format';
import { useMediaQuery } from '@/lib/useMediaQuery';
import { actionLabels, dayEndExclusive, dayStart } from './labels';
import { Field, Money, StateBadge, btnCls, inputCls } from './ui';

const PAGE = 20;

/** Telas estreitas (< 768 px): cartões com tudo o que importa visível, sem rolagem horizontal. */
function OperationCards({
  ops,
  onSelect,
  selected,
  caption,
}: {
  ops: Operation[];
  onSelect: (id: string) => void;
  selected?: string | null;
  caption: string;
}) {
  return (
    <ul aria-label={caption} className="space-y-3">
      {ops.map((o) => {
        const id = o.header.publicId;
        const actions = actionLabels(o.state, o.allowedEvents);
        return (
          <li
            key={id}
            data-op-card={id}
            className={`rounded border p-3 ${selected === id ? 'border-primary/60 bg-primary/5' : 'border-line bg-elevated/40'}`}
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold">{o.header.symbol}</span>
                  <span className="text-sm">{o.header.direction}</span>
                  <span className="num text-xs text-subtle">{o.header.contracts} ctr.</span>
                </div>
                <div className="num mt-0.5 text-xs text-subtle">{id}</div>
              </div>
              <StateBadge state={o.state} />
            </div>
            <div className="mt-2 flex items-end justify-between gap-2">
              <div className="num min-w-0 text-xs text-subtle">
                <div>
                  Entrada {fmtDecimal(o.entryPrice, { min: 0 })} · Saída{' '}
                  {fmtDecimal(o.exitPrice, { min: 0 })}
                </div>
                <div>{fmtDateTime(o.registeredAt)}</div>
              </div>
              <div className="shrink-0 whitespace-nowrap text-right">
                <div className="text-[11px] text-subtle">Líquido</div>
                <div className="text-base font-semibold">
                  <Money value={o.result?.net} />
                </div>
              </div>
            </div>
            {actions.length > 0 && (
              <p className="mt-2 text-[11px] text-muted">Ações: {actions.join(' · ')}</p>
            )}
            <button
              className={`${btnCls} mt-2 w-full`}
              onClick={() => onSelect(id)}
              aria-label={`Ver detalhes de ${id}`}
            >
              Ver detalhes e ações
            </button>
          </li>
        );
      })}
    </ul>
  );
}

export function OperationsTable({
  ops,
  onSelect,
  selected,
  caption,
}: {
  ops: Operation[];
  onSelect: (id: string) => void;
  selected?: string | null;
  caption: string;
}) {
  const narrow = useMediaQuery('(max-width: 767px)');
  if (narrow)
    return <OperationCards ops={ops} onSelect={onSelect} selected={selected} caption={caption} />;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b border-line text-left text-xs text-subtle">
            {[
              'Operação',
              'Ativo',
              'Direção',
              'Ctr.',
              'Estado',
              'Entrada',
              'Saída',
              'Líquido',
              'Registrada',
            ].map((h) => (
              <th key={h} scope="col" className="py-2 pr-3 font-medium">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {ops.map((o) => (
            <tr
              key={o.header.publicId}
              className={`border-b border-line/60 last:border-0 ${selected === o.header.publicId ? 'bg-primary/5' : ''}`}
            >
              <td className="py-2 pr-3">
                <button
                  className="num font-medium text-primary hover:underline"
                  onClick={() => onSelect(o.header.publicId)}
                  aria-label={`Ver detalhes de ${o.header.publicId}`}
                >
                  {o.header.publicId}
                </button>
              </td>
              <td className="py-2 pr-3 font-semibold">{o.header.symbol}</td>
              <td className="py-2 pr-3">{o.header.direction}</td>
              <td className="num py-2 pr-3">{o.header.contracts}</td>
              <td className="py-2 pr-3">
                <StateBadge state={o.state} />
              </td>
              <td className="num py-2 pr-3">{fmtDecimal(o.entryPrice, { min: 0 })}</td>
              <td className="num py-2 pr-3">{fmtDecimal(o.exitPrice, { min: 0 })}</td>
              <td className="py-2 pr-3">
                <Money value={o.result?.net} />
              </td>
              <td className="num whitespace-nowrap py-2 pr-3 text-xs text-subtle">
                {fmtDateTime(o.registeredAt)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Histórico com filtros (todos aplicados pela API) e paginação. */
export function History({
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
  const [symbol, setSymbol] = useState<JournalSymbol | ''>('');
  const [state, setState] = useState<JournalState | ''>('');
  const [direction, setDirection] = useState<JournalDirection | ''>('');
  const [exitReason, setExitReason] = useState<ExitReason | ''>('');
  const [strategy, setStrategy] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [sort, setSort] = useState<'recent' | 'oldest'>('recent');
  const [page, setPage] = useState(0);

  const filters: OperationFilters = {
    symbol,
    state,
    direction,
    exitReason,
    strategy: strategy.trim(),
    start: dayStart(from),
    end: dayEndExclusive(to),
    sort,
    limit: PAGE,
    offset: page * PAGE,
  };
  const key = JSON.stringify(filters);
  const res = useAsync(() => api.listOperations(filters), [api, key], [version]);
  const reset =
    <T,>(set: (v: T) => void) =>
    (v: T) => {
      set(v);
      setPage(0);
    };
  const filtered = !!(symbol || state || direction || exitReason || strategy.trim() || from || to);

  return (
    <Card title="Histórico de operações">
      <form
        aria-label="Filtros do histórico"
        className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4"
        onSubmit={(e) => e.preventDefault()}
      >
        <Field label="Ativo">
          <select
            className={inputCls}
            value={symbol}
            onChange={(e) => reset(setSymbol)(e.target.value as JournalSymbol | '')}
          >
            <option value="">Todos</option>
            <option>WIN</option>
            <option>WDO</option>
          </select>
        </Field>
        <Field label="Estado">
          <select
            className={inputCls}
            value={state}
            onChange={(e) => reset(setState)(e.target.value as JournalState | '')}
          >
            <option value="">Todos</option>
            {JOURNAL_STATES.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </Field>
        <Field label="Direção">
          <select
            className={inputCls}
            value={direction}
            onChange={(e) => reset(setDirection)(e.target.value as JournalDirection | '')}
          >
            <option value="">Todas</option>
            <option>COMPRA</option>
            <option>VENDA</option>
          </select>
        </Field>
        <Field label="Motivo de saída">
          <select
            className={inputCls}
            value={exitReason}
            onChange={(e) => reset(setExitReason)(e.target.value as ExitReason | '')}
          >
            <option value="">Todos</option>
            {EXIT_REASONS.map((r) => (
              <option key={r}>{r}</option>
            ))}
          </select>
        </Field>
        <Field label="Estratégia">
          <input
            className={inputCls}
            value={strategy}
            onChange={(e) => reset(setStrategy)(e.target.value)}
          />
        </Field>
        <Field label="De (data)">
          <input
            type="date"
            className={inputCls}
            value={from}
            onChange={(e) => reset(setFrom)(e.target.value)}
          />
        </Field>
        <Field label="Até (data, inclusive)">
          <input
            type="date"
            className={inputCls}
            value={to}
            onChange={(e) => reset(setTo)(e.target.value)}
          />
        </Field>
        <Field label="Ordem">
          <select
            className={inputCls}
            value={sort}
            onChange={(e) => reset(setSort)(e.target.value as 'recent' | 'oldest')}
          >
            <option value="recent">Mais recentes</option>
            <option value="oldest">Mais antigas</option>
          </select>
        </Field>
      </form>
      <AsyncView
        state={res}
        onRetry={res.reload}
        isEmpty={(d) => d.total === 0}
        emptyTitle={
          filtered
            ? 'Nenhuma operação encontrada com estes filtros.'
            : 'Nenhuma operação registrada ainda.'
        }
        emptyHint={
          filtered
            ? 'Ajuste ou limpe os filtros.'
            : 'Use "Nova operação" para registrar a primeira.'
        }
        lines={5}
      >
        {(d) => (
          <>
            <OperationsTable
              ops={d.data}
              onSelect={onSelect}
              selected={selected}
              caption="Histórico de operações do diário"
            />
            <div className="mt-3 flex items-center justify-between text-xs text-subtle">
              <span>
                {d.offset + 1}–{d.offset + d.data.length} de {d.total}
              </span>
              <span className="flex gap-2">
                <button
                  className={btnCls}
                  disabled={page === 0}
                  onClick={() => setPage((p) => p - 1)}
                >
                  Anterior
                </button>
                <button
                  className={btnCls}
                  disabled={d.offset + d.data.length >= d.total}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Próxima
                </button>
              </span>
            </div>
          </>
        )}
      </AsyncView>
    </Card>
  );
}
