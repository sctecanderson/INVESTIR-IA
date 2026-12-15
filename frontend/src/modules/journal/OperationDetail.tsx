import { useCallback, useState } from 'react';
import { AsyncView } from '@/components/ui/AsyncView';
import { Badge, Card } from '@/components/ui/primitives';
import type { JournalApi } from '@/data/api/JournalApi';
import { useAsync } from '@/data/useAsync';
import type { Operation, WriteResult } from '@/domain/journal';
import { fmtDecimal } from '@/lib/decimal';
import { fmtDateTime } from '@/lib/format';
import { ActionPanel, type ActionKind } from './ActionPanel';
import { EVENT_LABEL, PAYLOAD_LABEL, WARNING_LABEL } from './labels';
import { Money, StateBadge, btnCls } from './ui';

function Row({ k, children }: { k: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-3 border-b border-line/50 py-1 text-sm last:border-0">
      <dt className="text-subtle">{k}</dt>
      <dd className="num text-right">{children}</dd>
    </div>
  );
}

function payloadText(k: string, v: unknown): string {
  const label = PAYLOAD_LABEL[k] ?? k;
  const s =
    typeof v === 'string' && /^\d+(\.\d+)?$/.test(v) && k.endsWith('Price')
      ? fmtDecimal(v, { min: 0 })
      : String(v);
  return `${label}: ${s}`;
}

