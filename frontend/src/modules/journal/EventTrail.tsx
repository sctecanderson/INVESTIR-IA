import { Badge } from '@/components/ui/primitives';
import type { JournalEvent } from '@/domain/journal';
import { fmtDecimal } from '@/lib/decimal';
import { fmtDateTime } from '@/lib/format';
import { EVENT_LABEL, PAYLOAD_LABEL } from './labels';
import { btnCls } from './ui';

const isPrice = (k: string) => k.endsWith('Price');
function value(k: string, v: unknown): string {
  return typeof v === 'string' && isPrice(k) && /^\d+(\.\d+)?$/.test(v)
    ? fmtDecimal(v, { min: 0 })
    : String(v);
}
const label = (k: string) => PAYLOAD_LABEL[k] ?? k;

/**
 * Trilha de eventos (append-only). Tudo o que aparece vem da API: `id`, `corrects` e `reason`.
 * Eventos originais são exibidos sem alteração; a ligação original ↔ correção é só uma marcação.
 */
export function EventTrail({
  events,
  canCorrect,
  onCorrect,
}: {
  events: JournalEvent[];
  canCorrect: boolean;
  onCorrect: (ev: JournalEvent) => void;
}) {
  const byId = new Map(events.map((e) => [e.id, e]));
  // correções por evento original, na ordem da trilha
  const correctionsOf = new Map<number, JournalEvent[]>();
  for (const e of events) {
    if (e.type === 'CORRIGIDA' && e.corrects !== null) {
      correctionsOf.set(e.corrects, [...(correctionsOf.get(e.corrects) ?? []), e]);
    }
  }
  /** Valor de `key` imediatamente ANTES da correção `corr` (original ou correção anterior). */
  function before(corr: JournalEvent, key: string): unknown {
    const orig = byId.get(corr.corrects as number);
    const prior = (correctionsOf.get(corr.corrects as number) ?? []).filter(
      (c) => c.id < corr.id && key in c.payload,
    );
    if (prior.length) return prior[prior.length - 1]!.payload[key];
    return orig?.payload[key];
  }

  return (
    <ol className="space-y-2">
      {events.map((ev) => {
        const corrections = correctionsOf.get(ev.id) ?? [];
        const isCorrection = ev.type === 'CORRIGIDA';
        const target = isCorrection ? byId.get(ev.corrects ?? -1) : undefined;
        return (
          <li
            key={ev.id}
            data-event-id={ev.id}
            className={`rounded border p-2 text-sm ${
              isCorrection ? 'border-ai/50 bg-ai/5' : 'border-line/70 bg-elevated/40'
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="flex flex-wrap items-center gap-2 font-medium">
                {EVENT_LABEL[ev.type] ?? ev.type}
                <span className="num text-xs font-normal text-subtle">#{ev.id}</span>
                {corrections.length > 0 && (
                  <Badge
                    tone="ai"
                    title="Existe correção posterior; este registro original foi preservado"
                  >
                    Corrigido
                  </Badge>
                )}
              </span>
              <span className="num text-xs text-subtle">
                {fmtDateTime(ev.occurredAt)} · registrado {fmtDateTime(ev.recordedAt)}
              </span>
            </div>

            {isCorrection && (
              <p className="mt-1 text-xs text-ai">
                Corrige o evento #{ev.corrects}
                {target ? ` (${EVENT_LABEL[target.type] ?? target.type})` : ''}
              </p>
            )}

            {Object.keys(ev.payload).length > 0 && (
              <p className="num mt-1 text-xs text-subtle">
                {!isCorrection && corrections.length > 0 && <span>Valor original — </span>}
                {Object.entries(ev.payload).map(([k, v], i) => {
                  const prev = isCorrection ? before(ev, k) : undefined;
                  return (
                    <span key={k}>
                      {i > 0 && ' · '}
                      {label(k)}:{' '}
                      {isCorrection && prev !== undefined && (
                        <>
                          <span className="text-muted line-through">{value(k, prev)}</span> →{' '}
                        </>
                      )}
                      {value(k, v)}
                    </span>
                  );
                })}
              </p>
            )}

            {ev.reason && <p className="mt-1 text-xs">Motivo: {ev.reason}</p>}

            {corrections.map((c) => (
              <p key={c.id} className="mt-1 text-xs text-ai">
                Corrigido pelo evento #{c.id}
                {c.reason ? ` — motivo: ${c.reason}` : ''}
              </p>
            ))}

            {canCorrect && (ev.type === 'ABERTA' || ev.type === 'ENCERRADA') && (
              <button className={`${btnCls} mt-2`} onClick={() => onCorrect(ev)}>
                {corrections.length ? 'Corrigir novamente' : 'Corrigir'}
              </button>
            )}
          </li>
        );
      })}
    </ol>
  );
}
