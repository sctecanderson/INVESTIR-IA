import type { ReactNode } from 'react';
import { Badge, cx } from '@/components/ui/primitives';
import { JournalApiError } from '@/data/api/JournalApi';
import type { JournalState } from '@/domain/journal';
import { decSign, fmtDecimal } from '@/lib/decimal';
import { STATE_TONE } from './labels';

export const StateBadge = ({ state }: { state: JournalState }) => (
  <Badge tone={STATE_TONE[state]}>{state}</Badge>
);

/** P&L em Decimal textual: cor + sinal (nunca só cor). */
export function Money({
  value,
  signed = true,
  neutral = false,
}: {
  value: string | null | undefined;
  signed?: boolean;
  neutral?: boolean;
}) {
  if (value === null || value === undefined) return <span className="text-muted">—</span>;
  const s = neutral ? 0 : decSign(value);
  const cls = s > 0 ? 'text-[#4ADE80]' : s < 0 ? 'text-[#F87171]' : 'text-subtle';
  return <span className={cx('num', cls)}>R$ {fmtDecimal(value, { signed })}</span>;
}

export function Field({
  label,
  children,
  hint,
}: {
  label: string;
  children: ReactNode;
  hint?: string;
}) {
  return (
    <label className="flex flex-col gap-1 text-xs text-subtle">
      <span>{label}</span>
      {children}
      {hint && <span className="text-[11px] text-muted">{hint}</span>}
    </label>
  );
}

export const inputCls =
  'w-full rounded border border-line bg-elevated px-2 py-1.5 text-sm text-ink placeholder:text-muted focus:border-primary focus:outline-none';
export const btnCls =
  'inline-flex items-center justify-center gap-1.5 rounded border border-line bg-elevated px-3 py-1.5 text-xs font-medium hover:border-primary disabled:cursor-not-allowed disabled:opacity-50';
export const btnPrimaryCls =
  'inline-flex items-center justify-center gap-1.5 rounded bg-primary px-3 py-1.5 text-xs font-semibold text-bg hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50';

/** Mostra o erro da API (código estável + mensagem + detalhes por campo), sem inventar texto. */
export function ApiErrorBox({ error }: { error: Error | null }) {
  if (!error) return null;
  const e = error instanceof JournalApiError ? error : null;
  return (
    <div
      role="alert"
      className="rounded border border-danger/50 bg-danger/10 p-2 text-xs text-[#FCA5A5]"
    >
      <p className="font-medium">
        {e?.code === 'INVALID_TRANSITION' && 'Ação não permitida no estado atual. '}
        {e?.code === 'IDEMPOTENCY_CONFLICT' && 'Esta tentativa conflita com um envio anterior. '}
        {error.message}
      </p>
      {e && e.details.length > 0 && (
        <ul className="mt-1 list-disc pl-4">
          {e.details.map((d, i) => (
            <li key={i}>
              {d.field}: {d.message}
            </li>
          ))}
        </ul>
      )}
      {e?.code && <p className="mt-1 text-[10px] text-subtle">Código: {e.code}</p>}
    </div>
  );
}