/** Detalhe de uma operação: cabeçalho imutável, resultado calculado pela API e trilha de eventos. */
export function OperationDetail({
  api,
  id,
  version,
  onChanged,
  onRefresh,
  onClose,
}: {
  api: JournalApi;
  id: string;
  version: number;
  onChanged: (r: WriteResult) => void;
  onRefresh: () => void;
  onClose: () => void;
}) {
  const state = useAsync(() => api.getOperation(id), [api, id], [version]);
  const [action, setAction] = useState<ActionKind | null>(null);
  const [conflict, setConflict] = useState(false);
  const onConflict = useCallback(() => {
    setAction(null);
    setConflict(true);
    onRefresh();
  }, [onRefresh]);

  return (
    <Card
      title={`Operação ${id}`}
      action={
        <button className={btnCls} onClick={onClose}>
          Fechar detalhe
        </button>
      }
    >
      <AsyncView state={state} onRetry={state.reload} lines={5}>
        {(op: Operation) => {
          const h = op.header;
          const allowed = new Set(op.allowedEvents);
          const done = (r: WriteResult) => {
            setAction(null);
            setConflict(false);
            onChanged(r);
          };
          return (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-2">
                <StateBadge state={op.state} />
                <Badge tone="warn" title="Registro manual, sem execução real">
                  {h.mode}
                </Badge>
                {!h.contract.homologated && (
                  <Badge tone="neutral" title="Parâmetros do contrato são de demonstração">
                    Contrato não homologado
                  </Badge>
                )}
                {!op.inPnl && <Badge tone="neutral">Fora das estatísticas</Badge>}
                {op.corrections > 0 && <Badge tone="ai">{op.corrections} correção(ões)</Badge>}
              </div>

              {op.warnings.length > 0 && (
                <ul
                  role="status"
                  className="space-y-1 rounded border border-warn/50 bg-warn/10 p-2 text-xs text-[#FBBF24]"
                >
                  {op.warnings.map((w) => (
                    <li key={w}>{WARNING_LABEL[w] ?? w}</li>
                  ))}
                </ul>
              )}

              <div className="grid gap-4 md:grid-cols-2">
                <dl>
                  <Row k="Ativo">{h.symbol}</Row>
                  <Row k="Direção">{h.direction}</Row>
                  <Row k="Contratos">{h.contracts}</Row>
                  <Row k="Entrada planejada">{fmtDecimal(h.plannedEntry, { min: 0 })}</Row>
                  <Row k="Stop planejado">{fmtDecimal(h.plannedStop, { min: 0 })}</Row>
                  <Row k="Alvos">
                    {h.plannedTargets.length
                      ? h.plannedTargets.map((t) => fmtDecimal(t, { min: 0 })).join(' · ')
                      : '—'}
                  </Row>
                  <Row k="Estratégia">{h.strategyLabel ?? '—'}</Row>
                  <Row k="Sinal de referência">{h.signalId ?? '—'}</Row>
                  <Row k="Registrada em">{fmtDateTime(op.registeredAt)}</Row>
                </dl>
                <dl>
                  <Row k="Entrada">
                    {fmtDecimal(op.entryPrice, { min: 0 })}
                    {op.entryAt && (
                      <span className="ml-2 text-xs text-subtle">{fmtDateTime(op.entryAt)}</span>
                    )}
                  </Row>
                  <Row k="Saída">
                    {fmtDecimal(op.exitPrice, { min: 0 })}
                    {op.exitAt && (
                      <span className="ml-2 text-xs text-subtle">{fmtDateTime(op.exitAt)}</span>
                    )}
                  </Row>
                  <Row k="Motivo de saída">{op.exitReason ?? '—'}</Row>
                  {op.closeReason && <Row k="Motivo do cancelamento">{op.closeReason}</Row>}
                  <Row k="Pontos (bruto)">
                    {fmtDecimal(op.result?.grossPoints, { min: 0, signed: true })}
                  </Row>
                  <Row k="Resultado bruto">
                    <Money value={op.result?.gross} />
                  </Row>
                  <Row k="Custos">{op.result ? `R$ ${fmtDecimal(op.result.costsTotal)}` : '—'}</Row>
                  <Row k="Resultado líquido">
                    <strong>
                      <Money value={op.result?.net} />
                    </strong>
                  </Row>
                  <Row k="Múltiplo de R">
                    {fmtDecimal(op.result?.rMultiple ?? null, { min: 2, max: 2, signed: true })}
                  </Row>
                </dl>
              </div>
              <p className="text-[11px] text-muted">
                Valores calculados pela API (versão {op.result?.calcVersion ?? '—'}) com parâmetros
                de contrato de demonstração (ponto R$ {fmtDecimal(h.contract.pointValue)} · tick{' '}
                {fmtDecimal(h.contract.tick, { min: 0 })}).
              </p>

              {conflict && (
                <p
                  role="alert"
                  className="rounded border border-warn/50 bg-warn/10 p-2 text-xs text-[#FBBF24]"
                >
                  A operação mudou de estado desde a última leitura (outra aba ou sessão). Os dados
                  foram recarregados e as ações abaixo refletem o estado atual; a ação não foi
                  aplicada.
                </p>
              )}

              <div className="flex flex-wrap gap-2" aria-label="Ações disponíveis">
                {allowed.has('ABERTA') && (
                  <button className={btnCls} onClick={() => setAction('open')}>
                    Abrir
                  </button>
                )}
                {allowed.has('ENCERRADA') && (
                  <button className={btnCls} onClick={() => setAction('close')}>
                    Encerrar
                  </button>
                )}
                {allowed.has('CANCELADA') && (
                  <button className={btnCls} onClick={() => setAction('cancel')}>
                    {op.state === 'ABERTA' ? 'Anular' : 'Cancelar'}
                  </button>
                )}
                {allowed.has('NOTA') && (
                  <button className={btnCls} onClick={() => setAction('note')}>
                    Anotar
                  </button>
                )}
              </div>

              {action && (
                <ActionPanel
                  key={typeof action === 'string' ? action : `c${action.correct.id}`}
                  api={api}
                  op={op}
                  kind={action}
                  onDone={done}
                  onConflict={onConflict}
                  onClose={() => setAction(null)}
                />
              )}

              <section aria-label="Trilha de eventos">
                <h3 className="mb-2 text-sm font-semibold">Trilha de eventos</h3>
                <ol className="space-y-2">
                  {(op.events ?? []).map((ev) => (
                    <li
                      key={ev.id}
                      className="rounded border border-line/70 bg-elevated/40 p-2 text-sm"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-medium">
                          {EVENT_LABEL[ev.type] ?? ev.type}
                          {ev.corrects !== null && (
                            <span className="ml-2 text-xs text-subtle">
                              corrige evento #{ev.corrects}
                            </span>
                          )}
                        </span>
                        <span className="num text-xs text-subtle">
                          {fmtDateTime(ev.occurredAt)} · registrado {fmtDateTime(ev.recordedAt)}
                        </span>
                      </div>
                      {Object.keys(ev.payload).length > 0 && (
                        <p className="num mt-1 text-xs text-subtle">
                          {Object.entries(ev.payload)
                            .map(([k, v]) => payloadText(k, v))
                            .join(' · ')}
                        </p>
                      )}
                      {ev.reason && <p className="mt-1 text-xs">Motivo: {ev.reason}</p>}
                      {allowed.has('CORRIGIDA') &&
                        (ev.type === 'ABERTA' || ev.type === 'ENCERRADA') && (
                          <button
                            className={`${btnCls} mt-2`}
                            onClick={() => setAction({ correct: ev })}
                          >
                            Corrigir
                          </button>
                        )}
                    </li>
                  ))}
                </ol>
              </section>
            </div>
          );
        }}
      </AsyncView>
    </Card>
  );
}
