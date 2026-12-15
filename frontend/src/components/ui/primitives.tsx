import type { ReactNode } from 'react';
import { AlertTriangle, Inbox, RefreshCw } from 'lucide-react';
import type { DataMeta } from '@/domain/types';
import { fmtDateTime } from '@/lib/format';

export function cx(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(' ');
}

/* ---------- Card ---------- */
export function Card({
  title,
  subtitle,
  action,
  meta,
  children,
  className,
  bodyClassName,
}: {
  title?: string;
  subtitle?: string;
  action?: ReactNode;
  meta?: DataMeta;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
}) {
  return (
    <section
      className={cx('rounded-lg border border-line bg-surface', className)}
      aria-label={title}
    >
      {(title || action || meta) && (
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3">
          <div className="min-w-0">
            {title && <h2 className="text-sm font-semibold text-ink">{title}</h2>}
            {subtitle && <p className="text-xs text-subtle">{subtitle}</p>}
          </div>
          <div className="flex items-center gap-2">
            {meta && <ProvenanceTag meta={meta} />}
            {action}
          </div>
        </header>
      )}
      <div className={cx('p-4', bodyClassName)}>{children}</div>
    </section>
  );
}

/* ---------- Badge ---------- */
type Tone = 'neutral' | 'success' | 'danger' | 'primary' | 'ai' | 'warn';
const TONES: Record<Tone, string> = {
  neutral: 'border-line text-subtle bg-elevated',
  success: 'border-success/40 text-[#4ADE80] bg-success/10',
  danger: 'border-danger/40 text-[#F87171] bg-danger/10',
  primary: 'border-primary/40 text-primary bg-primary/10',
  ai: 'border-ai/40 text-ai bg-ai/10',
  warn: 'border-warn/50 text-[#FBBF24] bg-warn/10',
};
export function Badge({
  tone = 'neutral',
  children,
  title,
}: {
  tone?: Tone;
  children: ReactNode;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={cx(
        'inline-flex items-center gap-1 whitespace-nowrap rounded border px-1.5 py-0.5 text-[11px] font-medium leading-4',
        TONES[tone],
      )}
    >
      {children}
    </span>
  );
}

/* ---------- Proveniência ---------- */
const MODE_LABEL = { SIMULATED: 'SIMULADO', DELAYED: 'ATRASADO', REALTIME: 'TEMPO REAL' } as const;
export function ProvenanceTag({ meta }: { meta: DataMeta }) {
  const tone: Tone =
    meta.mode === 'SIMULATED' ? 'warn' : meta.mode === 'DELAYED' ? 'neutral' : 'success';
  return (
    <Badge
      tone={tone}
      title={`Fonte: ${meta.source} · Qualidade: ${meta.quality} · Dado de ${fmtDateTime(meta.asOf)}`}
    >
      {MODE_LABEL[meta.mode]} · {fmtDateTime(meta.asOf)}
    </Badge>
  );
}

/* ---------- Estados ---------- */
export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cx('animate-pulse rounded bg-elevated', className)} />;
}

export function LoadingState({
  label = 'Carregando…',
  lines = 3,
}: {
  label?: string;
  lines?: number;
}) {
  return (
    <div role="status" aria-live="polite" className="space-y-2">
      <span className="sr-only">{label}</span>
      {Array.from({ length: lines }, (_, i) => (
        <Skeleton key={i} className="h-6 w-full" />
      ))}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error?: Error; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-center gap-2 py-8 text-center">
      <AlertTriangle className="h-6 w-6 text-danger" aria-hidden />
      <p className="text-sm font-medium">Não foi possível carregar os dados.</p>
      {error && <p className="text-xs text-subtle">{error.message}</p>}
      {onRetry && (
        <button
          onClick={onRetry}
          className="mt-1 inline-flex items-center gap-1.5 rounded border border-line bg-elevated px-3 py-1.5 text-xs hover:border-primary"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden /> Tentar novamente
        </button>
      )}
    </div>
  );
}

export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="flex flex-col items-center gap-1 py-8 text-center">
      <Inbox className="h-6 w-6 text-muted" aria-hidden />
      <p className="text-sm font-medium">{title}</p>
      {hint && <p className="text-xs text-subtle">{hint}</p>}
    </div>
  );
}

/* ---------- Segmented (radiogroup acessível) ---------- */
export function Segmented<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
}) {
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className="inline-flex max-w-full flex-wrap rounded border border-line bg-elevated p-0.5"
    >
      {options.map((o) => (
        <button
          key={o.value}
          role="radio"
          aria-checked={o.value === value}
          onClick={() => onChange(o.value)}
          className={cx(
            'rounded-sm px-2.5 py-1 text-xs font-medium transition-colors',
            o.value === value ? 'bg-primary text-bg' : 'text-subtle hover:text-ink',
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

/* ---------- Variação colorida (cor + sinal, nunca só cor) ---------- */
export function Change({ value, text }: { value: number; text: string }) {
  const cls = value > 0 ? 'text-[#4ADE80]' : value < 0 ? 'text-[#F87171]' : 'text-subtle';
  const arrow = value > 0 ? '▲' : value < 0 ? '▼' : '•';
  return (
    <span className={cx('num', cls)}>
      <span aria-hidden>{arrow} </span>
      {text}
    </span>
  );
}

/* ---------- Async wrapper ---------- */
export function PageHeader({
  title,
  description,
  right,
}: {
  title: string;
  description?: string;
  right?: ReactNode;
}) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold">{title}</h1>
        {description && <p className="text-sm text-subtle">{description}</p>}
      </div>
      {right}
    </div>
  );
}
